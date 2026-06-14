from __future__ import annotations

"""
MCP 服务端工具适配器（客户端）

该模块封装了对 MCP（microservice control plane）微服务的同步调用，用于获取员工上下文、
知识库检索、服务目录、工单与审批等操作。底层使用 python_a2a.mcp.MCPClient 进行 RPC 调用，
本地使用同步 API（通过临时事件循环）封装异步调用以便上层方便使用。
"""

import asyncio
import json
from typing import Any

from python_a2a.mcp import MCPClient

from config import Config


class MCPServiceDeskTools:
    """Client-side adapter routing service-desk tool calls to MCP microservices.

    说明：上层可以通过 MCPServiceDeskTools.from_config(config) 快速构造实例并调用工具方法。
    所有方法都返回后端的 data 部分或在未找到时返回 None/空字典。
    """

    def __init__(self, employee_url: str, knowledge_url: str | None = None, ticket_url: str | None = None):
        # 支持把不同后端路径映射到同一客户端（默认都使用 employee_url）
        self.urls = {
            "employee": employee_url,
            "knowledge": knowledge_url or employee_url,
            "ticket": ticket_url or employee_url,
        }

    @classmethod
    def from_config(cls, config: Config) -> "MCPServiceDeskTools":
        """通过 Config 快速构造 MCPServiceDeskTools 实例。"""
        return cls(
            employee_url=config.employee_mcp_url,
            knowledge_url=config.knowledge_mcp_url,
            ticket_url=config.ticket_mcp_url,
        )

    def _call(self, service_name: str, tool_name: str, **kwargs) -> Any:
        """内部封装：同步调用 MCPClient 的异步工具方法并返回解析后的结果。

        实现细节：为每次调用创建独立的事件循环并在最后关闭，避免影响宿主进程的全局事件循环。
        返回值：若后端返回字符串形式的 JSON 则解析为对象，否则直接返回原始结果。
        """
        client = MCPClient(self.urls[service_name])
        loop = asyncio.get_event_loop_policy().new_event_loop()
        try:
            asyncio.set_event_loop(loop)
            result = loop.run_until_complete(client.call_tool(tool_name, **kwargs))
        finally:
            loop.close()
        return json.loads(result) if isinstance(result, str) else result

    def get_employee_it_context(self, employee_id: str) -> dict[str, Any] | None:
        """请求员工 IT 上下文（包含员工信息、主管、资产与最近工单等）。

        返回后端 data 字段或当未找到时返回 None。
        """
        result = self._call("employee", "get_employee_it_context", employee_id=employee_id)
        if isinstance(result, dict) and result.get("status") == "not_found":
            return None
        return result.get("data") if isinstance(result, dict) else None

    def retrieve_it_knowledge(self, query: str, category: str = "", limit: int = 3) -> dict[str, Any]:
        """调用知识库检索，返回包含 hits/top_score/answer_hint 等信息的字典。

        若后端返回异常结构，返回空的字典作为兜底。
        """
        result = self._call("knowledge", "retrieve_it_knowledge", query=query, category=category, limit=limit)
        return result.get("data", {}) if isinstance(result, dict) else {}

    def get_service_catalog_item(
        self,
        query: str = "",
        request_type: str = "",
        category: str = "",
        resource_name: str = "",
    ) -> dict[str, Any] | None:
        """查询服务目录项（用于服务请求/权限申请的表单模版匹配）。

        返回匹配的目录项 data 或 None。
        """
        result = self._call(
            "ticket",
            "get_service_catalog_item",
            query=query,
            request_type=request_type,
            category=category,
            resource_name=resource_name,
        )
        return result.get("data") if isinstance(result, dict) else None

    def get_sla_policy(self, request_type: str, priority: str, category: str = "") -> dict[str, Any] | None:
        """获取匹配的 SLA 策略（用于决定响应/解决时限及升级策略）。"""
        result = self._call(
            "ticket",
            "get_sla_policy",
            request_type=request_type,
            priority=priority,
            category=category,
        )
        return result.get("data") if isinstance(result, dict) else None

    def create_service_request(
        self,
        employee_id: str,
        request_type: str,
        category: str,
        title: str,
        description: str,
        priority: str,
        assignee_group: str = "",
        need_approval: bool = False,
        resource_name: str = "",
        request_reason: str = "",
        change_scope: str = "",
    ) -> dict[str, Any]:
        """请求后端创建服务请求（高层封装，返回合并后的数据结构）。"""
        result = self._call(
            "ticket",
            "create_service_request",
            employee_id=employee_id,
            request_type=request_type,
            category=category,
            title=title,
            description=description,
            priority=priority,
            assignee_group=assignee_group,
            need_approval=need_approval,
            resource_name=resource_name,
            request_reason=request_reason,
            change_scope=change_scope,
        )
        return result.get("data", {}) if isinstance(result, dict) else {}

    def get_ticket_status(self, employee_id: str, ticket_id: str = "", limit: int = 3) -> dict[str, Any]:
        """获取指定员工的工单状态或特定工单的详细信息。"""
        result = self._call("ticket", "get_ticket_status", employee_id=employee_id, ticket_id=ticket_id, limit=limit)
        return result.get("data", {}) if isinstance(result, dict) else {}
