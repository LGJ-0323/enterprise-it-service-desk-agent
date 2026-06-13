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


def create_employee_mcp_server():
    conf = Config()
    tools = ServiceDeskTools(conf)
    server = FastMCP(
        name="EmployeeContextMCP",
        description="Aggregated employee IT context tool.",
        version="1.0.0",
    )

    @server.tool(name="get_employee_it_context", description="Get employee, manager, assets, and recent ticket signals.")
    def get_employee_it_context(employee_id: str) -> str:
        context = tools.get_employee_it_context(employee_id)
        return to_json({"status": "success", "data": context} if context else {"status": "not_found"})

    app = create_fastapi_app(server)
    logger.info("Employee MCP listening on http://localhost:%s", conf.employee_mcp_port)
    uvicorn.run(app, host=conf.it_mcp_host, port=conf.employee_mcp_port)


if __name__ == "__main__":
    create_employee_mcp_server()
