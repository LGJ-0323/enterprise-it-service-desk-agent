import os


class Config:
    def __init__(self):
        self.mysql_host = os.getenv("MYSQL_HOST", "localhost")
        self.mysql_port = int(os.getenv("MYSQL_PORT", "3306"))
        self.mysql_user = os.getenv("MYSQL_USER", "root")
        self.mysql_password = os.getenv("MYSQL_PASSWORD", "")
        self.mysql_database = os.getenv("MYSQL_DATABASE", "company_it_problem")

        self.it_mcp_host = os.getenv("IT_MCP_HOST", "0.0.0.0")
        self.it_mcp_port = int(os.getenv("IT_MCP_PORT", "6601"))
        self.it_mcp_url = os.getenv("IT_MCP_URL", f"http://localhost:{self.it_mcp_port}")
        self.employee_mcp_port = int(os.getenv("EMPLOYEE_MCP_PORT", "6611"))
        self.employee_mcp_url = os.getenv("EMPLOYEE_MCP_URL", f"http://localhost:{self.employee_mcp_port}")
        self.knowledge_mcp_port = int(os.getenv("KNOWLEDGE_MCP_PORT", "6612"))
        self.knowledge_mcp_url = os.getenv("KNOWLEDGE_MCP_URL", f"http://localhost:{self.knowledge_mcp_port}")
        self.ticket_mcp_port = int(os.getenv("TICKET_MCP_PORT", "6613"))
        self.ticket_mcp_url = os.getenv("TICKET_MCP_URL", f"http://localhost:{self.ticket_mcp_port}")

        self.router_host = os.getenv("ROUTER_HOST", "0.0.0.0")
        self.router_port = int(os.getenv("ROUTER_PORT", "6602"))
        self.router_base_url = os.getenv("IT_AGENT_ROUTER_BASE_URL", os.getenv("OPENAI_BASE_URL", ""))
        default_router_model = (
            "qwen-plus"
            if "dashscope.aliyuncs.com" in self.router_base_url
            else "gpt-4.1-mini"
        )
        self.router_model = os.getenv("IT_AGENT_ROUTER_MODEL", default_router_model)
        self.router_api_key = os.getenv("IT_AGENT_ROUTER_API_KEY", os.getenv("OPENAI_API_KEY", ""))
        self.router_temperature = float(os.getenv("IT_AGENT_ROUTER_TEMPERATURE", "0"))
        self.router_timeout = float(os.getenv("IT_AGENT_ROUTER_TIMEOUT", "20"))

        self.api_host = os.getenv("IT_AGENT_API_HOST", "0.0.0.0")
        self.api_port = int(os.getenv("IT_AGENT_API_PORT", "6500"))
        self.api_token = os.getenv("IT_AGENT_API_TOKEN", "")
        self.default_employee_id = os.getenv("IT_AGENT_DEFAULT_EMPLOYEE_ID", "E1001")

        self.kb_embedding_model = os.getenv(
            "IT_KB_EMBEDDING_MODEL",
            "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        )
        self.kb_vector_weight = float(os.getenv("IT_KB_VECTOR_WEIGHT", "0.65"))
        self.kb_keyword_weight = float(os.getenv("IT_KB_KEYWORD_WEIGHT", "0.35"))
        self.kb_vector_min_score = float(os.getenv("IT_KB_VECTOR_MIN_SCORE", "0.30"))
