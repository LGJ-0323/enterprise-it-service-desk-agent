from __future__ import annotations

import json
import logging

from python_a2a import A2AServer, AgentCard, AgentSkill, TaskState, TaskStatus, run_server

from config import Config
from llm_router import LLMRouter
from mcp_client_tools import MCPServiceDeskTools
from workflow import ITServiceDeskWorkflow


# 配置基础日志，便于在控制台或日志系统查看运行信息
# level=INFO 可改为 DEBUG 以获取更多调试信息
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


# 全局会话状态缓存：按 session_id 存储简要路由器上下文
# 结构大致为 { session_id: {"last_issue": ..., "last_ticket": ...}, ... }
# 注意：这是内存缓存，长期运行会增长，应考虑引入过期或 LRU 策略
ROUTER_SESSION_STATE: dict[str, dict] = {}


# 简单闲聊/问候映射表，用于本地快速响应，避免每次都进入复杂工作流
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
    """
    从 A2A 平台传入的 task 对象中提取用户输入文本。

    task.message 预期为一个 dict，包含 "content" 字段；content 可能为 dict（含 "text"）或其它类型。
    返回：若能找到文本则返回字符串，否则返回空字符串。
    该函数将 A2A 平台的消息格式抽象为简单文本，便于上层处理。
    """
    message_data = task.message or {}
    content = message_data.get("content", {})
    if isinstance(content, dict):
        # 当 content 是 dict 时，优先返回其 "text" 字段
        return content.get("text", "")
    # 若 content 不是 dict（例如已是字符串或其它格式），当前实现返回空字符串
    return ""


def parse_payload(text: str) -> tuple[str, str, str]:
    """
    尝试将传入文本解析为 JSON，并从中提取 (query, employee_id, session_id)。

    支持前端以 JSON 形式传入结构化信息，例如:
      {"query":"...","employee_id":"u1","session_id":"s1"}

    行为：
      - 若 text 是合法 JSON，则返回对应字段（均转为字符串）
      - 若 text 不是 JSON（即普通自然语言），返回 (text, "", "")

    该函数不会抛出异常，上层可以根据返回的 employee_id/session_id 是否为空决定策略。
    """
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        # 解析失败：把整段文本当作 query 返回，其它字段为空
        return text, "", ""
    return (
        str(payload.get("query", "")),
        str(payload.get("employee_id", "")),
        str(payload.get("session_id", "")),
    )


def small_talk_reply(query: str) -> str:
    """
    对简单的问候/闲聊做本地快速响应，避免调用后端工作流或 LLM。

    实现要点：
      - 规范化输入（去首尾空格、转小写、移除空格）
      - 支持部分英文别名映射（如 hi -> 你好）
      - 在 SMALL_TALK_RESPONSES 中查找对应回复

    返回：匹配到的回复字符串；未匹配时返回空字符串。
    """
    normalized = query.strip().lower().replace(" ", "")
    aliases = {
        "hi": "你好",
        "hello": "你好",
        "hey": "你好",
        "thanks": "谢谢",
        "thankyou": "谢谢",
        "bye": "再见",
    }
    # 若 normalized 在 aliases 中，则映射为中文键；否则使用原始去空白字符串作为查找键
    normalized = aliases.get(normalized, query.strip())
    return SMALL_TALK_RESPONSES.get(normalized, "")


class CompanyITRouteAgent(A2AServer):
    """
    企业 IT 路由 Agent，继承自 A2AServer（python_a2a 框架）。

    职责：
      - 接收来自 A2A 平台的 task
      - 对简单闲聊直接回复
      - 将真实的 IT 请求交由 ITServiceDeskWorkflow 处理（包含 LLM 路由与后端 MCP 工单系统）
      - 管理简要的会话状态缓存（ROUTER_SESSION_STATE）以便在会话间传递少量上下文

    说明：该 Agent 主要作为协调/路由层，不直接实现复杂业务逻辑（由注入的 workflow 完成）。
    """

    def __init__(self):
        # 读取配置（例如 router_host/router_port、默认员工 id 等）
        self.conf = Config()

        # 初始化后端工具（访问 MCP 工单系统、用户信息等）
        tools = MCPServiceDeskTools.from_config(self.conf)

        # 初始化 LLM 路由器（用于意图识别、候选回答生成等）
        router = LLMRouter(self.conf)

        # 将工具与路由器注入工作流实现
        self.workflow = ITServiceDeskWorkflow(tools, router)

        # 定义 AgentCard：用于在 A2A 平台展示 Agent 元信息（名称/描述/技能等）
        agent_card = AgentCard(
            name="CompanyITRouteAgent",
            description="企业 IT 服务台 Router Agent，支持报障识别、知识库检索、工单创建和权限审批。",
            url=f"http://localhost:{self.conf.router_port}",
            version="1.0.0",
            # capabilities 表示 Agent 能力；streaming=False 表示不做流式输出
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
        # 调用父类构造器，完成 A2A 服务端初始化（把 agent_card 注册到框架中）
        super().__init__(agent_card=agent_card)

    def handle_task(self, task):
        """
        A2A 平台在收到 task 时会调用该方法。

        主要流程：
          1. 从 task 中提取文本并解析为 (query, employee_id, session_id)
          2. 若 employee_id/session_id 缺失，使用默认值
          3. 若 query 为闲聊/问候，直接返回预定义回复
          4. 否则调用 self.workflow.handle(...) 让工作流处理请求
          5. 将工作流返回的最终回答放入 task.artifacts 并将 task.status 标为 COMPLETED
          6. 捕获异常并返回通用错误信息（同时记录日志）

        返回：修改后的 task（包含 artifacts 和 status），由框架发送回调用方
        """
        # 提取并解析输入文本
        query, employee_id, session_id = parse_payload(extract_text_from_task(task))

        # 若未提供 employee_id，使用配置中的默认员工 ID（测试或匿名场景）
        employee_id = employee_id or self.conf.default_employee_id
        # 若未提供 session_id，归入 "default" 会话（注意可能导致不同用户共享同一上下文）
        session_id = session_id or "default"

        logger.info("IT request employee_id=%s session_id=%s query=%s", employee_id, session_id, query)

        try:
            # 优先尝试本地闲聊快速回复，避开后端工作流
            reply = small_talk_reply(query)
            if reply:
                # 构造 artifacts（A2A 平台的消息格式），把文本回复放入 parts
                task.artifacts = [{"parts": [{"type": "text", "text": reply}]}]
                task.status = TaskStatus(state=TaskState.COMPLETED)
                return task

            # 调用工作流处理真实请求。previous_state 从全局缓存中取，可能为空字典。
            state = self.workflow.handle(
                query=query,
                employee_id=employee_id,
                session_id=session_id,
                previous_state=ROUTER_SESSION_STATE.get(session_id, {}),
            )

            # 更新会话缓存中的简要信息，供后续请求使用（例如用户随后查询刚创建的工单）
            ROUTER_SESSION_STATE[session_id] = {
                "last_issue": state.get("last_issue"),
                "last_ticket": state.get("ticket"),
            }

            # 从工作流返回状态中取最终回答；若未提供则使用通用兜底文本
            text = state.get("final_answer", "暂时无法处理该 IT 请求。")

            # 填充 artifacts 并标注完成
            task.artifacts = [{"parts": [{"type": "text", "text": text}]}]
            task.status = TaskStatus(state=TaskState.COMPLETED)
            return task
        except Exception:
            # 捕获所有异常，记录完整堆栈以便排查，但对外返回通用提示，避免泄露内部实现细节
            logger.exception("Route agent failed")
            text = "IT 服务台 Agent 暂时不可用，请稍后再试或联系人工服务台。"
            task.artifacts = [{"parts": [{"type": "text", "text": text}]}]
            task.status = TaskStatus(state=TaskState.COMPLETED)
            return task


def main():
    """
    程序入口：初始化配置与 Agent 并启动 A2A 服务。

    run_server 由 python_a2a 提供，负责监听 HTTP/WS 请求并将 task 分发到 Agent。
    """
    conf = Config()
    server = CompanyITRouteAgent()
    logger.info("=== Company IT Route Agent ===")
    logger.info("URL: http://localhost:%s", conf.router_port)
    run_server(server, host=conf.router_host, port=conf.router_port)


if __name__ == "__main__":
    main()
