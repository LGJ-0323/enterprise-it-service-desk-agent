import json
import logging

import uvicorn
from python_a2a.mcp import FastMCP, create_fastapi_app

from config import Config
from tools import ServiceDeskTools


"""
Ticket MCP Server

此脚本启动一个基于 python_a2a 的轻量 MCP（microservice control plane）服务，
对外暴露与工单相关的工具接口（服务目录项匹配、SLA 查询、创建服务请求、查询工单状态等）。

设计说明：
  - 使用 FastMCP 定义若干工具（server.tool 装饰器），并通过 create_fastapi_app 将其暴露为 FastAPI 应用。
  - tools 为 `ServiceDeskTools` 的同步封装，直接访问数据库与业务逻辑。
  - 返回值均为 JSON 字符串（形如 {"status":"success","data": ...}），以便 MCP 客户端统一解析。
"""


logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def to_json(payload) -> str:
    """把任意可 JSON 序列化的 payload 转为 JSON 字符串并确保中文不被转义。

    返回值：UTF-8 编码的 JSON 字符串（ensure_ascii=False）。
    """
    return json.dumps(payload, ensure_ascii=False)


def create_ticket_mcp_server():
    """
    构建并运行 Ticket Workflow MCP 服务。

    步骤：
      1. 从 Config 读取配置信息（端口、数据库等）
      2. 用本地的 ServiceDeskTools 构造工具实例（封装数据库/业务逻辑）
      3. 使用 FastMCP 注册若干工具函数（使用 @server.tool 装饰器）
      4. 生成 FastAPI 应用并通过 uvicorn 启动
    """
    # 加载配置与业务工具实例
    conf = Config()
    tools = ServiceDeskTools(conf)

    # 创建 MCP 服务描述（name/description/version）
    server = FastMCP(
        name="TicketWorkflowMCP",
        description="Enterprise IT ticket workflow, catalog, SLA, and approval tools.",
        version="2.0.0",
    )

    # ------------------------------------------------------------------
    # 定义 MCP 工具：get_service_catalog_item
    # 说明：按 query/request_type/category/resource_name 在服务目录中匹配最合适的目录项
    # 返回：{"status":"success","data": item_or_none}
    @server.tool(name="get_service_catalog_item", description="Match a service catalog item by request type, category, query, and resource name.")
    def get_service_catalog_item(query: str = "", request_type: str = "", category: str = "", resource_name: str = "") -> str:
        item = tools.get_service_catalog_item(query=query, request_type=request_type, category=category, resource_name=resource_name)
        return to_json({"status": "success", "data": item})

    # ------------------------------------------------------------------
    # 定义 MCP 工具：get_sla_policy
    # 说明：根据 request_type/priority/category 查询匹配的 SLA 策略（或 None）
    @server.tool(name="get_sla_policy", description="Look up the SLA policy by request type, category, and priority.")
    def get_sla_policy(request_type: str, priority: str, category: str = "") -> str:
        policy = tools.get_sla_policy(request_type=request_type, priority=priority, category=category)
        return to_json({"status": "success", "data": policy})

    # ------------------------------------------------------------------
    # 定义 MCP 工具：create_service_request
    # 说明：创建服务请求（高层封装，会同时创建工单、审批、通知、问题记录等）
    # 参数：详见函数签名，与 ServiceDeskTools.create_service_request 保持一致
    # 返回：包含 ticket/approval/notification/catalog_item/sla 等信息的复合结构
    @server.tool(name="create_service_request", description="Create enterprise ticket with optional approval, SLA, escalation, and problem link.")
    def create_service_request(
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
    ) -> str:
        request = tools.create_service_request(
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
        return to_json({"status": "success", "data": request})

    # ------------------------------------------------------------------
    # 定义 MCP 工具：get_ticket_status
    # 说明：查询单个工单或返回员工最近的若干工单
    @server.tool(name="get_ticket_status", description="Get one ticket by ID or recent tickets for an employee.")
    def get_ticket_status(employee_id: str, ticket_id: str = "", limit: int = 3) -> str:
        return to_json({"status": "success", "data": tools.get_ticket_status(employee_id, ticket_id, limit)})

    # 把 MCP server 转为 FastAPI app 并使用 uvicorn 运行
    app = create_fastapi_app(server)
    logger.info("Ticket MCP listening on http://localhost:%s", conf.ticket_mcp_port)
    uvicorn.run(app, host=conf.it_mcp_host, port=conf.ticket_mcp_port)


if __name__ == "__main__":
    create_ticket_mcp_server()
