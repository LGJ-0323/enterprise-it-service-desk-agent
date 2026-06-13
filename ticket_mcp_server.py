import json
import logging

import uvicorn
from python_a2a.mcp import FastMCP, create_fastapi_app

from config import Config
from tools import ServiceDeskTools


logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def to_json(payload) -> str:
    return json.dumps(payload, ensure_ascii=False)


def create_ticket_mcp_server():
    conf = Config()
    tools = ServiceDeskTools(conf)
    server = FastMCP(
        name="TicketWorkflowMCP",
        description="Service request creation and ticket status tools.",
        version="1.0.0",
    )

    @server.tool(name="create_service_request", description="Create ticket, optional approval, event, and notification.")
    def create_service_request(
        employee_id: str,
        category: str,
        title: str,
        description: str,
        priority: str,
        assignee_group: str,
        need_approval: bool = False,
        resource_name: str = "",
        request_reason: str = "",
    ) -> str:
        request = tools.create_service_request(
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
        return to_json({"status": "success", "data": request})

    @server.tool(name="get_ticket_status", description="Get one ticket by ID or recent tickets for an employee.")
    def get_ticket_status(employee_id: str, ticket_id: str = "", limit: int = 3) -> str:
        return to_json({"status": "success", "data": tools.get_ticket_status(employee_id, ticket_id, limit)})

    app = create_fastapi_app(server)
    logger.info("Ticket MCP listening on http://localhost:%s", conf.ticket_mcp_port)
    uvicorn.run(app, host=conf.it_mcp_host, port=conf.ticket_mcp_port)


if __name__ == "__main__":
    create_ticket_mcp_server()
