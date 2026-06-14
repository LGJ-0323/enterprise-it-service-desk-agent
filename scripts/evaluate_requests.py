from __future__ import annotations

import csv
import json
import time
from pathlib import Path
from typing import Any

from config import Config
from data.eval_requests_100 import EVAL_REQUESTS
from llm_router import LLMRouter
from route_agent import small_talk_reply
from tools import ServiceDeskTools
from workflow import ITServiceDeskWorkflow


ROOT = Path(__file__).resolve().parents[1]
WORK_DIR = ROOT / "work"


class DryRunServiceDeskTools(ServiceDeskTools):
    def __init__(self, conf: Config | None = None):
        super().__init__(conf)
        self._ticket_seq = 1
        self._approval_seq = 1
        self._knowledge_cache = None
        self._catalog_cache = None

    def _fetch_all(self, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        return super()._fetch_all(query, params)

    def _fetch_one(self, query: str, params: tuple[Any, ...]) -> dict[str, Any] | None:
        return super()._fetch_one(query, params)

    def list_user_tickets(self, employee_id: str, limit: int = 5) -> list[dict[str, Any]]:
        rows = super().list_user_tickets(employee_id, limit)
        return rows

    def get_ticket_status(self, employee_id: str, ticket_id: str = "", limit: int = 3) -> dict[str, Any]:
        return super().get_ticket_status(employee_id, ticket_id, limit)

    def create_service_request(
        self,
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
    ) -> dict[str, Any]:
        ticket_id = f"EVAL-TKT-{self._ticket_seq:03d}"
        self._ticket_seq += 1
        ticket = {
            "ticket_id": ticket_id,
            "employee_id": employee_id,
            "request_type": request_type,
            "category": category,
            "title": title,
            "description": description,
            "priority": priority,
            "ticket_status": "pending" if need_approval else "open",
            "assignee_group": assignee_group,
            "assignee_user": "",
            "source_channel": "eval",
            "catalog_item_id": "",
            "sla_policy_id": "",
            "response_due_at": "",
            "resolve_due_at": "",
            "escalation_level": 0,
            "problem_id": "",
            "change_scope": change_scope,
        }
        approval = None
        if need_approval:
            manager = self.get_employee_manager(employee_id) or {}
            approval = {
                "approval_id": f"EVAL-APR-{self._approval_seq:03d}",
                "ticket_id": ticket_id,
                "approval_status": "pending",
                "approver_id": manager.get("employee_id", ""),
                "resource_name": resource_name,
                "reason": request_reason or description,
            }
            self._approval_seq += 1
        return {
            "ticket": ticket,
            "approval": approval,
            "notification": {"status": "mocked", "target": assignee_group, "channel": "mock"},
            "catalog_item": None,
            "sla": None,
            "escalation": None,
            "problem_record": None,
        }


def eval_case(workflow: ITServiceDeskWorkflow, item: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    query = item["query"]
    reply = small_talk_reply(query)

    if reply:
        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        return {
            **item,
            "pred_intent": "small_talk",
            "pred_category": "small_talk",
            "pred_should_self_service": False,
            "pred_should_create_ticket": False,
            "pred_top_article_id": None,
            "pred_auto_handle": True,
            "intent_correct": item["gold_intent"] == "small_talk",
            "category_correct": item["gold_category"] == "small_talk",
            "router_joint_correct": item["gold_intent"] == "small_talk" and item["gold_category"] == "small_talk",
            "self_service_correct": item["should_self_service"] is False,
            "create_ticket_correct": item["should_create_ticket"] is False,
            "kb_top1_correct": item["gold_article_id"] is None,
            "route_confidence": 1.0,
            "route_reason": "small_talk_short_circuit",
            "search_mode": "",
            "graph_backend": "route_agent_short_circuit",
            "trace": ["small_talk_short_circuit"],
            "final_answer": reply,
            "latency_ms": elapsed_ms,
            "error": "",
        }

    state = workflow.handle(
        query=query,
        employee_id=item["employee_id"],
        session_id=item["id"],
        previous_state=item.get("previous_state"),
    )
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    top_article = next(iter(state.get("knowledge_hits") or []), {})
    pred_ticket = bool(state.get("need_ticket"))
    pred_self_service = bool(state.get("knowledge_hits")) and not pred_ticket
    pred_auto_handle = state.get("intent") == "ticket_status" or pred_self_service

    return {
        **item,
        "pred_intent": state.get("intent", ""),
        "pred_category": state.get("category", ""),
        "pred_should_self_service": pred_self_service,
        "pred_should_create_ticket": pred_ticket,
        "pred_top_article_id": top_article.get("article_id"),
        "pred_auto_handle": pred_auto_handle,
        "intent_correct": state.get("intent") == item["gold_intent"],
        "category_correct": state.get("category") == item["gold_category"],
        "router_joint_correct": (
            state.get("intent") == item["gold_intent"]
            and state.get("category") == item["gold_category"]
        ),
        "self_service_correct": pred_self_service == item["should_self_service"],
        "create_ticket_correct": pred_ticket == item["should_create_ticket"],
        "kb_top1_correct": top_article.get("article_id") == item["gold_article_id"],
        "route_confidence": state.get("route_confidence", 0.0),
        "route_reason": state.get("route_reason", ""),
        "search_mode": (state.get("knowledge_result") or {}).get("search_mode", ""),
        "graph_backend": state.get("graph_backend", ""),
        "trace": state.get("trace", []),
        "final_answer": state.get("final_answer", ""),
        "latency_ms": elapsed_ms,
        "error": "",
    }


def pct(hit: int, total: int) -> float:
    return round((hit / total) * 100, 2) if total else 0.0


def build_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    valid_rows = [row for row in rows if not row["error"]]
    kb_rows = [row for row in valid_rows if row["gold_article_id"]]

    return {
        "total_cases": len(rows),
        "success_cases": len(valid_rows),
        "error_cases": len(rows) - len(valid_rows),
        "intent_accuracy": pct(sum(row["intent_correct"] for row in valid_rows), len(valid_rows)),
        "router_category_accuracy": pct(sum(row["category_correct"] for row in valid_rows), len(valid_rows)),
        "router_joint_accuracy": pct(sum(row["router_joint_correct"] for row in valid_rows), len(valid_rows)),
        "ticket_decision_accuracy": pct(sum(row["create_ticket_correct"] for row in valid_rows), len(valid_rows)),
        "self_service_accuracy": pct(sum(row["self_service_correct"] for row in valid_rows), len(valid_rows)),
        "kb_top1_hit_rate": pct(sum(row["kb_top1_correct"] for row in kb_rows), len(kb_rows)),
        "auto_handle_ratio": pct(sum(row["pred_auto_handle"] for row in valid_rows), len(valid_rows)),
        "avg_response_ms": round(
            sum(row["latency_ms"] for row in valid_rows) / len(valid_rows),
            2,
        ) if valid_rows else 0.0,
    }


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    fields = [
        "id",
        "query",
        "gold_intent",
        "gold_category",
        "should_self_service",
        "should_create_ticket",
        "gold_article_id",
        "notes",
        "pred_intent",
        "pred_category",
        "pred_should_self_service",
        "pred_should_create_ticket",
        "pred_top_article_id",
        "pred_auto_handle",
        "intent_correct",
        "category_correct",
        "router_joint_correct",
        "self_service_correct",
        "create_ticket_correct",
        "kb_top1_correct",
        "route_confidence",
        "route_reason",
        "search_mode",
        "graph_backend",
        "latency_ms",
        "error",
        "final_answer",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def main() -> None:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    conf = Config()
    tools = DryRunServiceDeskTools(conf)
    router = LLMRouter(conf)
    workflow = ITServiceDeskWorkflow(tools, router)

    rows: list[dict[str, Any]] = []
    for item in EVAL_REQUESTS:
        try:
            rows.append(eval_case(workflow, item))
        except Exception as exc:
            rows.append(
                {
                    **item,
                    "pred_intent": "",
                    "pred_category": "",
                    "pred_should_self_service": False,
                    "pred_should_create_ticket": False,
                    "pred_top_article_id": None,
                    "pred_auto_handle": False,
                    "intent_correct": False,
                    "category_correct": False,
                    "router_joint_correct": False,
                    "self_service_correct": False,
                    "create_ticket_correct": False,
                    "kb_top1_correct": False,
                    "route_confidence": 0.0,
                    "route_reason": "",
                    "search_mode": "",
                    "graph_backend": "",
                    "trace": [],
                    "final_answer": "",
                    "latency_ms": 0.0,
                    "error": str(exc),
                }
            )

    summary = build_summary(rows)
    payload = {"summary": summary, "results": rows}
    json_path = WORK_DIR / "eval_results_latest.json"
    csv_path = WORK_DIR / "eval_results_latest.csv"
    write_json(json_path, payload)
    write_csv(csv_path, rows)

    print("=== Evaluation Summary ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"JSON: {json_path}")
    print(f"CSV:  {csv_path}")


if __name__ == "__main__":
    main()
