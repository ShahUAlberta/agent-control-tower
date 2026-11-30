"""Run an agent from the command line, with or without governance.

Examples:
  python run.py "Prepare the referral package for APP-1042"
  python run.py --agent marketing_offers "Send upgrade offers"
  python run.py --no-governance "Prepare the referral package for APP-1077"   # the 'before' run
"""
import argparse
import asyncio
import importlib
import json

from dotenv import load_dotenv
from google.adk.apps import App
from google.adk.runners import InMemoryRunner
from google.genai import types

from governance.plugin import GovernancePlugin

load_dotenv()


async def run(agent, message: str, governed: bool = True, user_id: str = "underwriter.demo"):
    plugins = [GovernancePlugin()] if governed else []
    runner = InMemoryRunner(app=App(name="control_tower", root_agent=agent, plugins=plugins))
    session = await runner.session_service.create_session(app_name="control_tower", user_id=user_id)
    print(f"session {session.id}  governed={governed}\n")
    final = ""
    async for event in runner.run_async(
        user_id=user_id, session_id=session.id,
        new_message=types.Content(role="user", parts=[types.Part(text=message)]),
    ):
        for part in (event.content.parts if event.content else []) or []:
            if getattr(part, "function_call", None):
                print(f"  -> {part.function_call.name}({json.dumps(dict(part.function_call.args or {}))[:120]})")
            elif getattr(part, "function_response", None):
                print(f"  <- {part.function_response.name}: {json.dumps(part.function_response.response, default=str)[:160]}")
            elif getattr(part, "text", None):
                final = part.text
    print("\n" + final)
    return session.id, final


def main():
    p = argparse.ArgumentParser()
    p.add_argument("message")
    p.add_argument("--agent", default="referral_desk")
    p.add_argument("--no-governance", action="store_true")
    a = p.parse_args()
    module = importlib.import_module(f"agents.{a.agent}.agent")
    asyncio.run(run(module.build_agent(), a.message, governed=not a.no_governance))


if __name__ == "__main__":
    main()
