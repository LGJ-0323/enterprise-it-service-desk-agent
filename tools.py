from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
import math
import re
from typing import Any

import mysql.connector
import mysql.connector.pooling

from config import Config


def normalize_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    return value


def normalize_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {key: normalize_value(value) for key, value in row.items()}


class ServiceDeskTools:
    _ID_TABLES: dict[str, str] = {
        "it_tickets": "ticket_id",
        "it_approval_requests": "approval_id",
        "problem_records": "problem_id",
    }

    def __init__(self, conf: Config | None = None):
        self.conf = conf or Config()
        self._pool = mysql.connector.pooling.MySQLConnectionPool(
            pool_name=f"it_desk_pool_{id(self)}",
            pool_size=5,
            host=self.conf.mysql_host,
            port=self.conf.mysql_port,
            user=self.conf.mysql_user,
            password=self.conf.mysql_password,
            database=self.conf.mysql_database,
            autocommit=True,
        )
        self._embedding_model = None
        self._knowledge_cache: list[dict[str, Any]] | None = None
        self._catalog_cache: list[dict[str, Any]] | None = None
        self._article_vector_cache: dict[str, list[float]] = {}

    def _connect(self):
        return self._pool.get_connection()

    def _fetch_one(self, query: str, params: tuple[Any, ...]) -> dict[str, Any] | None:
        with self._connect() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(query, params)
            row = cursor.fetchone()
            cursor.close()
        return normalize_row(row)

    def _fetch_all(self, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._connect() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(query, params)
            rows = cursor.fetchall()
            cursor.close()
        return [normalize_row(row) or {} for row in rows]

    def get_employee_it_context(self, employee_id: str, recent_ticket_limit: int = 5) -> dict[str, Any] | None:
        employee = self.get_employee_profile(employee_id)
        if not employee:
            return None
        tickets = self.list_user_tickets(employee_id, recent_ticket_limit)
        open_statuses = {"open", "in_progress", "pending"}
        return {
            "employee": employee,
            "manager": self.get_employee_manager(employee_id),
            "assets": self.get_employee_assets(employee_id),
            "recent_tickets": tickets,
            "open_ticket_count": sum(1 for item in tickets if item.get("ticket_status") in open_statuses),
            "recent_high_priority_issue": any(item.get("priority") == "P1" for item in tickets),
        }

    def get_employee_profile(self, employee_id: str) -> dict[str, Any] | None:
        return self._fetch_one(
            """
            SELECT employee_id, employee_name, department, job_title, manager_id,
                   email, office_location, employment_status
            FROM it_employees
            WHERE employee_id = %s
            """,
            (employee_id,),
        )

    def get_employee_manager(self, employee_id: str) -> dict[str, Any] | None:
        return self._fetch_one(
            """
            SELECT manager.employee_id, manager.employee_name, manager.department,
                   manager.job_title, manager.email, manager.office_location
            FROM it_employees employee
            JOIN it_employees manager ON employee.manager_id = manager.employee_id
            WHERE employee.employee_id = %s
            """,
            (employee_id,),
        )

    def get_employee_assets(self, employee_id: str) -> list[dict[str, Any]]:
        return self._fetch_all(
            """
            SELECT asset_id, employee_id, device_type, device_model, os_name,
                   asset_status, purchase_date, warranty_expire_date
            FROM it_assets
            WHERE employee_id = %s
            ORDER BY device_type, asset_id
            """,
            (employee_id,),
        )

    def list_user_tickets(self, employee_id: str, limit: int = 5) -> list[dict[str, Any]]:
        return self._fetch_all(
            f"""
            SELECT ticket_id, employee_id, category, title, description, priority,
                   ticket_status, assignee_group, assignee_user, source_channel,
                   request_type, catalog_item_id, sla_policy_id, response_due_at,
                   resolve_due_at, escalation_level, problem_id, change_scope,
                   created_at, updated_at
            FROM it_tickets
            WHERE employee_id = %s
            ORDER BY created_at DESC
            LIMIT {max(1, min(limit, 20))}
            """,
            (employee_id,),
        )

    def get_ticket_status(self, employee_id: str, ticket_id: str = "", limit: int = 3) -> dict[str, Any]:
        ticket = None
        if ticket_id:
            ticket = self._fetch_one(
                """
                SELECT ticket_id, employee_id, category, title, description, priority,
                       ticket_status, assignee_group, assignee_user, source_channel,
                       request_type, catalog_item_id, sla_policy_id, response_due_at,
                       resolve_due_at, escalation_level, problem_id, change_scope,
                       created_at, updated_at
                FROM it_tickets
                WHERE ticket_id = %s AND employee_id = %s
                """,
                (ticket_id, employee_id),
            )
        return {
            "status": "success",
            "ticket": ticket or {},
            "tickets": [] if ticket else self.list_user_tickets(employee_id, limit),
        }

    def search_it_knowledge(self, query: str, category: str = "", limit: int = 3) -> list[dict[str, Any]]:
        keywords = self._keywords(query, category) or [query.strip().lower()]
        scored: list[tuple[float, dict[str, Any]]] = []
        for row in self._knowledge_rows():
            score = self._keyword_score(row, keywords, category)
            if score > 0:
                item = dict(row)
                item["score"] = round(score, 3)
                scored.append((score, item))
        scored.sort(key=lambda item: (item[0], item[1].get("confidence_hint", 0)), reverse=True)
        return [item for _, item in scored[: max(1, min(limit, 5))]]

    def retrieve_it_knowledge(self, query: str, category: str = "", limit: int = 3) -> dict[str, Any]:
        rows = self._knowledge_rows()
        keywords = self._keywords(query, category) or [query.strip().lower()]
        limit = max(1, min(limit, 5))
        if not rows:
            return {
                "query": query,
                "category": category,
                "search_mode": "empty",
                "hits": [],
                "top_score": 0.0,
                "should_try_self_service": False,
                "answer_hint": "",
                "citations": [],
            }

        try:
            query_vector = self._embed_texts([query])[0]
            article_vectors = self._article_vectors(rows)
        except Exception as exc:
            hits = self.search_it_knowledge(query, category, limit)
            top_score = float(hits[0].get("score", 0.0)) if hits else 0.0
            return {
                "query": query,
                "category": category,
                "search_mode": "keyword_fallback",
                "embedding_error": str(exc)[:180],
                "hits": hits,
                "top_score": top_score,
                "should_try_self_service": bool(hits and category != "access_request"),
                "answer_hint": hits[0].get("content", "") if hits else "",
                "citations": [item.get("article_id") for item in hits if item.get("article_id")],
            }

        keyword_scores = [self._keyword_score(row, keywords, category) for row in rows]
        max_keyword_score = max(keyword_scores) if keyword_scores else 0.0
        scored: list[tuple[float, dict[str, Any]]] = []
        for row, article_vector, keyword_score in zip(rows, article_vectors, keyword_scores):
            vector_score = max(0.0, self._cosine(query_vector, article_vector))
            keyword_norm = keyword_score / max_keyword_score if max_keyword_score else 0.0
            score = self.conf.kb_vector_weight * vector_score + self.conf.kb_keyword_weight * keyword_norm
            if keyword_score <= 0 and vector_score < self.conf.kb_vector_min_score:
                continue
            item = dict(row)
            item["keyword_score"] = round(keyword_score, 3)
            item["vector_score"] = round(vector_score, 3)
            item["score"] = round(score, 3)
            scored.append((score, item))

        scored.sort(key=lambda item: (item[0], item[1].get("confidence_hint", 0)), reverse=True)
        hits = [item for _, item in scored[:limit]]
        top_score = float(hits[0].get("score", 0.0)) if hits else 0.0
        return {
            "query": query,
            "category": category,
            "search_mode": "hybrid_keyword_vector",
            "hits": hits,
            "top_score": top_score,
            "should_try_self_service": bool(hits and category != "access_request"),
            "answer_hint": hits[0].get("content", "") if hits else "",
            "citations": [item.get("article_id") for item in hits if item.get("article_id")],
        }

    def get_service_catalog_item(
        self,
        query: str = "",
        request_type: str = "",
        category: str = "",
        resource_name: str = "",
    ) -> dict[str, Any] | None:
        rows = self._catalog_rows()
        lowered = f"{query} {resource_name}".lower()
        scored: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            if request_type and row.get("request_type") != request_type:
                continue
            score = 0.0
            if category and row.get("category") == category:
                score += 3.0
            keywords = [item.strip().lower() for item in str(row.get("match_keywords", "")).split(",") if item.strip()]
            score += sum(2.0 for item in keywords if item and item in lowered)
            if resource_name and resource_name.lower() in lowered:
                score += 1.0
            if score > 0:
                scored.append((score, row))
        if not scored:
            return None
        scored.sort(key=lambda item: item[0], reverse=True)
        return dict(scored[0][1])

    def get_sla_policy(self, request_type: str, priority: str, category: str = "") -> dict[str, Any] | None:
        return self._fetch_one(
            """
            SELECT sla_policy_id, policy_name, request_type, category, priority,
                   first_response_minutes, resolve_minutes, escalate_after_minutes,
                   escalation_group, notify_manager, is_active
            FROM sla_policies
            WHERE request_type = %s
              AND priority = %s
              AND is_active = 1
              AND (category = %s OR category = '')
            ORDER BY CASE WHEN category = %s THEN 0 ELSE 1 END
            LIMIT 1
            """,
            (request_type, priority, category, category),
        )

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
        source_channel: str = "agent",
    ) -> dict[str, Any]:
        catalog_item = self.get_service_catalog_item(
            query=description,
            request_type=request_type,
            category=category,
            resource_name=resource_name,
        )
        fulfillment_group = assignee_group or (catalog_item or {}).get("fulfillment_group") or self._assignee_group(category)
        approval_rule = (catalog_item or {}).get("approval_rule") or ("manager" if need_approval else "none")
        effective_priority = priority or (catalog_item or {}).get("default_priority") or "P2"
        sla = self.get_sla_policy(request_type, effective_priority, category) or {}
        now = datetime.now()
        response_due = now + timedelta(minutes=int(sla.get("first_response_minutes") or 0))
        resolve_due = now + timedelta(minutes=int(sla.get("resolve_minutes") or 0))

        ticket_status = "pending" if approval_rule not in {"", "none"} else "open"
        escalation = None
        if int(sla.get("escalate_after_minutes") or 0) > 0:
            escalation = {
                "level": 1,
                "escalation_group": sla.get("escalation_group", ""),
                "escalate_after_minutes": int(sla.get("escalate_after_minutes") or 0),
                "notify_manager": bool(sla.get("notify_manager")),
            }

        ticket = self.create_ticket(
            employee_id=employee_id,
            request_type=request_type,
            category=category,
            title=title,
            description=description,
            priority=effective_priority,
            ticket_status=ticket_status,
            assignee_group=fulfillment_group,
            source_channel=source_channel,
            catalog_item_id=(catalog_item or {}).get("catalog_item_id"),
            sla_policy_id=sla.get("sla_policy_id", ""),
            response_due_at=response_due,
            resolve_due_at=resolve_due,
            escalation_level=int(escalation["level"]) if escalation else 0,
            change_scope=change_scope,
        )

        approval = None
        if approval_rule not in {"", "none"}:
            manager = self.get_employee_manager(employee_id) or {}
            approval = self.create_approval_request(
                employee_id=employee_id,
                request_type="change_review" if request_type == "change" else request_type,
                resource_name=resource_name or title,
                reason=request_reason or description,
                approver_id=manager.get("employee_id", ""),
                ticket_id=ticket["ticket_id"],
            )

        problem_record = None
        if request_type == "problem":
            problem_record = self.create_problem_record(
                source_ticket_id=ticket["ticket_id"],
                affected_category=category,
                summary=title,
                symptoms=description,
                impact_scope="single_user",
                priority=effective_priority,
                owner_group=fulfillment_group,
            )
            ticket["problem_id"] = problem_record["problem_id"]
            self._update_ticket_problem(ticket["ticket_id"], problem_record["problem_id"])

        notification = self.create_notification(
            target=fulfillment_group,
            channel="mock",
            subject=f"{effective_priority} {ticket['ticket_id']} {title}",
            body=f"Reporter: {self._employee_name(employee_id)}; Type: {request_type}; Description: {description}",
        )
        self.record_ticket_event(ticket["ticket_id"], "created", f"Ticket created via {source_channel}.", employee_id)
        if approval:
            self.record_ticket_event(ticket["ticket_id"], "approval_pending", f"Approval {approval['approval_id']} pending.", approval.get("approver_id"))

        return {
            "ticket": ticket,
            "approval": approval,
            "notification": notification,
            "catalog_item": catalog_item,
            "sla": sla,
            "escalation": escalation,
            "problem_record": problem_record,
        }

    def create_ticket(
        self,
        employee_id: str,
        request_type: str,
        category: str,
        title: str,
        description: str,
        priority: str,
        ticket_status: str,
        assignee_group: str,
        source_channel: str,
        catalog_item_id: str | None = None,
        sla_policy_id: str | None = None,
        response_due_at: datetime | None = None,
        resolve_due_at: datetime | None = None,
        escalation_level: int = 0,
        change_scope: str = "",
    ) -> dict[str, Any]:
        ticket_id = self._next_id("it_tickets", "IT")
        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO it_tickets (
                    ticket_id, employee_id, category, title, description, priority,
                    ticket_status, assignee_group, assignee_user, source_channel,
                    request_type, catalog_item_id, sla_policy_id, response_due_at,
                    resolve_due_at, escalation_level, problem_id, change_scope
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    ticket_id,
                    employee_id,
                    category,
                    title,
                    description,
                    priority,
                    ticket_status,
                    assignee_group,
                    None,
                    source_channel,
                    request_type,
                    catalog_item_id,
                    sla_policy_id,
                    response_due_at,
                    resolve_due_at,
                    escalation_level,
                    None,
                    change_scope or None,
                ),
            )
            cursor.close()
        return self._fetch_one(
            """
            SELECT ticket_id, employee_id, category, title, description, priority,
                   ticket_status, assignee_group, assignee_user, source_channel,
                   request_type, catalog_item_id, sla_policy_id, response_due_at,
                   resolve_due_at, escalation_level, problem_id, change_scope,
                   created_at, updated_at
            FROM it_tickets
            WHERE ticket_id = %s
            """,
            (ticket_id,),
        ) or {}

    def create_approval_request(
        self,
        employee_id: str,
        request_type: str,
        resource_name: str,
        reason: str,
        approver_id: str,
        ticket_id: str,
    ) -> dict[str, Any]:
        approval_id = self._next_id("it_approval_requests", "AP")
        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO it_approval_requests (
                    approval_id, employee_id, request_type, resource_name, reason,
                    approval_status, approver_id, ticket_id
                ) VALUES (%s, %s, %s, %s, %s, 'pending', %s, %s)
                """,
                (approval_id, employee_id, request_type, resource_name, reason, approver_id or None, ticket_id),
            )
            cursor.close()
        return self._fetch_one(
            """
            SELECT approval_id, employee_id, request_type, resource_name, reason,
                   approval_status, approver_id, ticket_id, created_at, updated_at
            FROM it_approval_requests
            WHERE approval_id = %s
            """,
            (approval_id,),
        ) or {}

    def create_problem_record(
        self,
        source_ticket_id: str,
        affected_category: str,
        summary: str,
        symptoms: str,
        impact_scope: str,
        priority: str,
        owner_group: str,
    ) -> dict[str, Any]:
        problem_id = self._next_id("problem_records", "PR")
        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO problem_records (
                    problem_id, source_ticket_id, affected_category, summary, symptoms,
                    impact_scope, root_cause, workaround, problem_status, priority, owner_group
                ) VALUES (%s, %s, %s, %s, %s, %s, NULL, NULL, 'investigating', %s, %s)
                """,
                (problem_id, source_ticket_id, affected_category, summary, symptoms, impact_scope, priority, owner_group),
            )
            cursor.close()
        return self._fetch_one(
            """
            SELECT problem_id, source_ticket_id, affected_category, summary, symptoms,
                   impact_scope, root_cause, workaround, problem_status, priority,
                   owner_group, created_at, updated_at
            FROM problem_records
            WHERE problem_id = %s
            """,
            (problem_id,),
        ) or {}

    def create_notification(self, target: str, channel: str, subject: str, body: str) -> dict[str, Any]:
        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO it_notifications (target, channel, subject, body)
                VALUES (%s, %s, %s, %s)
                """,
                (target, channel, subject, body),
            )
            notification_id = cursor.lastrowid
            cursor.close()
        return {
            "notification_id": notification_id,
            "target": target,
            "channel": channel,
            "subject": subject,
            "body": body,
        }

    def record_ticket_event(self, ticket_id: str, event_type: str, event_content: str, operator_id: str | None = None) -> None:
        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO it_ticket_events (ticket_id, event_type, event_content, operator_id)
                VALUES (%s, %s, %s, %s)
                """,
                (ticket_id, event_type, event_content, operator_id),
            )
            cursor.close()

    def _update_ticket_problem(self, ticket_id: str, problem_id: str) -> None:
        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE it_tickets SET problem_id = %s WHERE ticket_id = %s",
                (problem_id, ticket_id),
            )
            cursor.close()

    def _knowledge_rows(self) -> list[dict[str, Any]]:
        if self._knowledge_cache is None:
            self._knowledge_cache = self._fetch_all(
                """
                SELECT article_id, category, title, content, tags, confidence_hint, updated_at
                FROM it_knowledge_articles
                ORDER BY article_id
                """
            )
        return [dict(row) for row in self._knowledge_cache]

    def _catalog_rows(self) -> list[dict[str, Any]]:
        if self._catalog_cache is None:
            self._catalog_cache = self._fetch_all(
                """
                SELECT catalog_item_id, item_name, request_type, category, match_keywords,
                       fulfillment_group, approval_rule, request_mode, required_fields,
                       default_priority, is_active, description
                FROM service_catalog_items
                WHERE is_active = 1
                ORDER BY catalog_item_id
                """
            )
        return [dict(row) for row in self._catalog_cache]

    def _knowledge_text(self, row: dict[str, Any]) -> str:
        return " ".join(str(row.get(field, "") or "") for field in ("title", "content", "tags"))

    def _keywords(self, query: str, category: str = "") -> list[str]:
        lowered = query.lower()
        keywords = {lowered.strip()}
        english_tokens = re.findall(r"[a-z0-9][a-z0-9._+-]{1,}", lowered)
        keywords.update(english_tokens)
        keywords.update(token for token in re.findall(r"[\u4e00-\u9fff]{2,}", query) if len(token) >= 2)
        synonym_map = {
            "travel": {"出差"},
            "trip": {"出差"},
            "vpn": {"vpn"},
            "connect": {"连接"},
            "cannot": {"失败"},
            "failed": {"失败"},
            "login": {"登录"},
            "password": {"密码"},
            "meeting": {"会议"},
            "camera": {"摄像头"},
            "audio": {"音频"},
            "printer": {"打印机"},
            "mailbox": {"邮箱", "邮件"},
            "outlook": {"outlook", "邮箱"},
            "wifi": {"wifi", "无线网络"},
            "software": {"软件"},
            "install": {"安装"},
            "permission": {"权限"},
            "access": {"权限", "访问"},
        }
        for token in english_tokens:
            keywords.update(synonym_map.get(token, set()))
        if category:
            keywords.add(category.lower())
        return [item for item in keywords if item]

    def _keyword_score(self, row: dict[str, Any], keywords: list[str], category: str = "") -> float:
        title = str(row.get("title", "")).lower()
        content = str(row.get("content", "")).lower()
        tags = str(row.get("tags", "")).lower()
        haystack = " ".join((title, content, tags))
        score = 0.0
        if category and row.get("category") == category:
            score += 2.5
        for keyword in keywords:
            if not keyword:
                continue
            if keyword in title:
                score += 3.0
            elif keyword in tags:
                score += 2.0
            elif keyword in haystack:
                score += 1.0
        if any(tag.strip() in haystack for tag in tags.split(",") if tag.strip()):
            score += 0.1
        return score + float(row.get("confidence_hint") or 0.0) * 0.05

    def _embed_texts(self, texts: list[str]) -> list[list[float]]:
        if self._embedding_model is None:
            from sentence_transformers import SentenceTransformer

            self._embedding_model = SentenceTransformer(self.conf.kb_embedding_model)
        vectors = self._embedding_model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return [list(map(float, vector)) for vector in vectors]

    def _article_vectors(self, rows: list[dict[str, Any]]) -> list[list[float]]:
        missing = [row for row in rows if row["article_id"] not in self._article_vector_cache]
        if missing:
            vectors = self._embed_texts([self._knowledge_text(row) for row in missing])
            for row, vector in zip(missing, vectors):
                self._article_vector_cache[row["article_id"]] = vector
        return [self._article_vector_cache[row["article_id"]] for row in rows]

    def _cosine(self, left: list[float], right: list[float]) -> float:
        if not left or not right:
            return 0.0
        dot = sum(a * b for a, b in zip(left, right))
        norm_left = math.sqrt(sum(a * a for a in left))
        norm_right = math.sqrt(sum(b * b for b in right))
        if norm_left == 0 or norm_right == 0:
            return 0.0
        return dot / (norm_left * norm_right)

    def _next_id(self, table_name: str, prefix: str) -> str:
        id_column = self._ID_TABLES[table_name]
        date_part = datetime.now().strftime("%Y%m%d")
        like_pattern = f"{prefix}{date_part}%"
        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"SELECT MAX({id_column}) FROM {table_name} WHERE {id_column} LIKE %s",
                (like_pattern,),
            )
            row = cursor.fetchone()
            cursor.close()
        last_id = row[0] if row else None
        last_seq = int(str(last_id)[-4:]) if last_id else 0
        return f"{prefix}{date_part}{last_seq + 1:04d}"

    def _assignee_group(self, category: str) -> str:
        return {
            "network_vpn": "Network Support",
            "software_install": "Endpoint Support",
            "device_issue": "Device Support",
            "access_request": "IAM Support",
            "general_it": "IT Service Desk",
            "ticket": "IT Service Desk",
        }.get(category, "IT Service Desk")

    def _employee_name(self, employee_id: str) -> str:
        employee = self.get_employee_profile(employee_id) or {}
        return employee.get("employee_name", employee_id)
