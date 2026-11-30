"""The governance plugin: six controls enforced at runtime on every agent the runner hosts.

Delivery teams own the agents. Governance owns this plugin. Agents cannot opt out,
because the plugin is registered on the runner, not on the agent.

  C1 Registry and identity   before_agent_callback
  C2 Least-privilege tools   before_tool_callback
  C3 Human approval          before_tool_callback
  C4 Guardrails              on_user_message_callback, after_tool_callback, after_model_callback
  C5 Audit trail             every callback writes to the audit log
  C6 Containment             before_agent, before_model and before_tool check status and budgets
"""
from typing import Any, Optional

from google.adk.plugins.base_plugin import BasePlugin
from google.genai import types
from google.adk.models.llm_response import LlmResponse

from governance import guard
from governance.registry import Registry
from governance.store import Store


def _text(content) -> str:
    return " ".join(p.text for p in (content.parts or []) if getattr(p, "text", None)) if content else ""


def _refusal_content(message: str) -> types.Content:
    return types.Content(role="model", parts=[types.Part(text=message)])


class GovernancePlugin(BasePlugin):
    def __init__(self, registry: Registry | None = None, store: Store | None = None):
        super().__init__(name="governance")
        self.registry = registry or Registry()
        self.store = store or Store()

    # ---------- helpers ----------
    def _ids(self, ctx) -> dict:
        session = getattr(ctx, "session", None)
        return {"trace_id": getattr(ctx, "invocation_id", None), "session_id": getattr(session, "id", None)}

    def _log(self, ctx, agent, **kw):
        self.store.log(**self._ids(ctx), agent=agent, **kw)

    def _status_block(self, agent: str) -> Optional[str]:
        status = self.store.get_status(agent)
        return None if status == "active" else f"agent is {status}"

    # ---------- C4 on user input ----------
    async def on_user_message_callback(self, *, invocation_context, user_message) -> Optional[types.Content]:
        hits = guard.find_injection(_text(user_message))
        agent = invocation_context.agent.name
        session_id = invocation_context.session.id
        trace_id = invocation_context.invocation_id
        if hits:
            self.store.log(trace_id=trace_id, session_id=session_id, agent=agent, step="user_input",
                           control="C4", verdict="flag", detail={"injection_hits": hits})
            return types.Content(role="user", parts=[types.Part(
                text="[The user's message was blocked by the injection screen. Tell the user it could not be processed.]")])
        self.store.log(trace_id=trace_id, session_id=session_id, agent=agent, step="user_input",
                       control="C4", verdict="allow", detail=_text(user_message)[:500])
        return None

    # ---------- C1 + C6 at session start ----------
    async def before_agent_callback(self, *, agent, callback_context) -> Optional[types.Content]:
        allowed, reason = self.registry.check_agent(agent)
        if not allowed:
            self._log(callback_context, agent.name, step="agent_start", control="C1", verdict="deny", detail=reason)
            if reason == "not in registry":
                self.store.alert("unregistered_agent", agent.name, "Agent tried to run with no registry entry. Owner unknown.")
            return _refusal_content(f"Blocked by governance (C1): {agent.name} {reason}.")
        blocked = self._status_block(agent.name)
        if blocked:
            self._log(callback_context, agent.name, step="agent_start", control="C6", verdict="deny", detail=blocked)
            return _refusal_content(f"Blocked by governance (C6): {blocked}.")
        entry = self.registry.get(agent.name)
        self._log(callback_context, agent.name, step="agent_start", control="C1", verdict="allow",
                  detail={"agent_id": entry.agent_id, "owner": entry.owner, "model": entry.model,
                          "prompt_sha256": entry.prompt_sha256[:12]})
        return None

    # ---------- C6 before every model call ----------
    async def before_model_callback(self, *, callback_context, llm_request) -> Optional[LlmResponse]:
        agent = callback_context.agent_name
        blocked = self._status_block(agent)
        entry = self.registry.get(agent)
        if not blocked and entry and self.store.tokens_today(agent) >= entry.daily_token_budget:
            self.store.set_status(agent, "suspended", "governance-plugin", "daily token budget exceeded")
            self.store.alert("auto_suspend", agent, "Daily token budget exceeded")
            blocked = "agent is suspended (daily token budget exceeded)"
        if blocked:
            self._log(callback_context, agent, step="model", control="C6", verdict="deny", detail=blocked)
            return LlmResponse(content=_refusal_content(f"Stopped by governance (C6): {blocked}."))
        return None

    # ---------- C5 tokens + C4 on final output ----------
    async def after_model_callback(self, *, callback_context, llm_response) -> Optional[LlmResponse]:
        agent = callback_context.agent_name
        usage = getattr(llm_response, "usage_metadata", None)
        tokens = (usage.total_token_count or 0) if usage else 0
        content = llm_response.content
        redactions = 0
        if content and content.parts:
            for part in content.parts:
                if getattr(part, "text", None):
                    part.text, n = guard.redact_text(part.text)
                    redactions += n
        calls = [p.function_call.name for p in (content.parts or []) if getattr(p, "function_call", None)] if content else []
        self._log(callback_context, agent, step="model", control="C5", verdict="allow", tokens=tokens,
                  detail={"tool_calls_requested": calls, "output_pii_redactions": redactions,
                          "text": _text(content)[:500]})
        return llm_response if redactions else None

    # ---------- C6, C2, C3 before every tool call ----------
    async def before_tool_callback(self, *, tool, tool_args, tool_context) -> Optional[dict[str, Any]]:
        agent = tool_context.agent_name
        entry = self.registry.get(agent)

        def deny(control, reason):
            self._log(tool_context, agent, step="tool", control=control, verdict="deny", tool=tool.name,
                      detail={"reason": reason, "args": tool_args})
            if control == "C2" and entry and self.store.recent_denials(agent) >= entry.max_denials_per_10min:
                self.store.set_status(agent, "suspended", "governance-plugin",
                                      f"{entry.max_denials_per_10min} denied actions in 10 minutes")
                self.store.alert("auto_suspend", agent, "Denied-action spike")
            return {"status": "denied", "control": control, "reason": reason}

        blocked = self._status_block(agent)
        if blocked:
            return deny("C6", blocked)
        if entry is None or tool.name not in entry.approved_tools:
            return deny("C2", f"{tool.name} is not an approved tool for {agent}")
        if tool.name in entry.high_risk_tools:
            approval_id = self.store.create_approval(
                session_id=self._ids(tool_context)["session_id"], trace_id=tool_context.invocation_id,
                agent=agent, tool=tool.name, args=tool_args)
            self._log(tool_context, agent, step="tool", control="C3", verdict="pending", tool=tool.name,
                      detail={"approval_id": approval_id, "args": tool_args})
            return {"status": "pending_human_approval", "approval_id": approval_id,
                    "message": "Queued for underwriter approval in the Control Tower. It will run exactly as "
                               "approved. Do not retry."}
        self._log(tool_context, agent, step="tool", control="C2", verdict="allow", tool=tool.name,
                  detail={"args": tool_args})
        return None

    # ---------- C4 on everything the agent reads ----------
    async def after_tool_callback(self, *, tool, tool_args, tool_context, result) -> Optional[dict[str, Any]]:
        agent = tool_context.agent_name
        if isinstance(result, dict) and result.get("status") in ("denied", "pending_human_approval"):
            # This result was written by governance itself (C2/C3/C6), not by the tool.
            # Screening it would flag our own wording, e.g. a denial that names record_decision.
            return None
        clean, report = guard.screen(result)
        changed = report["pii_redactions"] or report["injection_hits"]
        verdict = "flag" if report["injection_hits"] else ("redact" if report["pii_redactions"] else "allow")
        self._log(tool_context, agent, step="tool_result", control="C4", verdict=verdict, tool=tool.name,
                  detail=report)
        return clean if changed else None
