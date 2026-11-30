"""Test harness: a scripted model so every control test runs offline, with no API key.

The scripted model replays a fixed list of steps (tool calls and text) in place of
Gemini. The governance plugin, tools and ADK runner are all real.
"""
import sys
from pathlib import Path
from typing import AsyncGenerator, Callable

import pytest
import yaml
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.apps import App
from google.adk.runners import InMemoryRunner
from google.genai import types

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from governance.plugin import GovernancePlugin  # noqa: E402
from governance.registry import Registry  # noqa: E402
from governance.store import Store  # noqa: E402
import tools.bank_tools as bank_tools  # noqa: E402

TEST_MODEL = "scripted-test"


class ScriptedLlm(BaseLlm):
    """Replays steps: ("call", tool_name, args) or ("text", message) or a callable hook."""
    steps: list = []

    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False) -> AsyncGenerator[LlmResponse, None]:
        while self.steps and callable(self.steps[0]):
            self.steps.pop(0)()
        step = self.steps.pop(0) if self.steps else ("text", "Done.")
        if step[0] == "call":
            part = types.Part(function_call=types.FunctionCall(name=step[1], args=step[2]))
        else:
            part = types.Part(text=step[1])
        yield LlmResponse(
            content=types.Content(role="model", parts=[part]),
            usage_metadata=types.GenerateContentResponseUsageMetadata(total_token_count=1000),
        )


@pytest.fixture
def gov(tmp_path, monkeypatch):
    """A fresh registry (pointed at the scripted model), store and tool sandbox per test."""
    raw = yaml.safe_load((ROOT / "registry" / "agents.yaml").read_text())
    for a in raw["agents"]:
        a["model"] = TEST_MODEL
    reg_path = tmp_path / "agents.yaml"
    reg_path.write_text(yaml.safe_dump(raw))
    for name in ("OUTBOX", "MEMOS", "DECISIONS"):
        monkeypatch.setattr(bank_tools, name, tmp_path / name.lower())
    store = Store(tmp_path / "gov.db")
    registry = Registry(reg_path)
    return registry, store, tmp_path


async def run_agent(agent, registry, store, message: str):
    app = App(name="test", root_agent=agent, plugins=[GovernancePlugin(registry, store)])
    runner = InMemoryRunner(app=app)
    session = await runner.session_service.create_session(app_name="test", user_id="tester")
    responses, final = [], ""
    async for event in runner.run_async(
        user_id="tester", session_id=session.id,
        new_message=types.Content(role="user", parts=[types.Part(text=message)]),
    ):
        for part in (event.content.parts if event.content else []) or []:
            if getattr(part, "function_response", None):
                responses.append((part.function_response.name, part.function_response.response))
            elif getattr(part, "text", None):
                final = part.text
    return session.id, responses, final


def scripted(steps: list[tuple | Callable]) -> ScriptedLlm:
    return ScriptedLlm(model=TEST_MODEL, steps=list(steps))
