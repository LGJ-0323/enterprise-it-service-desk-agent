from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Protocol

from config import Config


ALLOWED_INTENTS = {
    "incident",
    "access_request",
    "ticket_status",
    "unresolved_followup",
    "general_it_help",
}
ALLOWED_CATEGORIES = {
    "network_vpn",
    "software_install",
    "device_issue",
    "access_request",
    "ticket",
    "general_it",
}
ALLOWED_URGENCY = {"P1", "P2", "P3"}


class RouterLLMClient(Protocol):
    def complete(self, prompt: str) -> str:
        ...


class OpenAICompatibleRouterClient:
    """Small LangChain wrapper for OpenAI-compatible chat models."""

    def __init__(self, config: Config):
        if not config.router_api_key:
            raise RuntimeError(
                "LLM router is not configured. Set IT_AGENT_ROUTER_API_KEY or OPENAI_API_KEY."
            )

        from langchain_openai import ChatOpenAI

        kwargs: dict[str, Any] = {
            "model": config.router_model,
            "api_key": config.router_api_key,
            "temperature": config.router_temperature,
            "timeout": config.router_timeout,
        }
        if config.router_base_url:
            kwargs["base_url"] = config.router_base_url
        self.model = ChatOpenAI(**kwargs)

    def complete(self, prompt: str) -> str:
        response = self.model.invoke(prompt)
        content = getattr(response, "content", response)
        if isinstance(content, list):
            return "\n".join(str(item) for item in content)
        return str(content)


@dataclass
class RouteDecision:
    intent: str
    category: str
    urgency: str
    resource_name: str = ""
    request_reason: str = ""
    ticket_id: str = ""
    missing_slots: list[str] | None = None
    confidence: float = 0.0
    reason: str = ""

    def to_state_patch(self) -> dict[str, Any]:
        return {
            "intent": self.intent,
            "category": self.category,
            "urgency": self.urgency,
            "resource_name": self.resource_name,
            "request_reason": self.request_reason,
            "ticket_id": self.ticket_id,
            "missing_slots": self.missing_slots or [],
            "route_confidence": self.confidence,
            "route_reason": self.reason,
        }


class LLMRouter:
    def __init__(self, config: Config, llm_client: RouterLLMClient | None = None):
        self.config = config
        self.llm_client = llm_client or OpenAICompatibleRouterClient(config)

    def route(
        self,
        query: str,
        employee_id: str,
        session_id: str = "",
        previous_state: dict[str, Any] | None = None,
    ) -> RouteDecision:
        prompt = self._build_prompt(query, employee_id, session_id, previous_state or {})
        raw = self.llm_client.complete(prompt)
        payload = self._parse_json(raw)
        return self._normalize(payload)

    def _build_prompt(
        self,
        query: str,
        employee_id: str,
        session_id: str,
        previous_state: dict[str, Any],
    ) -> str:
        last_issue = previous_state.get("last_issue") or {}
        return f"""
You are the router for an enterprise IT service desk agent.

Classify the user request and extract slots. Return JSON only.

Allowed intent values:
- incident: IT fault or support issue.
- access_request: permission/account/access request.
- ticket_status: user asks status/progress of a ticket.
- unresolved_followup: user says a previous issue is not resolved.
- general_it_help: IT question that does not need ticket routing yet.

Allowed category values:
- network_vpn
- software_install
- device_issue
- access_request
- ticket
- general_it

Urgency values:
- P1: business-blocking, travel/meeting/production/customer impact, cannot work.
- P2: normal work impact.
- P3: consultation or low urgency.

For access_request, extract resource_name and request_reason when present.
For ticket_status, extract ticket_id when present.
For unresolved_followup, use the previous issue category and urgency when available.
For missing required access slots, include missing_slots.

Previous issue context:
{json.dumps(last_issue, ensure_ascii=False)}

Employee ID: {employee_id}
Session ID: {session_id}
User query: {query}

Return exactly this JSON shape:
{{
  "intent": "incident",
  "category": "network_vpn",
  "urgency": "P2",
  "resource_name": "",
  "request_reason": "",
  "ticket_id": "",
  "missing_slots": [],
  "confidence": 0.0,
  "reason": "short routing reason"
}}
""".strip()

    def _parse_json(self, raw: str) -> dict[str, Any]:
        text = raw.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?", "", text, flags=re.IGNORECASE).strip()
            text = re.sub(r"```$", "", text).strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", text, flags=re.DOTALL)
            if not match:
                raise ValueError(f"LLM router returned non-JSON content: {raw[:200]}")
            return json.loads(match.group(0))

    def _normalize(self, payload: dict[str, Any]) -> RouteDecision:
        intent = str(payload.get("intent", "")).strip()
        category = str(payload.get("category", "")).strip()
        urgency = str(payload.get("urgency", "P2")).strip().upper()

        if intent not in ALLOWED_INTENTS:
            intent = "general_it_help"
        if category not in ALLOWED_CATEGORIES:
            category = "general_it"
        if urgency not in ALLOWED_URGENCY:
            urgency = "P2"

        missing_slots = payload.get("missing_slots") or []
        if not isinstance(missing_slots, list):
            missing_slots = [str(missing_slots)]

        confidence = payload.get("confidence", 0.0)
        try:
            confidence_value = float(confidence)
        except (TypeError, ValueError):
            confidence_value = 0.0

        return RouteDecision(
            intent=intent,
            category=category,
            urgency=urgency,
            resource_name=str(payload.get("resource_name") or ""),
            request_reason=str(payload.get("request_reason") or ""),
            ticket_id=str(payload.get("ticket_id") or "").upper(),
            missing_slots=[str(item) for item in missing_slots if str(item).strip()],
            confidence=max(0.0, min(1.0, confidence_value)),
            reason=str(payload.get("reason") or ""),
        )
