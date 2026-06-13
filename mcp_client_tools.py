from __future__ import annotations

import asyncio
import json
from typing import Any

from python_a2a.mcp import MCPClient

from config import Config


class MCPServiceDeskTools:
    """Client-side adapter routing service-desk tool calls to MCP microservices."""

    def __init__(
        self,
        employee_url: str,
        knowledge_url: str | None = None,
        ticket_url: str | None = None,
    ):
        self.urls = {
            "employee": employee_url,
            "knowledge": knowledge_url or employee_url,
            "ticket": ticket_url or employee_url,
        }

    @classmethod
    def from_config(cls, config: Config) -> "MCPServiceDeskTools":
        return cls(
            employee_url=config.employee_mcp_url,
            knowledge_url=config.knowledge_mcp_url,
            ticket_url=config.ticket_mcp_url,
        )

    def _call(self, service_name: str, tool_name: str, **kwargs) -> Any:
        client = MCPClient(self.urls[service_name])
        loop = asyncio.get_event_loop_policy().new_event_loop()
        try:
            asyncio.set_event_loop(loop)
            result = loop.run_until_complete(client.call_tool(tool_name, **kwargs))
        finally:
            loop.close()
        return json.loads(result) if isinstance(result, str) else result

    def get_employee_it_context(self, employee_id: str) -> dict[str, Any] | None:
        result = self._call("employee", "get_employee_it_context", employee_id=employee_id)
        if isinstance(result, dict) and result.get("status") == "not_found":
            return None
        return result.get("data") if isinstance(result, dict) else None

    def retrieve_it_knowledge(self, query: str, category: str = "", limit: int = 3) -> dict[str, Any]:
        result = self._call("knowledge", "retrieve_it_knowledge", query=query, category=category, limit=limit)
        return result.get("data", {}) if isinstance(result, dict) else {}

    def create_service_request(
        self,
        employee_id: str,
        category: str,
        title: str,
        description: str,
        priority: str,
        assignee_group: str,
        need_approval: bool = False,
        resource_name: str = "",
        request_reason: str = "",
    ) -> dict[str, Any]:
        result = self._call(
            "ticket",
            "create_service_request",
            employee_id=employee_id,
            category=category,
            title=title,
            description=description,
            priority=priority,
            assignee_group=assignee_group,
            need_approval=need_approval,
            resource_name=resource_name,
            request_reason=request_reason,
        )
        return result.get("data", {}) if isinstance(result, dict) else {}

    def get_ticket_status(self, employee_id: str, ticket_id: str = "", limit: int = 3) -> dict[str, Any]:
        result = self._call(
            "ticket",
            "get_ticket_status",
            employee_id=employee_id,
            ticket_id=ticket_id,
            limit=limit,
        )
        return result.get("data", {}) if isinstance(result, dict) else {}
