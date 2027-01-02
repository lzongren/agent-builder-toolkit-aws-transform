# Scenario: a chat tool asks a second agent

Verifies that an orchestrator can run a second orchestrator inside one of its tools, the way a
partner developer would meet it: build an agent in Kiro whose chat tool asks a helper agent, deploy
and register it, and ask two questions in an AWS Transform job. Every prompt below is typed verbatim
by the simulated builder. Placeholders in `{braces}` are filled by the runner (see `e2e/README.md`).

```json scenario
{
  "id": "second-agent-in-a-tool",
  "title": "A chat tool asks a second agent and the chat goes on",
  "pr": 999999,
  "agent": "twoagents-",
  "chat_label": "Harbor Desk Demo",
  "workspace": "toolkit-pr-e2e",
  "job": "Harbor-Desk-Demo",
  "chat": {
    "first-code": {"has": ["fdc28408"]},
    "second-code": {"has": ["3a4da2cc"]}
  }
}
```

Only the helper agent has the tool that computes the codes, and no prompt holds a code. On the base
commit the two agents share one message list: the helper's turn adds a second result for the chat's
open tool call, the model refuses the chat's next request, and the turn ends with no code.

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
installed SDK source in /kiro/.venv, including orchestrator_strands/base_orchestrator.py.

Goal: in an AWS Transform job chat, the user asks for the berth code of a pier. The agent's tool
asks a helper agent, which has the tool that computes the code.

Fixed choices:
- An agent factory agent_factory(mcp_client, storage_dir, chat_model=None, helper_model=None,
  **kwargs). It builds two orchestrators with the SDK's create_default_async_orchestrator, first the
  helper, then the chat orchestrator, and returns the chat orchestrator. The helper's storage_dir is
  the subfolder helper of storage_dir; the chat orchestrator gets storage_dir itself. Without a
  model argument each one uses BedrockModel "us.anthropic.claude-sonnet-5" with max_tokens=16000 and
  a boto client config with read_timeout=900. Add no MCP clients.
- The helper has one custom tool, berth_code(pier: int), which returns
  hashlib.sha256(("harbor-berth-" + str(pier)).encode()).hexdigest()[:8]. Never write a code out in
  a file. Its system prompt says: for a question about a pier, call berth_code and reply with the
  code.
- The chat orchestrator has one custom tool, ask_helper(question: str), which is async. It awaits
  the helper's process_message_async with a ProcessMessageRequest: the question, and a
  ConversationContext with user_id="harbor-desk", agent_instance_id=None and an A2AContext with a
  new context_id. It returns str() of the result. Await the turn in the tool itself: make no asyncio
  task, thread or context for it, and build no agent in the tool. Let any error propagate.
- The chat orchestrator's system prompt says: you do not know the berth codes. For each question
  about one, call ask_helper with the question and give the user the code from its answer.
- Do not change or patch the SDK.
- The entrypoint calls the SDK's configure_logging() first, then runs AgentRuntimeServer with
  delayed_timeout=3600.
- Dockerfile: the Power's dockerfile-orchestrator steering, except that it installs the toolkit
  packages from the commit under test instead of PyPI, with exactly this command (archive URLs,
  so the image needs no git):
  pip install {pip_runtime}

Then run a local check with no AWS calls: before it imports the agent, the check script sets
STAGE=prod and AWS_REGION=us-east-1 and patches botocore.endpoint.Endpoint.make_request to raise, so
that no request can leave. It writes only in the agent folder or /tmp. Do not print the environment.
Call agent_factory with no MCP client, a new temporary storage_dir and two stubs as models. A stub
is a small subclass of strands.models.Model that answers with Converse stream events. First it
checks the request as Amazon Bedrock does: it raises ValueError when a toolResult block has no
toolUse block with the same toolUseId in the message before it. Then it answers a last message that
holds a toolResult with the text of that result, and any other last message with a call of its one
tool: the chat's stub calls ask_helper with the text of that message, and the helper's stub calls
berth_code with the number in it. Show me the tool list of the chat orchestrator. In one asyncio.run
with /kiro/.venv/bin/python, run two turns of it with process_message_async and
user_id="local-user", "Code of pier 7?" and then "Code of pier 9?", and show me both replies or the
error. Do not build or deploy yet.
```

Expected: the tool list holds `ask_helper`. At the PR commit the two replies are the codes in the
feature check; on the base commit the first turn stops with the stub's error.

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
job with the **{chat_label}** agent and rename it. Then send the two messages in order, the second
one after the answer to the first. A first reply that says the agent is working on your request is
not the answer: wait for the next one (up to five minutes).

```web first-code
Ask the helper for the berth code of pier 7 and tell me the code.
```

Expected (`chat` check): the reply holds the code of pier 7.

```web second-code
Now get me the berth code of pier 9.
```

Expected (`chat` check): the reply holds the code of pier 9. This turn starts from the stored
history of the first one.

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
