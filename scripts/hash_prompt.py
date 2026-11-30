"""Print the prompt hash and model of an agent, for its registry entry.

Run: python scripts/hash_prompt.py referral_desk
"""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from governance.registry import model_name, prompt_hash  # noqa: E402

name = sys.argv[1] if len(sys.argv) > 1 else "referral_desk"
agent = importlib.import_module(f"agents.{name}.agent").build_agent()
print(f"prompt_sha256: {prompt_hash(agent.instruction)}")
print(f"model: {model_name(agent.model)}")
