# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Two async orchestrators in one context each keep their own message list."""

import asyncio
import gc
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any
from weakref import ref

import pytest
from strands import tool
from strands.models import Model
from strands.types.content import Message, Messages

from agent_builder_sdk.agent_factory import create_default_async_orchestrator
from agent_builder_sdk.custom_types.orchestrator_agent_types import (
    ConversationContext,
    ProcessMessageRequest,
)
from agent_builder_sdk.orchestrator_strands.base_orchestrator import (
    AsyncBaseOrchestrator,
    messages_var,
)


class _ScriptedModel(Model):
    """Calls the tool named ``tool_name`` once, then replies with ``reply``."""

    def __init__(self, reply: str, tool_name: str | None = None) -> None:
        self.reply, self.tool_name = reply, tool_name
        self.requests: list[Messages] = []

    def update_config(self, **model_config: Any) -> None:
        pass

    def get_config(self) -> dict[str, Any]:
        return {}

    def structured_output(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError

    async def stream(
        self, messages: Messages, *args: Any, **kwargs: Any
    ) -> AsyncGenerator[Any, None]:
        self.requests.append(list(messages))
        yield {"messageStart": {"role": "assistant"}}
        if self.tool_name and len(self.requests) == 1:
            use = {"name": self.tool_name, "toolUseId": "call-1"}
            yield {"contentBlockStart": {"start": {"toolUse": use}}}
            yield {"contentBlockDelta": {"delta": {"toolUse": {"input": "{}"}}}}
            stop_reason = "tool_use"
        else:
            yield {"contentBlockDelta": {"delta": {"text": self.reply}}}
            stop_reason = "end_turn"
        yield {"contentBlockStop": {}}
        yield {"messageStop": {"stopReason": stop_reason}}


def _text(role: Any, text: str) -> Message:
    return {"role": role, "content": [{"text": text}]}


def _request(text: str, user_id: str) -> ProcessMessageRequest:
    return ProcessMessageRequest(message=text, context=ConversationContext(user_id=user_id))


def _blocks(messages: Messages) -> list[tuple[str, str]]:
    """The role and the kind (or the text) of each content block."""
    return [
        (message["role"], str(block.get("text") or next(iter(block))))
        for message in messages
        for block in message["content"]
    ]


@pytest.mark.parametrize("how", ["awaited", "task", "thread"])
async def test_a_tool_runs_a_second_orchestrator(how: str, tmp_path: Path) -> None:
    """The turn of the second agent leaves the messages of the turn that called the tool alone."""
    helper_model = _ScriptedModel("Paris")
    helper = create_default_async_orchestrator(
        storage_dir=str(tmp_path / "helper"), system_prompt="Helper", model=helper_model
    )

    @tool
    async def ask_helper() -> str:
        """Ask the helper."""
        turn = helper.process_message_async(_request("Capital of France?", "helper-user"))
        if how == "task":
            return str(await asyncio.create_task(turn))
        if how == "thread":
            return str(await asyncio.to_thread(asyncio.run, turn))
        return str(await turn)

    chat_model = _ScriptedModel("It is Paris", tool_name="ask_helper")
    chat = create_default_async_orchestrator(
        storage_dir=str(tmp_path / "chat"),
        system_prompt="Chat",
        model=chat_model,
        custom_tools=[ask_helper],
    )

    result = await chat.process_message_async(_request("Ask the helper.", "user-1"))

    assert str(result).strip() == "It is Paris"
    assert _blocks(chat_model.requests[1]) == [
        ("user", "Ask the helper."),
        ("assistant", "toolUse"),
        ("user", "toolResult"),
    ]
    assert _blocks(helper_model.requests[0]) == [("user", "Capital of France?")]


def test_messages_given_to_one_agent_stay_with_it() -> None:
    first = AsyncBaseOrchestrator(
        system_prompt="", model=_ScriptedModel("a"), messages=[_text("user", "first")]
    )
    second = AsyncBaseOrchestrator(system_prompt="", model=_ScriptedModel("b"))

    assert _blocks(first.messages) == [("user", "first")]
    assert second.messages == []

    second.messages = [_text("user", "second")]

    assert _blocks(first.messages) == [("user", "first")]
    assert _blocks(second.messages) == [("user", "second")]


async def test_messages_set_in_a_task_stay_in_the_task() -> None:
    agent = AsyncBaseOrchestrator(
        system_prompt="", model=_ScriptedModel("a"), messages=[_text("user", "outer")]
    )

    async def set_messages() -> None:
        agent.messages = [_text("user", "inner")]

    await asyncio.create_task(set_messages())

    assert _blocks(agent.messages) == [("user", "outer")]


def test_the_list_of_a_deleted_agent_is_dropped() -> None:
    agents = [
        AsyncBaseOrchestrator(system_prompt="", model=_ScriptedModel(name)) for name in ("a", "b")
    ]
    assert {ref(agent) for agent in agents} <= messages_var.get().keys()

    del agents
    gc.collect()
    last = AsyncBaseOrchestrator(system_prompt="", model=_ScriptedModel("c"))

    assert last in [agent() for agent in messages_var.get()]
    assert None not in [agent() for agent in messages_var.get()]
