from __future__ import annotations

from typing import Any, TypedDict

from llm_router import LLMRouter
from tools import ServiceDeskTools


try:
    from langgraph.graph import END, START, StateGraph  # type: ignore

    LANGGRAPH_AVAILABLE = True
    LANGGRAPH_IMPORT_ERROR = ""
except Exception as exc:  # pragma: no cover - depends on local env versions
    END = START = StateGraph = None
    LANGGRAPH_AVAILABLE = False
    LANGGRAPH_IMPORT_ERROR = str(exc)


class ITServiceState(TypedDict, total=False):
    session_id: str
    employee_id: str
    user_query: str
    intent: str
    category: str
    urgency: str
    missing_slots: list[str]
    employee: dict[str, Any]
    manager: dict[str, Any]
    assets: list[dict[str, Any]]
    employee_context: dict[str, Any]
    knowledge_result: dict[str, Any]
    knowledge_hits: list[dict[str, Any]]
    need_ticket: bool
    need_approval: bool
    ticket: dict[str, Any]
    recent_tickets: list[dict[str, Any]]
    approval: dict[str, Any]
    notification: dict[str, Any]
    final_answer: str
    trace: list[str]
    last_issue: dict[str, Any]
    graph_backend: str
    graph_warning: str
    resource_name: str
    request_reason: str
    ticket_id: str
    route_confidence: float
    route_reason: str


class ITServiceDeskWorkflow:
    def __init__(self, tools: ServiceDeskTools, router: LLMRouter):
        self.tools = tools
        self.router = router
        self._graph_app = self._build_graph() if LANGGRAPH_AVAILABLE else None

    def handle(
        self,
        query: str,
        employee_id: str,
        session_id: str = "",
        previous_state: dict[str, Any] | None = None,
    ) -> ITServiceState:
        state: ITServiceState = {
            "session_id": session_id,
            "employee_id": employee_id,
            "user_query": query.strip(),
            "missing_slots": [],
            "trace": [],
            "graph_backend": "langgraph" if LANGGRAPH_AVAILABLE else "fallback_state_machine",
            "graph_warning": "" if LANGGRAPH_AVAILABLE else LANGGRAPH_IMPORT_ERROR,
        }
        if previous_state and previous_state.get("last_issue"):
            state["last_issue"] = previous_state["last_issue"]

        if self._graph_app is not None:
            return self._graph_app.invoke(state)
        return self._run_fallback(state)

    def _run_fallback(self, state: ITServiceState) -> ITServiceState:
        for node in (
            self.route_request,
            self.load_employee_context,
            self.retrieve_context,
            self.decide_action,
            self.execute_action,
            self.generate_final_answer,
        ):
            state = node(state)
        return state

    def _build_graph(self):
        workflow = StateGraph(ITServiceState)
        workflow.add_node("route_request", self.route_request)
        workflow.add_node("load_employee_context", self.load_employee_context)
        workflow.add_node("retrieve_context", self.retrieve_context)
        workflow.add_node("decide_action", self.decide_action)
        workflow.add_node("execute_action", self.execute_action)
        workflow.add_node("generate_final_answer", self.generate_final_answer)

        workflow.add_edge(START, "route_request")
        workflow.add_edge("route_request", "load_employee_context")
        workflow.add_edge("load_employee_context", "retrieve_context")
        workflow.add_edge("retrieve_context", "decide_action")
        workflow.add_edge("decide_action", "execute_action")
        workflow.add_edge("execute_action", "generate_final_answer")
        workflow.add_edge("generate_final_answer", END)
        return workflow.compile()

    def route_request(self, state: ITServiceState) -> ITServiceState:
        state["trace"].append("route_request")
        decision = self.router.route(
            query=state["user_query"],
            employee_id=state["employee_id"],
            session_id=state.get("session_id", ""),
            previous_state={"last_issue": state.get("last_issue")},
        )
        state.update(decision.to_state_patch())

        if state.get("intent") == "unresolved_followup" and state.get("last_issue"):
            last_issue = state["last_issue"]
            if state.get("category") == "general_it":
                state["category"] = last_issue.get("category", "general_it")
            if state.get("urgency") == "P2":
                state["urgency"] = last_issue.get("urgency", "P2")

        if state.get("intent") == "access_request":
            missing = list(state.get("missing_slots") or [])
            if not state.get("resource_name") and "resource_name" not in missing:
                missing.append("resource_name")
            if not state.get("request_reason") and "request_reason" not in missing:
                missing.append("request_reason")
            state["missing_slots"] = missing
        return state

    def load_employee_context(self, state: ITServiceState) -> ITServiceState:
        state["trace"].append("load_employee_context")
        context = self.tools.get_employee_it_context(state["employee_id"])
        if not context:
            state["missing_slots"] = ["employee_id"]
            return state
        state["employee_context"] = context
        state["employee"] = context.get("employee") or {}
        state["manager"] = context.get("manager") or {}
        state["assets"] = context.get("assets") or []
        return state

    def retrieve_context(self, state: ITServiceState) -> ITServiceState:
        state["trace"].append("retrieve_context")
        if state.get("intent") == "ticket_status":
            result = self.tools.get_ticket_status(
                employee_id=state["employee_id"],
                ticket_id=state.get("ticket_id", ""),
                limit=3,
            )
            state["ticket"] = result.get("ticket") or {}
            state["recent_tickets"] = result.get("tickets") or []
            return state

        if state.get("missing_slots"):
            return state

        if state.get("intent") in ("incident", "access_request", "general_it_help"):
            result = self.tools.retrieve_it_knowledge(
                state["user_query"],
                state.get("category", ""),
            )
            state["knowledge_result"] = result
            state["knowledge_hits"] = result.get("hits") or []
        return state

    def decide_action(self, state: ITServiceState) -> ITServiceState:
        state["trace"].append("decide_action")
        intent = state.get("intent")

        if state.get("missing_slots"):
            state["need_ticket"] = False
            state["need_approval"] = False
            return state

        if intent == "unresolved_followup":
            state["need_ticket"] = True
            state["need_approval"] = False
            return state

        if intent == "access_request":
            state["need_ticket"] = True
            state["need_approval"] = True
            return state

        if intent == "incident":
            state["need_ticket"] = not bool(state.get("knowledge_hits"))
            state["need_approval"] = False
            state["last_issue"] = {
                "category": state.get("category"),
                "urgency": state.get("urgency"),
                "query": state.get("user_query"),
            }
            return state

        state["need_ticket"] = False
        state["need_approval"] = False
        return state

    def execute_action(self, state: ITServiceState) -> ITServiceState:
        state["trace"].append("execute_action")
        if not state.get("need_ticket"):
            return state

        category = state.get("category", "general_it")
        if state.get("intent") == "unresolved_followup" and state.get("last_issue"):
            category = state["last_issue"].get("category", category)
            state["category"] = category
            state["urgency"] = state.get("last_issue", {}).get("urgency", state.get("urgency", "P2"))

        title = self._build_ticket_title(state)
        group = self._assignee_group(category)
        request = self.tools.create_service_request(
            employee_id=state["employee_id"],
            category=category,
            title=title,
            description=state["user_query"],
            priority=state.get("urgency", "P2"),
            assignee_group=group,
            need_approval=bool(state.get("need_approval")),
            resource_name=state.get("resource_name", ""),
            request_reason=state.get("request_reason", ""),
        )
        state["ticket"] = request.get("ticket") or {}
        if request.get("approval"):
            state["approval"] = request["approval"]
        if request.get("notification"):
            state["notification"] = request["notification"]
        return state

    def generate_final_answer(self, state: ITServiceState) -> ITServiceState:
        state["trace"].append("generate_final_answer")

        if state.get("missing_slots"):
            state["final_answer"] = "还需要补充：" + "、".join(
                self._slot_label(item) for item in state["missing_slots"]
            ) + "。"
            return state

        if state.get("intent") == "ticket_status":
            state["final_answer"] = self._render_ticket_status(state)
            return state

        if state.get("ticket"):
            state["final_answer"] = self._render_ticket_created(state)
            return state

        if state.get("knowledge_hits"):
            top = state["knowledge_hits"][0]
            state["final_answer"] = (
                f"我找到一条可先自助排查的知识库方案：{top['title']}\n"
                f"{top['content']}\n\n"
                "如果按以上步骤仍未解决，请直接回复“未解决”，我会继续为你创建 IT 工单。"
            )
            return state

        state["final_answer"] = (
            "我可以处理 VPN/网络故障、权限申请、软件安装、设备故障和工单进度查询。"
            "请描述具体问题、影响范围和紧急程度。"
        )
        return state

    def _assignee_group(self, category: str) -> str:
        return {
            "network_vpn": "Network Support",
            "access_request": "IAM Support",
            "software_install": "Endpoint Support",
            "device_issue": "Device Support",
        }.get(category, "IT Service Desk")

    def _build_ticket_title(self, state: ITServiceState) -> str:
        if state.get("intent") == "access_request":
            return f"权限申请：{state.get('resource_name', '未指定资源')}"
        title_map = {
            "network_vpn": "VPN/网络连接故障",
            "software_install": "软件安装支持",
            "device_issue": "终端设备故障",
        }
        return title_map.get(state.get("category", ""), "IT 服务请求")

    def _render_ticket_created(self, state: ITServiceState) -> str:
        ticket = state["ticket"]
        base = (
            f"已创建 IT 工单 {ticket['ticket_id']}，优先级为 {ticket['priority']}。"
            f"当前状态：{self._status_label(ticket['ticket_status'])}；处理组：{ticket['assignee_group']}。"
        )
        if state.get("approval"):
            approval = state["approval"]
            base += (
                f"同时已创建审批单 {approval['approval_id']}；"
                f"审批人为 {approval.get('approver_id') or '直属主管'}。"
            )
        return base + " 后续你可以直接查询这个工单的处理进度。"

    def _render_ticket_status(self, state: ITServiceState) -> str:
        ticket = state.get("ticket") or {}
        if ticket:
            return (
                f"工单 {ticket['ticket_id']} 当前状态为 {self._status_label(ticket['ticket_status'])}；"
                f"优先级 {ticket['priority']}；处理组 {ticket['assignee_group']}。"
            )
        recent = state.get("recent_tickets") or []
        if recent:
            lines = [
                f"{item['ticket_id']}：{item['title']}；状态 {self._status_label(item['ticket_status'])}；优先级 {item['priority']}"
                for item in recent
            ]
            return "你最近的 IT 工单如下：\n" + "\n".join(lines)
        return "未查询到该员工的 IT 工单。"

    def _slot_label(self, slot: str) -> str:
        return {
            "resource_name": "申请资源名称",
            "request_reason": "申请原因",
            "employee_id": "员工 ID",
        }.get(slot, slot)

    def _status_label(self, status: str) -> str:
        return {
            "open": "已受理",
            "in_progress": "处理中",
            "pending": "等待用户或审批",
            "resolved": "已解决",
            "closed": "已关闭",
        }.get(status, status)
