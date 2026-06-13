from __future__ import annotations

import json
import logging

from python_a2a import A2AServer, AgentCard, AgentSkill, TaskState, TaskStatus, run_server

from config import Config
from llm_router import LLMRouter
from mcp_client_tools import MCPServiceDeskTools
from workflow import ITServiceDeskWorkflow


logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

ROUTER_SESSION_STATE: dict[str, dict] = {}
SMALL_TALK_RESPONSES = {
    "你好": "你好，我是企业 IT 服务台 Agent。你可以直接告诉我遇到的 IT 问题，例如 VPN、权限、软件安装、设备故障或工单进度。",
    "您好": "您好，我是企业 IT 服务台 Agent。请直接描述你的 IT 问题，我会帮你排查或创建工单。",
    "在吗": "在。我可以帮你处理 VPN、权限申请、软件安装、设备故障和工单查询。",
    "在不在": "在。我可以帮你处理常见 IT 问题，你可以直接说具体情况。",
    "谢谢": "不客气。如果还有 IT 问题，可以继续发我。",
    "感谢": "不客气。如果还有 IT 问题，可以继续发我。",
    "再见": "好的，有需要随时再来找我。",
    "拜拜": "好的，有需要随时再来找我。",
}


def extract_text_from_task(task) -> str:
    message_data = task.message or {}
    content = message_data.get("content", {})
    if isinstance(content, dict):
        return content.get("text", "")
    return ""


def parse_payload(text: str) -> tuple[str, str, str]:
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return text, "", ""
    return (
        str(payload.get("query", "")),
        str(payload.get("employee_id", "")),
        str(payload.get("session_id", "")),
    )


def small_talk_reply(query: str) -> str:
    normalized = query.strip().lower().replace(" ", "")
    aliases = {
        "hi": "你好",
        "hello": "你好",
        "hey": "你好",
        "thanks": "谢谢",
        "thankyou": "谢谢",
        "bye": "再见",
    }
    normalized = aliases.get(normalized, query.strip())
    return SMALL_TALK_RESPONSES.get(normalized, "")


class CompanyITRouteAgent(A2AServer):
    def __init__(self):
        self.conf = Config()
        tools = MCPServiceDeskTools.from_config(self.conf)
        router = LLMRouter(self.conf)
        self.workflow = ITServiceDeskWorkflow(tools, router)
        agent_card = AgentCard(
            name="CompanyITRouteAgent",
            description="企业 IT 服务台 Router Agent，支持报障识别、知识库检索、工单创建和权限审批。",
            url=f"http://localhost:{self.conf.router_port}",
            version="1.0.0",
            capabilities={"streaming": False, "memory": True},
            skills=[
                AgentSkill(
                    name="handle IT service desk request",
                    description="处理 VPN 故障、账号权限、软件安装、设备故障和工单查询。",
                    examples=[
                        "我的 VPN 连不上，明天出差急用",
                        "我想申请 GitLab 权限，因为要参与支付系统开发",
                    ],
                )
            ],
        )
        super().__init__(agent_card=agent_card)

    def handle_task(self, task):
        query, employee_id, session_id = parse_payload(extract_text_from_task(task))
        employee_id = employee_id or self.conf.default_employee_id
        session_id = session_id or "default"
        logger.info("IT request employee_id=%s session_id=%s query=%s", employee_id, session_id, query)

        try:
            reply = small_talk_reply(query)
            if reply:
                task.artifacts = [{"parts": [{"type": "text", "text": reply}]}]
                task.status = TaskStatus(state=TaskState.COMPLETED)
                return task

            state = self.workflow.handle(
                query=query,
                employee_id=employee_id,
                session_id=session_id,
                previous_state=ROUTER_SESSION_STATE.get(session_id, {}),
            )
            ROUTER_SESSION_STATE[session_id] = {
                "last_issue": state.get("last_issue"),
                "last_ticket": state.get("ticket"),
            }
            text = state.get("final_answer", "暂时无法处理该 IT 请求。")
            task.artifacts = [{"parts": [{"type": "text", "text": text}]}]
            task.status = TaskStatus(state=TaskState.COMPLETED)
            return task
        except Exception:
            logger.exception("Route agent failed")
            text = "IT 服务台 Agent 暂时不可用，请稍后再试或联系人工服务台。"
            task.artifacts = [{"parts": [{"type": "text", "text": text}]}]
            task.status = TaskStatus(state=TaskState.COMPLETED)
            return task


def main():
    conf = Config()
    server = CompanyITRouteAgent()
    logger.info("=== Company IT Route Agent ===")
    logger.info("URL: http://localhost:%s", conf.router_port)
    run_server(server, host=conf.router_host, port=conf.router_port)


if __name__ == "__main__":
    main()
