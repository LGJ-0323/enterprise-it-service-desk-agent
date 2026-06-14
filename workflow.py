from __future__ import annotations

from typing import Any, TypedDict

from llm_router import LLMRouter
from tools import ServiceDeskTools


# 尝试导入 langgraph（如果可用则使用图式工作流，否则回退为顺序状态机）
try:
    from langgraph.graph import END, START, StateGraph  # type: ignore

    LANGGRAPH_AVAILABLE = True
    LANGGRAPH_IMPORT_ERROR = ""
except Exception as exc:  # pragma: no cover - depends on local env versions
    # 若导入失败，则保留占位符并记录错误信息，用于后续在状态中提示
    END = START = StateGraph = None
    LANGGRAPH_AVAILABLE = False
    LANGGRAPH_IMPORT_ERROR = str(exc)


class ITServiceState(TypedDict, total=False):
    """
    Workflow 中使用的状态结构（TypedDict）。

    这是一个宽松的字典结构，包含了会话标识、用户查询、意图、请求分类、员工上下文、知识库检索结果、
    工单信息、审批信息、最终回答等字段。total=False 表示所有字段都是可选的。
    """
    session_id: str
    employee_id: str
    user_query: str
    intent: str
    request_type: str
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
    change_scope: str
    catalog_item: dict[str, Any]
    sla: dict[str, Any]
    escalation: dict[str, Any]
    problem_record: dict[str, Any]


class ITServiceDeskWorkflow:
    """
    IT 服务台工作流的核心实现。

    设计要点：
      - 支持两种执行后端：如果安装了 langgraph，则编译为图式执行；否则使用内置的顺序状态机（_run_fallback）。
      - 将职责拆分为多个步骤节点（route_request、load_employee_context、retrieve_context、decide_action、
        execute_action、generate_final_answer），每个节点接收并返回 ITServiceState。
      - 依赖注入两个外部组件：tools（访问工单/用户/知识库等后端）与 router（意图与路由决策，通常由 LLM 实现）。
    """

    def __init__(self, tools: ServiceDeskTools, router: LLMRouter):
        # 外部依赖：后端工具与 LLM 路由器
        self.tools = tools
        self.router = router
        # 若 langgraph 可用，则构建图式应用（编译后可调用 invoke），否则 _graph_app 为 None
        self._graph_app = self._build_graph() if LANGGRAPH_AVAILABLE else None

    def handle(
        self,
        query: str,
        employee_id: str,
        session_id: str = "",
        previous_state: dict[str, Any] | None = None,
    ) -> ITServiceState:
        """
        工作流入口：构造初始状态并执行图或回退的顺序状态机。

        参数：
          - query: 用户输入的自然语言文本
          - employee_id: 员工标识（用于加载上下文）
          - session_id: 会话 ID（可选）
          - previous_state: 若有上次会话状态（例如 last_issue），可传入以保留上下文

        返回：完整的 ITServiceState，包含最终回答（final_answer）和 trace（处理步骤序列）等。
        """
        state: ITServiceState = {
            "session_id": session_id,
            "employee_id": employee_id,
            "user_query": query.strip(),
            # 初始化一些字段：缺失槽、跟踪路径和图后端信息
            "missing_slots": [],
            "trace": [],
            "graph_backend": "langgraph" if LANGGRAPH_AVAILABLE else "fallback_state_machine",
            "graph_warning": "" if LANGGRAPH_AVAILABLE else LANGGRAPH_IMPORT_ERROR,
        }
        # 如果之前的状态中有 last_issue（未解决的工单），将其带入当前状态
        if previous_state and previous_state.get("last_issue"):
            state["last_issue"] = previous_state["last_issue"]

        # 若编译后的图应用存在，则使用图的 invoke 调用（图式执行）
        if self._graph_app is not None:
            return self._graph_app.invoke(state)
        # 否则使用内置的顺序执行节点
        return self._run_fallback(state)

    def _run_fallback(self, state: ITServiceState) -> ITServiceState:
        """
        回退实现：按顺序调用各个节点函数，逐步填充并修改状态。
        该方法保持实现简单且易于调试。
        """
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
        """
        使用 langgraph 构建并编译工作流图（仅在 LANGGRAPH_AVAILABLE 为 True 时调用）。
        图的节点与 _run_fallback 中的执行顺序一致。
        返回已编译的图应用对象。
        """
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
        """
        路由阶段：调用 router.route 做意图识别与路由决策，并把决策结果合并进状态。

        额外逻辑：
          - 若意图为 unresolved_followup（对未解决工单的后续），会从 last_issue 中继承部分字段
          - 对 access_request/service_request/change 等意图，会计算缺失的必需槽位（missing_slots）
        """
        state["trace"].append("route_request")
        decision = self.router.route(
            query=state["user_query"],
            employee_id=state["employee_id"],
            session_id=state.get("session_id", ""),
            previous_state={"last_issue": state.get("last_issue")},
        )
        # 把 router 返回的决策补丁合并到状态中（Decision 对象应提供 to_state_patch 方法）
        state.update(decision.to_state_patch())

        # 对未解决的后续请求，尝试从历史工单继承类别/优先级等信息
        if state.get("intent") == "unresolved_followup" and state.get("last_issue"):
            last_issue = state["last_issue"]
            state["request_type"] = last_issue.get("request_type", "incident")
            if state.get("category") == "general_it":
                state["category"] = last_issue.get("category", "general_it")
            if state.get("urgency") == "P2":
                state["urgency"] = last_issue.get("urgency", "P2")

        # 对于需额外信息的意图，记录哪些槽位仍然缺失，以便后续补问
        if state.get("intent") in {"access_request", "service_request", "change"}:
            required = {
                "access_request": ("resource_name", "request_reason"),
                "service_request": ("resource_name",),
                "change": ("resource_name", "request_reason", "change_scope"),
            }[state["intent"]]
            missing = list(state.get("missing_slots") or [])
            for field in required:
                if not state.get(field) and field not in missing:
                    missing.append(field)
            state["missing_slots"] = missing
        return state

    def load_employee_context(self, state: ITServiceState) -> ITServiceState:
        """
        加载员工上下文（例如员工信息、直属主管和资产清单）。

        若无法加载到员工上下文，则把 missing_slots 标记为需要 employee_id（上层会提示用户）。
        """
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
        """
        从后端检索相关上下文信息：
          - 若查询工单状态（intent == 'ticket_status'），则调用 get_ticket_status
          - 若存在 missing_slots 则跳过后续检索
          - 根据请求类型检索知识库、目录项、以及匹配 SLA 策略
        """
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

        # 若有缺失槽位，则不继续检索，等待上层补全
        if state.get("missing_slots"):
            return state

        request_type = state.get("request_type") or state.get("intent", "general_it_help")
        # 对常见请求类型，优先检索知识库以实现先自助排查
        if request_type in {"incident", "service_request", "access_request", "problem", "change", "general_it_help"}:
            result = self.tools.retrieve_it_knowledge(state["user_query"], state.get("category", ""))
            state["knowledge_result"] = result
            state["knowledge_hits"] = result.get("hits") or []

        # 对需目录项的请求类型，尝试匹配服务目录项（用于后续创建工单时填充模板）
        if request_type in {"service_request", "access_request", "change"}:
            state["catalog_item"] = self.tools.get_service_catalog_item(
                query=state["user_query"],
                request_type=request_type,
                category=state.get("category", ""),
                resource_name=state.get("resource_name", ""),
            ) or {}

        # 匹配并附加 SLA 策略（用于决定优先级/升级策略）
        state["sla"] = self.tools.get_sla_policy(
            request_type=request_type,
            priority=state.get("urgency", "P2"),
            category=state.get("category", ""),
        ) or {}
        return state

    def decide_action(self, state: ITServiceState) -> ITServiceState:
        """
        决策阶段：根据当前状态判断是否需要创建工单或审批，或直接返回知识库方案。

        逻辑要点：
          - 若缺失槽位则不创建工单
          - 不同请求类型（access_request、service_request、change、problem、incident）有不同的决策规则
        """
        state["trace"].append("decide_action")
        request_type = state.get("request_type") or state.get("intent")

        if state.get("missing_slots"):
            state["need_ticket"] = False
            state["need_approval"] = False
            return state

        if state.get("intent") == "unresolved_followup":
            state["need_ticket"] = True
            state["need_approval"] = False
            return state

        if request_type == "access_request":
            state["need_ticket"] = True
            state["need_approval"] = True
            return state

        if request_type == "service_request":
            catalog_item = state.get("catalog_item") or {}
            state["need_ticket"] = True
            # 如果目录项有审批规则且不为 none/空，视为需要审批
            state["need_approval"] = catalog_item.get("approval_rule") not in {"", "none"}
            return state

        if request_type == "change":
            state["need_ticket"] = True
            state["need_approval"] = True
            return state

        if request_type == "problem":
            state["need_ticket"] = True
            state["need_approval"] = False
            return state

        if request_type == "incident":
            # 若有知识库命中，则优先给出自助排查步骤，否则创建工单
            state["need_ticket"] = not bool(state.get("knowledge_hits"))
            state["need_approval"] = False
            state["last_issue"] = {
                "request_type": "incident",
                "category": state.get("category"),
                "urgency": state.get("urgency"),
                "query": state.get("user_query"),
            }
            return state

        state["need_ticket"] = False
        state["need_approval"] = False
        return state

    def execute_action(self, state: ITServiceState) -> ITServiceState:
        """
        执行阶段：如果需要创建工单（need_ticket），则调用后端工具创建服务请求并把结果写回状态。

        该方法将根据目录项或默认分配处理组，并把后端返回的 ticket/approval/notification 等字段合并回 state。
        """
        state["trace"].append("execute_action")
        if not state.get("need_ticket"):
            return state

        request_type = state.get("request_type") or state.get("intent", "incident")
        category = state.get("category", "general_it")
        # 对 unresolved_followup，优先使用 last_issue 中的上下文
        if state.get("intent") == "unresolved_followup" and state.get("last_issue"):
            category = state["last_issue"].get("category", category)
            request_type = state["last_issue"].get("request_type", request_type)
            state["category"] = category
            state["request_type"] = request_type
            state["urgency"] = state.get("last_issue", {}).get("urgency", state.get("urgency", "P2"))

        catalog_item = state.get("catalog_item") or {}
        group = catalog_item.get("fulfillment_group") or self._assignee_group(category, request_type)
        request = self.tools.create_service_request(
            employee_id=state["employee_id"],
            request_type=request_type,
            category=category,
            title=self._build_ticket_title(state),
            description=state["user_query"],
            priority=state.get("urgency", "P2"),
            assignee_group=group,
            need_approval=bool(state.get("need_approval")),
            resource_name=state.get("resource_name", ""),
            request_reason=state.get("request_reason", ""),
            change_scope=state.get("change_scope", ""),
        )
        # 把后端返回的相关字段合并回 state
        for key in ("ticket", "approval", "notification", "catalog_item", "sla", "escalation", "problem_record"):
            if request.get(key):
                state[key] = request[key]
        return state

    def generate_final_answer(self, state: ITServiceState) -> ITServiceState:
        """
        生成对用户的最终回复：
          - 若缺少槽位，提示需要补充的字段
          - 若查询工单状态，渲染工单状态信息
          - 若创建了工单，渲染已创建工单的信息
          - 若有知识库命中，返回知识库条目并提示如何继续创建工单
          - 否则返回一个通用的询问提示
        """
        state["trace"].append("generate_final_answer")

        if state.get("missing_slots"):
            state["final_answer"] = "还需要补充：" + "、".join(self._slot_label(item) for item in state["missing_slots"]) + "。"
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
            "我可以处理故障报修、标准服务请求、权限申请、问题升级、变更申请和工单进度查询。"
            "请补充具体系统、影响范围和紧急程度。"
        )
        return state

    def _assignee_group(self, category: str, request_type: str) -> str:
        """
        根据分类与请求类型返回默认的处理组名称（用于工单分配）。
        """
        if request_type == "change":
            return "Change Advisory"
        if request_type == "problem":
            return "Problem Management"
        return {
            "network_vpn": "Network Support",
            "access_request": "IAM Support",
            "software_install": "Endpoint Support",
            "device_issue": "Device Support",
        }.get(category, "IT Service Desk")

    def _build_ticket_title(self, state: ITServiceState) -> str:
        """
        构造工单标题，基于请求类型与部分字段生成便于阅读的标题。
        """
        request_type = state.get("request_type") or state.get("intent")
        if request_type == "access_request":
            return f"权限申请：{state.get('resource_name', '未指定资源')}"
        if request_type == "service_request":
            return f"服务请求：{state.get('resource_name', state.get('category', '标准请求'))}"
        if request_type == "problem":
            return f"问题管理：{state.get('category', '重复问题')}"
        if request_type == "change":
            return f"变更申请：{state.get('resource_name', '未指定变更对象')}"
        title_map = {
            "network_vpn": "VPN/网络连接故障",
            "software_install": "软件安装支持",
            "device_issue": "终端设备故障",
        }
        return title_map.get(state.get("category", ""), "IT 服务请求")

    def _render_ticket_created(self, state: ITServiceState) -> str:
        """
        渲染工单创建成功后的自然语言通知，包括工单号、优先级、处理组、审批信息与 SLA 描述等。
        """
        ticket = state["ticket"]
        base = (
            f"已创建 {self._request_type_label(ticket.get('request_type', 'incident'))} {ticket['ticket_id']}，"
            f"优先级为 {ticket['priority']}，当前状态：{self._status_label(ticket['ticket_status'])}；"
            f"处理组：{ticket['assignee_group']}。"
        )
        if state.get("approval"):
            approval = state["approval"]
            base += f" 同时已创建审批单 {approval['approval_id']}，审批人为 {approval.get('approver_id') or '直属主管'}。"
        if state.get("sla"):
            sla = state["sla"]
            base += f" 已匹配 SLA {sla.get('policy_name', sla.get('sla_policy_id', ''))}。"
        if state.get("escalation"):
            escalation = state["escalation"]
            base += f" 若超时将升级到 {escalation.get('escalation_group', '上级支持组')}。"
        if state.get("problem_record"):
            base += f" 已同步创建问题记录 {state['problem_record']['problem_id']}。"
        return base + " 后续你可以直接查询这个工单的处理进度。"

    def _render_ticket_status(self, state: ITServiceState) -> str:
        """
        渲染工单状态查询结果：
          - 若指定 ticket，则渲染该工单的状态信息
          - 否则渲染最近的工单列表或提示未查询到记录
        """
        ticket = state.get("ticket") or {}
        if ticket:
            return (
                f"工单 {ticket['ticket_id']} 当前状态为 {self._status_label(ticket['ticket_status'])}；"
                f"类型 {self._request_type_label(ticket.get('request_type', 'incident'))}；"
                f"优先级 {ticket['priority']}；处理组 {ticket['assignee_group']}。"
            )
        recent = state.get("recent_tickets") or []
        if recent:
            lines = [
                f"{item['ticket_id']}：{item['title']}；类型 {self._request_type_label(item.get('request_type', 'incident'))}；"
                f"状态 {self._status_label(item['ticket_status'])}；优先级 {item['priority']}"
                for item in recent
            ]
            return "你最近的 IT 工单如下：\n" + "\n".join(lines)
        return "未查询到该员工的 IT 工单。"

    def _slot_label(self, slot: str) -> str:
        """把内部槽位名映射为对用户友好的中文标签，用于补充提示。"""
        return {
            "resource_name": "申请资源名称",
            "request_reason": "申请原因",
            "employee_id": "员工 ID",
            "change_scope": "变更范围",
        }.get(slot, slot)

    def _status_label(self, status: str) -> str:
        """把工单状态码映射为中文可读标签。"""
        return {
            "open": "已受理",
            "in_progress": "处理中",
            "pending": "等待用户或审批",
            "resolved": "已解决",
            "closed": "已关闭",
        }.get(status, status)

    def _request_type_label(self, request_type: str) -> str:
        """把请求类型映射为中文标签。"""
        return {
            "incident": "故障工单",
            "service_request": "服务请求",
            "access_request": "权限申请",
            "problem": "问题记录",
            "change": "变更申请",
        }.get(request_type, request_type)
