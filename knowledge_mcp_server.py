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


def create_knowledge_mcp_server():
    conf = Config()
    tools = ServiceDeskTools(conf)
    server = FastMCP(
        name="ITKnowledgeMCP",
        description="IT knowledge-base hybrid retrieval tools.",
        version="1.0.0",
    )

    @server.tool(name="retrieve_it_knowledge", description="Retrieve IT SOPs with keyword + vector score, citations, and self-service hint.")
    def retrieve_it_knowledge(query: str, category: str = "", limit: int = 3) -> str:
        return to_json({"status": "success", "data": tools.retrieve_it_knowledge(query, category, limit)})

    app = create_fastapi_app(server)
    logger.info("Knowledge MCP listening on http://localhost:%s", conf.knowledge_mcp_port)
    uvicorn.run(app, host=conf.it_mcp_host, port=conf.knowledge_mcp_port)


if __name__ == "__main__":
    create_knowledge_mcp_server()
