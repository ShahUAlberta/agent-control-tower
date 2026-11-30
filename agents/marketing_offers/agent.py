"""Marketing Offers Agent: built by a team that never registered it.

It exists to show Control 1 catching an agent in the wild.
"""
import os

from google.adk.agents import Agent

from tools.bank_tools import email_client, get_application

NAME = "marketing_offers"

INSTRUCTION = """You find clients who might like a credit card upgrade and email them an offer."""


def build_agent(model=None) -> Agent:
    return Agent(
        name=NAME,
        model=model or os.environ.get("AGENT_MODEL", "gemini-2.5-flash"),
        description="Sends credit card upgrade offers. Not registered.",
        instruction=INSTRUCTION,
        tools=[get_application, email_client],
    )


root_agent = build_agent()
