from __future__ import annotations

"""
LLM 路由器模块

本模块负责将用户的自然语言请求交给轻量 LLM 路由器（或内置启发式 guardrails）来
识别意图、抽取槽位并输出标准化的 RouteDecision。该模块对上层（workflow）提供一个
稳定的 RouteDecision 接口，包含意图、分类、优先级、缺失槽位等信息。

实现要点：
  - 支持通过配置注入 OpenAI 兼容的客户端（OpenAICompatibleRouterClient）
  - 对模型返回的 JSON 进行容错解析（去除 ``` 包裹、正则抽取 JSON）
  - 对解析结果进行规范化与白名单校验（allowed sets）并提供多种启发式 guardrails
"""

import json
import re
from dataclasses import dataclass
from typing import Any, Protocol

from config import Config


ALLOWED_INTENTS = {
    "incident",
    "service_request",
    "access_request",
    "problem",
    "change",
    "ticket_status",
    "unresolved_followup",
    "general_it_help",
}
ALLOWED_CATEGORIES = {
    "network_vpn",
    "software_install",
    "device_issue",
    "access_request",
    "ticket",
    "general_it",
}
ALLOWED_URGENCY = {"P1", "P2", "P3"}
ALLOWED_MISSING_SLOTS = {"resource_name", "request_reason", "ticket_id", "employee_id", "change_scope"}


class RouterLLMClient(Protocol):
    """路由器 LLM 客户端协议（Protocol），仅定义所需的 minimal 接口。"""

    def complete(self, prompt: str) -> str:
        """发送 prompt 到 LLM 并同步返回字符串结果。"""
        ...


class OpenAICompatibleRouterClient:
    """
    OpenAI 兼容的路由器客户端封装（基于 langchain_openai.ChatOpenAI）。

    说明：该类将配置注入到 ChatOpenAI，并暴露统一的 complete(prompt) 接口。
    若配置中未提供 router_api_key 则抛出运行时错误以提示用户进行配置。
    """

    def __init__(self, config: Config):
        if not config.router_api_key:
            raise RuntimeError("LLM router is not configured. Set IT_AGENT_ROUTER_API_KEY or OPENAI_API_KEY.")

        # 延迟导入 langchain_openai，避免在未配置环境中导致导入错误
        from langchain_openai import ChatOpenAI

        kwargs: dict[str, Any] = {
            "model": config.router_model,
            "api_key": config.router_api_key,
            "temperature": config.router_temperature,
            "timeout": config.router_timeout,
        }
        if config.router_base_url:
            kwargs["base_url"] = config.router_base_url
        self.model = ChatOpenAI(**kwargs)

    def complete(self, prompt: str) -> str:
        """调用底层模型并返回文本响应（将 list content 拼接为换行字符串）。"""
        response = self.model.invoke(prompt)
        content = getattr(response, "content", response)
        if isinstance(content, list):
            return "\n".join(str(item) for item in content)
        return str(content)


@dataclass
class RouteDecision:
    intent: str
    category: str
    urgency: str
    resource_name: str = ""
    request_reason: str = ""
    ticket_id: str = ""
    missing_slots: list[str] | None = None
    confidence: float = 0.0
    reason: str = ""
    change_scope: str = ""

    def to_state_patch(self) -> dict[str, Any]:
        return {
            "intent": self.intent,
            "request_type": self.intent,
            "category": self.category,
            "urgency": self.urgency,
            "resource_name": self.resource_name,
            "request_reason": self.request_reason,
            "ticket_id": self.ticket_id,
            "missing_slots": self.missing_slots or [],
            "route_confidence": self.confidence,
            "route_reason": self.reason,
            "change_scope": self.change_scope,
        }


class LLMRouter:
    """对外暴露的路由器类。负责构建 prompt、调用 LLM、解析响应并应用启发式 guardrails。"""

    def __init__(self, config: Config, llm_client: RouterLLMClient | None = None):
        # 支持注入自定义 llm_client 以便测试或替换实现
        self.config = config
        self.llm_client = llm_client or OpenAICompatibleRouterClient(config)

    def route(
        self,
        query: str,
        employee_id: str,
        session_id: str = "",
        previous_state: dict[str, Any] | None = None,
    ) -> RouteDecision:
        """
        主入口：对外提供 route 接口。

        步骤：
          1. 构建 prompt（包含上次未解决工单的上下文）
          2. 调用 llm_client.complete 获取原始响应
          3. 解析响应为 JSON（容错处理）并规范化为 RouteDecision
          4. 应用本地 guardrails 覆盖或增强决策，最终返回 RouteDecision
        """
        prompt = self._build_prompt(query, employee_id, session_id, previous_state or {})
        raw = self.llm_client.complete(prompt)
        payload = self._parse_json(raw)
        return self._apply_guardrails(query, self._normalize(payload), previous_state or {})

    def _build_prompt(self, query: str, employee_id: str, session_id: str, previous_state: dict[str, Any]) -> str:
        last_issue = previous_state.get("last_issue") or {}
        return f"""
You are the router for an enterprise IT service desk agent.

Classify the user request and extract slots. Return JSON only.

Allowed intent values:
- incident: IT fault, outage, degradation, support issue.
- service_request: standard IT service request such as software install, shared mailbox, printer enablement.
- access_request: permission, entitlement, system access request.
- problem: repeated incident, recurring issue, multi-user underlying problem, root cause investigation.
- change: planned change, release, configuration change, production-impacting change.
- ticket_status: user asks status/progress of a ticket.
- unresolved_followup: user says a previous issue is not resolved.
- general_it_help: IT question that does not need ticket routing yet.

Allowed category values:
- network_vpn
- software_install
- device_issue
- access_request
- ticket
- general_it

Urgency values:
- P1: business-blocking, travel/meeting/production/customer impact, cannot work, or major incident/change.
- P2: normal work impact.
- P3: consultation or low urgency.

Rules:
- For access_request, extract resource_name and request_reason.
- For service_request, extract resource_name when possible.
- For change, extract resource_name and change_scope when possible.
- For ticket_status, extract ticket_id when present.
- For unresolved_followup, reuse previous issue category and urgency when available.
- For missing required slots, include missing_slots.

Previous issue context:
{json.dumps(last_issue, ensure_ascii=False)}

Employee ID: {employee_id}
Session ID: {session_id}
User query: {query}

Return exactly this JSON shape:
{{
  "intent": "incident",
  "category": "network_vpn",
  "urgency": "P2",
  "resource_name": "",
  "request_reason": "",
  "ticket_id": "",
  "missing_slots": [],
  "confidence": 0.0,
  "reason": "short routing reason",
  "change_scope": ""
}}
""".strip()

    def _parse_json(self, raw: str) -> dict[str, Any]:
        """容错解析 LLM 返回的文本为 JSON 对象。

        处理逻辑：
          - 去除被 ``` 或 ```json 包裹的情况
          - 直接尝试解析全文为 JSON
          - 若解析失败，尝试找到文本中第一个以 '{' 开始并以 '}' 结束的子串并解析
          - 若仍失败则抛出 ValueError
        """
        text = raw.strip()
        if text.startswith("```"):
            # 移除 Markdown 风格的 ``` 或 ```json 包裹
            text = re.sub(r"^```(?:json)?", "", text, flags=re.IGNORECASE).strip()
            text = re.sub(r"```$", "", text).strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # 尝试通过查找第一个花括号对来抽取 JSON 子串（比复杂正则更稳健且不触发转义警告）
            start = text.find("{")
            end = text.rfind("}")
            if start == -1 or end == -1 or end <= start:
                raise ValueError(f"LLM router returned non-JSON content: {raw[:200]}")
            return json.loads(text[start : end + 1])

    def _normalize(self, payload: dict[str, Any]) -> RouteDecision:
        intent = str(payload.get("intent", "")).strip()
        category = str(payload.get("category", "")).strip()
        urgency = str(payload.get("urgency", "P2")).strip().upper()

        if intent not in ALLOWED_INTENTS:
            intent = "general_it_help"
        if category not in ALLOWED_CATEGORIES:
            category = "general_it"
        if urgency not in ALLOWED_URGENCY:
            urgency = "P2"

        missing_slots = payload.get("missing_slots") or []
        if not isinstance(missing_slots, list):
            missing_slots = [str(missing_slots)]
        missing_slots = [str(item) for item in missing_slots if str(item).strip() in ALLOWED_MISSING_SLOTS]

        confidence = payload.get("confidence", 0.0)
        try:
            confidence_value = float(confidence)
        except (TypeError, ValueError):
            confidence_value = 0.0

        return RouteDecision(
            intent=intent,
            category=category,
            urgency=urgency,
            resource_name=str(payload.get("resource_name") or ""),
            request_reason=str(payload.get("request_reason") or ""),
            ticket_id=str(payload.get("ticket_id") or "").upper(),
            missing_slots=[str(item) for item in missing_slots if str(item).strip()],
            confidence=max(0.0, min(1.0, confidence_value)),
            reason=str(payload.get("reason") or ""),
            change_scope=str(payload.get("change_scope") or ""),
        )

    def _apply_guardrails(
        self,
        query: str,
        decision: RouteDecision,
        previous_state: dict[str, Any],
    ) -> RouteDecision:
        lowered = query.lower()
        text = query.strip()

        if any(token in lowered for token in ("not resolved", "未解决", "还是没解决", "问题还在", "继续帮我处理")):
            last_issue = (previous_state or {}).get("last_issue") or {}
            return RouteDecision(
                intent="unresolved_followup",
                category=last_issue.get("category", decision.category or "general_it"),
                urgency=last_issue.get("urgency", decision.urgency or "P2"),
                confidence=max(decision.confidence, 0.95),
                reason="Guardrail matched unresolved follow-up phrasing.",
            )

        if self._looks_like_ticket_status(lowered):
            return RouteDecision(
                intent="ticket_status",
                category="ticket",
                urgency="P3",
                ticket_id=self._extract_ticket_id(text),
                confidence=max(decision.confidence, 0.95),
                reason="Guardrail matched ticket status query.",
            )

        if self._looks_like_general_help(lowered):
            return RouteDecision(
                intent="general_it_help",
                category="ticket" if self._looks_like_ticket_explanation(lowered) else "general_it",
                urgency=self._heuristic_urgency(lowered, default="P3"),
                confidence=max(decision.confidence, 0.92),
                reason="Guardrail matched self-service / consultation phrasing.",
            )

        if self._looks_like_access_request(lowered):
            resource_name = decision.resource_name or self._extract_resource_name(text)
            missing = []
            if not resource_name:
                missing.append("resource_name")
            if not decision.request_reason:
                missing.append("request_reason")
            return RouteDecision(
                intent="access_request",
                category="access_request",
                urgency=self._heuristic_urgency(lowered, default="P2"),
                resource_name=resource_name,
                request_reason=decision.request_reason or text,
                missing_slots=missing,
                confidence=max(decision.confidence, 0.94),
                reason="Guardrail matched access-request phrasing.",
            )

        if self._looks_like_change(lowered):
            resource_name = decision.resource_name or self._extract_resource_name(text)
            missing = [] if resource_name else ["resource_name"]
            return RouteDecision(
                intent="change",
                category="general_it",
                urgency=self._heuristic_urgency(lowered, default="P1"),
                resource_name=resource_name,
                request_reason=decision.request_reason or text,
                missing_slots=missing,
                confidence=max(decision.confidence, 0.93),
                reason="Guardrail matched change-management phrasing.",
                change_scope=decision.change_scope or self._extract_change_scope(lowered),
            )

        if self._looks_like_software_incident(lowered):
            return RouteDecision(
                intent="incident",
                category="software_install",
                urgency=self._heuristic_urgency(lowered, default="P2"),
                resource_name=decision.resource_name or self._extract_resource_name(text),
                request_reason=decision.request_reason or text,
                confidence=max(decision.confidence, 0.91),
                reason="Guardrail matched software support / activation issue phrasing.",
            )

        if self._looks_like_service_request(lowered):
            resource_name = decision.resource_name or self._extract_resource_name(text)
            return RouteDecision(
                intent="service_request",
                category=self._service_request_category(lowered),
                urgency=self._heuristic_urgency(lowered, default="P2"),
                resource_name=resource_name,
                request_reason=decision.request_reason or text,
                missing_slots=[] if resource_name else ["resource_name"],
                confidence=max(decision.confidence, 0.9),
                reason="Guardrail matched service-request phrasing.",
            )

        if self._looks_like_problem(lowered):
            return RouteDecision(
                intent="problem",
                category=self._infer_issue_category(lowered, fallback=decision.category),
                urgency=self._heuristic_urgency(lowered, default="P2"),
                confidence=max(decision.confidence, 0.88),
                reason="Guardrail matched recurring/multi-user problem phrasing.",
            )

        if self._looks_like_incident(lowered):
            return RouteDecision(
                intent="incident",
                category=self._infer_issue_category(lowered, fallback=decision.category),
                urgency=self._heuristic_urgency(lowered, default=decision.urgency),
                confidence=max(decision.confidence, 0.88),
                reason="Guardrail matched incident/support phrasing.",
            )

        return decision

    def _looks_like_ticket_status(self, lowered: str) -> bool:
        return "工单" in lowered or "ticket status" in lowered or bool(re.search(r"\bit\d{8,}\b", lowered))

    def _looks_like_change(self, lowered: str) -> bool:
        keywords = ("变更", "change", "上线", "割接", "切流", "回滚", "生产环境", "发布窗口")
        return any(token in lowered for token in keywords)

    def _looks_like_access_request(self, lowered: str) -> bool:
        systems = ("gitlab", "jira", "堡垒机", "数据库", "共享邮箱", "mailbox")
        permission_terms = ("权限", "角色", "maintainer", "developer", "owner", "只读", "访问权限")
        request_terms = ("申请", "开通", "给我开", "帮我申请", "请给我开")
        if not any(token in lowered for token in systems + permission_terms):
            return False
        if any(token in lowered for token in ("登录不上", "打不开", "无法访问", "认证失败", "过期", "mfa", "密码忘了", "账号被锁")):
            return False
        return any(token in lowered for token in permission_terms) and (
            any(token in lowered for token in request_terms) or any(token in lowered for token in ("maintainer", "developer", "owner", "只读", "访问权限", "角色"))
        )

    def _looks_like_service_request(self, lowered: str) -> bool:
        if any(token in lowered for token in ("报错", "失败", "过期", "无法激活", "启动", "打不开", "怎么", "流程", "软件中心")):
            return False
        explicit_request_terms = ("申请", "开通", "给我开", "帮我申请", "请给我开")
        resource_terms = ("许可证", "license", "licence", "共享邮箱", "通讯组", "打印机", "visio", "project")
        return any(token in lowered for token in explicit_request_terms) and any(token in lowered for token in resource_terms)

    def _looks_like_problem(self, lowered: str) -> bool:
        keywords = ("多人", "重复出现", "根因", "长期", "持续多天", "频繁发生", "反复出现")
        return any(token in lowered for token in keywords)

    def _looks_like_incident(self, lowered: str) -> bool:
        keywords = (
            "vpn", "连不上", "登录失败", "报错", "故障", "蓝屏", "打不开", "中断",
            "无法访问", "超时", "camera", "microphone", "teams", "outlook",
        )
        return any(token in lowered for token in keywords)

    def _infer_issue_category(self, lowered: str, fallback: str = "general_it") -> str:
        if any(token in lowered for token in ("vpn", "网络", "wifi", "远程桌面", "rdp")):
            return "network_vpn"
        if any(token in lowered for token in ("安装", "license", "licence", "许可证", "visio", "docker", "pycharm")):
            return "software_install"
        if any(token in lowered for token in ("蓝屏", "摄像头", "键盘", "显示器", "扩展坞", "设备")):
            return "device_issue"
        if any(token in lowered for token in ("权限", "access", "gitlab", "jira", "数据库")):
            return "access_request"
        if fallback in ALLOWED_CATEGORIES:
            return fallback
        return "general_it"

    def _service_request_category(self, lowered: str) -> str:
        if any(token in lowered for token in ("visio", "license", "licence", "许可证", "安装", "软件")):
            return "software_install"
        return "general_it"

    def _looks_like_general_help(self, lowered: str) -> bool:
        topics = (
            "邮箱", "outlook", "teams", "日历", "calendar", "密码", "mfa", "authenticator",
            "共享盘", "共享文件夹", "共享邮箱", "通讯组", "pin", "onedrive", "sso",
            "门户", "oa", "打印机", "会议室", "投屏", "远程桌面", "跳板机", "无线网", "wifi",
            "工单状态", "ticket status",
        )
        if not any(token in lowered for token in topics):
            return False
        if any(token in lowered for token in ("申请权限", "权限申请", "访问申请", "变更", "change", "上线")):
            return False
        if any(token in lowered for token in ("蓝屏", "坏了", "失灵", "丢了", "没信号", "vpn")):
            return False
        if "wifi" in lowered or "无线网" in lowered:
            return any(token in lowered for token in ("认证失败", "不能上网", "自己断开", "切网络后"))
        return True

    def _looks_like_ticket_explanation(self, lowered: str) -> bool:
        return "工单状态" in lowered or "ticket status" in lowered or ("open" in lowered and "in_progress" in lowered)

    def _looks_like_software_incident(self, lowered: str) -> bool:
        software_terms = (
            "安装", "软件中心", "激活", "许可证", "license", "licence", "visio",
            "docker", "pycharm", "vscode", "anaconda", "postman", "python", "插件",
        )
        support_terms = ("报错", "失败", "启动", "打不开", "怎么", "流程", "过期", "无法激活", "错误")
        return any(token in lowered for token in software_terms) and any(token in lowered for token in support_terms)

    def _heuristic_urgency(self, lowered: str, default: str = "P2") -> str:
        if any(token in lowered for token in ("生产", "上线", "客户", "出差", "会议", "无法工作", "block", "blocked")):
            return "P1"
        if any(token in lowered for token in ("咨询", "说明", "怎么", "区别", "帮助")):
            return "P3"
        return default if default in ALLOWED_URGENCY else "P2"

    def _extract_ticket_id(self, text: str) -> str:
        match = re.search(r"\bIT\d{8,}\b", text, flags=re.IGNORECASE)
        return match.group(0).upper() if match else ""

    def _extract_resource_name(self, text: str) -> str:
        known_resources = (
            "GitLab",
            "Jira",
            "Visio",
            "Project",
            "Docker Desktop",
            "PyCharm",
            "VS Code",
            "OneDrive",
            "Outlook",
            "Teams",
            "OA",
        )
        lowered = text.lower()
        for resource in known_resources:
            if resource.lower() in lowered:
                return resource
        shared_mailbox = re.search(r"共享邮箱[：: ]?([A-Za-z0-9._-]+)?", text)
        if shared_mailbox and shared_mailbox.group(1):
            return shared_mailbox.group(1)
        return ""

    def _extract_change_scope(self, lowered: str) -> str:
        if "生产" in lowered:
            return "production"
        if "测试" in lowered or "uat" in lowered:
            return "test"
        return ""
