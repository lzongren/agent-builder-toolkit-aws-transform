# Scenario: the SDK docs index holds whole parameter descriptions

Verifies that the SDK docs index of the toolkit's MCP server holds the whole description of a
parameter, the way a partner developer would meet it: build an agent in Kiro that looks up SDK
parameters in the index, deploy and register that agent, and run the lookup from an AWS Transform
job. Every prompt below is typed verbatim by the simulated builder. Placeholders in `{braces}` are
filled by the runner (see `e2e/README.md`).

```json scenario
{
  "id": "sdk-docs-parameters",
  "title": "The SDK docs index holds whole parameter descriptions",
  "pr": 999999,
  "agent": "docsidx-",
  "chat_label": "Docs Index Demo",
  "workspace": "toolkit-pr-e2e",
  "job": "Docs-Index-Demo",
  "chat": {
    "run-check": {
      "has": ["docs: streaming_config complete yes", "docs: timeout complete yes",
              "docs: reply_on_failed_turn complete yes"]
    }
  }
}
```

The tool compares the index of the commit under test with the docstrings of the SDK in the image, so
the answer comes from the two packages and not from a prompt. On the base commit the index cuts all
three descriptions, and each line says no.

## 1. Install the toolkit from the pull request

Open Kiro, select Claude Opus 5.5, install the AWS Transform Agent Toolkit power, and click
**Try power**. After its first approval (or about a minute), send:

```kiro install
Continue the onboarding. I'm testing a pre-release of this toolkit: pull request #{pr}, commit
{commit}. We'll build the agent image with AWS CodeBuild, so a local container runtime
(finch/docker) isn't needed.
- Install the toolkit packages from that commit, not from PyPI, into /kiro/.venv (run from
  /kiro; create nothing else). Use this command as is, then add pytest==9.2.0:
  /kiro/.venv/bin/pip install {pip}
  Show me the output of: /kiro/.venv/bin/pip list | grep agent-builder
- Register the botocore service models from the SDK you installed.
- The deployment roles are pre-provisioned in this account: AgentCoreExecutionRole and
  AWSTransformAgentInvokeRole. Verify they exist rather than creating them.
- Set up the workspace hook so it checks prerequisites before a build, deploy or register, and
  never blocks read-only toolkit calls.
```

Expected: five `agent-builder-*` packages listed; both roles found (not created); the hook
added. `pkg-proof` must say `ok: true`.

## 2. Build the agent

```kiro build
Using the AWS Transform Agent Builder Toolkit, create a job orchestrator agent. The agent name is
{agent} followed by my 12-digit AWS account ID (get it with aws sts get-caller-identity). Build it
in a new /kiro folder of the same name, with the source under src/orchestrator/. First read the
installed SDK source in /kiro/.venv, and the SDK docs index that the toolkit's MCP server searches:
knowledge/data/sdk_docs.json in the agent_builder_mcp package installed there.

Goal: in an AWS Transform job chat, the agent reports whether the docs index holds the whole
description of three SDK parameters.

Fixed choices:
- Create the orchestrator with the SDK's async agent factory, on BedrockModel
  "us.anthropic.claude-sonnet-5" with max_tokens=16000 and a boto client config with
  read_timeout=900. Add one custom tool and no MCP clients.
- Copy sdk_docs.json with cp from the installed agent_builder_mcp package into src/orchestrator/,
  and never edit the copy. The image holds it next to the agent's code.
- The tool is docs_index_check(), with no arguments. It checks streaming_config and timeout of
  agent_builder_sdk.server.agent_runtime_server.AgentRuntimeServer, and reply_on_failed_turn of
  agent_builder_sdk.messages.message_handler.MessageHandler. For each parameter it does exactly
  this:
  1. Docstring text: in inspect.getdoc(<class>.__init__), take the line that starts with
     "<parameter>:" after its indent, and the lines after it up to the next line that is not blank
     and is not indented deeper than it. Join all their words with one space and drop "<parameter>:"
     from the start. If there is no such line, raise an error.
  2. Index text: in the copied sdk_docs.json, take the entry whose name is the class name and whose
     kind is "class". In its description, take the line that starts with "<parameter>:" after its
     indent. If there is no such entry or line, raise an error.
  3. The description is complete when the index line ends with " - " and the docstring text.
  4. Add the line "docs: <parameter> complete <answer>", where <answer> is yes or no.
  It returns the three lines.
- The system prompt says: when the user asks for the docs index check, call docs_index_check and
  reply with the three lines it returns, unchanged. Never make up a result; if the tool fails, show
  its error.
- The entrypoint calls the SDK's configure_logging() first, then runs AgentRuntimeServer with
  delayed_timeout=3600.
- Dockerfile: the Power's dockerfile-orchestrator steering, except that it installs the toolkit
  packages from the commit under test instead of PyPI, with exactly this command (archive URLs,
  so the image needs no git):
  pip install {pip_runtime}

Then run a local check with no AWS calls: before it imports the agent, the check script sets
STAGE=prod and AWS_REGION=us-east-1 and patches botocore.endpoint.Endpoint.make_request to raise, so
that no request can leave. It writes only in the agent folder or /tmp. Do not print the environment.
Build the agent the way the container's entrypoint does, show me the model's tool list (it must hold
docs_index_check), and call docs_index_check directly with /kiro/.venv/bin/python. Show me the three
lines and the output of cmp between the copied sdk_docs.json and the installed one. Do not build or
deploy yet.
```

Expected: the tool list holds `docs_index_check`, and `cmp` prints nothing. At the PR commit all
three lines say yes; on the base commit all three say no.

## 3. Build the image and deploy it

```kiro deploy
Build and deploy my agent to Amazon Bedrock AgentCore in us-east-1. The agent name is {agent}
followed by my 12-digit AWS account ID (get it with aws sts get-caller-identity), and the agent
folder is the /kiro folder of the same name.
There is no local container runtime, so build with your own CodeBuild project (not
atx-agent-builder):
- Zip the agent folder, excluding .venv, __pycache__ and .git, and upload it to
  s3://{artifact_bucket}/codebuild-source/
  <the agent name>/source.zip
- Create CodeBuild project <the agent name>-build with that S3 object as its
  source, the existing {build_role} as service role, environment type ARM_CONTAINER,
  image aws/codebuild/amazonlinux2-aarch64-standard:3.0, compute BUILD_GENERAL1_SMALL, and
  privileged mode on. Do not create or change any IAM role or policy.
- The buildspec logs in to ECR, creates the repository
  aws-transform-agents/<the agent name> if it is missing, builds the Dockerfile
  for linux/arm64, and pushes the :latest tag. The buildspec makes no other AWS call.
- Start the build and wait for SUCCEEDED.
Then deploy the pushed image with the toolkit's deploy_agent_to_agentcore, using the existing
AgentCoreExecutionRole. Wait until the runtime is READY and report the runtime ID and the exact
runtime ARN. Do not register the agent yet.
```

```kiro deploy-check
Show the runtime's network mode and environment variables.
```

Expected: build SUCCEEDED, runtime READY, network mode `PUBLIC`, `REGION=us-east-1`,
`STAGE=prod`.

## 4. Register the agent

```kiro register
Register and publish my agent in AWS Transform as a job orchestrator. The agent name is
{agent}ACCOUNT_ID and the owner contact is toolkit-e2e-ACCOUNT_ID@example.com, where ACCOUNT_ID
is my 12-digit AWS account ID (get it with aws sts get-caller-identity). Use version 1.0.0, chat
UI label "{chat_label}", the runtime ARN from the deploy step, and the existing
AWSTransformAgentInvokeRole.

Don't use the toolkit's MCP registry tools for this: the toolkit doesn't send the now-required
agentCard.capabilities.allowChatWhenJobTerminated, and its publish_agent_version tool drops empty
{} and [] fields. Instead, run the toolkit's own _register_with_atx in-process, with
/kiro/.venv/bin/python (it has the toolkit from the commit under test):
- Turn on INFO logging so the helper's step messages print, then import
  agent_builder_mcp.tools.deployment._pipeline. Replace _pipeline.registry_client with a
  wrapper that returns the real client, but with publish_agent_version wrapped so it first sets
  configuration["agentCard"]["capabilities"]["allowChatWhenJobTerminated"] = False and then calls
  the original.
- Call _pipeline._register_with_atx with agent_name, agent_version="1.0.0", runtime_arn,
  access_role_arn (the AWSTransformAgentInvokeRole ARN in this account), registry_endpoint=None,
  owner_contact_info (the owner contact above), job_orchestrator=True and
  chat_ui_label="{chat_label}". Print the result. If it isn't success: true, stop there and show
  me the error.

Then, read-only, in the same script: with registry_client from
agent_builder_mcp.tools.registry._client, poll get_agent_version for up to 2 minutes until
version 1.0.0 is ACTIVE, and show its status.
Do not deregister or delete anything.
```

Expected: `success: true`, version 1.0.0 `ACTIVE`. The runner's account check reads jobOrchestrator
and the chat UI label from the registry's reply.

## 5. Use it in AWS Transform

Sign in to the console, enable and open the AWS Transform web app, create the workspace, create a
job with the **{chat_label}** agent and rename it, then send the message below. A first reply that
says the agent is working on your request is not the answer: wait for the next one (up to five
minutes).

```web run-check
Run the docs index check and show me its three result lines.
```

Expected (`chat` check): all three lines say that the description is complete.

## 6. Clean up

Stop the job, delete the workspace, then:

```kiro cleanup
My agent is {agent} followed by my 12-digit AWS account ID (get it with aws sts
get-caller-identity). Deregister it from the AWS Transform Agent Registry with deregister_agent,
without force. If the call is refused because of active instances in running jobs, stop and tell
me. Then poll GetAgent every few minutes until it returns ResourceNotFoundException.
```

```kiro cleanup-force
Retry the deregister with force=true. I checked that {workspace} is deleted and none of my jobs is
running, so go ahead without asking again. Then poll GetAgent every few minutes until it returns
ResourceNotFoundException.
```

Expected: `verify` says the agent is deregistered. The test account is reset after
the run, so the runtime, image and build project are not deleted here.
