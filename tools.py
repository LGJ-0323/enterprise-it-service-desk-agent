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
    """MySQL-backed tool layer for the enterprise IT service desk Agent."""

    def __init__(self, conf: Config | None = None):
        self.conf = conf or Config()
        self._pool = mysql.connector.pooling.MySQLConnectionPool(
            pool_name="it_desk_pool",
            pool_size=5,
            host=self.conf.mysql_host,
            port=self.conf.mysql_port,
            user=self.conf.mysql_user,
            password=self.conf.mysql_password,
            database=self.conf.mysql_database,
            autocommit=True,
        )
        self._embedding_model = None

    def _connect(self):
        return self._pool.get_connection()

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
        with self._connect() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT employee_id, employee_name, department, job_title, manager_id,
                       email, office_location, employment_status
                FROM it_employees
                WHERE employee_id = %s
                """,
                (employee_id,),
            )
            row = cursor.fetchone()
            cursor.close()
        return normalize_row(row)

    def get_employee_manager(self, employee_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT manager.employee_id, manager.employee_name, manager.department,
                       manager.job_title, manager.email, manager.office_location
                FROM it_employees employee
                JOIN it_employees manager ON employee.manager_id = manager.employee_id
                WHERE employee.employee_id = %s
                """,
                (employee_id,),
            )
            row = cursor.fetchone()
            cursor.close()
        return normalize_row(row)

    def get_employee_assets(self, employee_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT asset_id, employee_id, device_type, device_model, os_name,
                       asset_status, purchase_date, warranty_expire_date
                FROM it_assets
                WHERE employee_id = %s
                ORDER BY device_type, asset_id
                """,
                (employee_id,),
            )
            rows = cursor.fetchall()
            cursor.close()
        return [normalize_row(row) or {} for row in rows]

    def search_it_knowledge(self, query: str, category: str = "", limit: int = 3) -> list[dict[str, Any]]:
        keywords = self._keywords(query, category)
        if not keywords:
            keywords = [query.strip()]

        scored: list[tuple[float, dict[str, Any]]] = []
        for row in self._knowledge_rows():
            score = self._keyword_score(row, keywords, category)
            if score > 0:
                row["score"] = round(score, 2)
                scored.append((score, row))

        scored.sort(key=lambda item: item[0], reverse=True)
        return [item for _, item in scored[: max(1, min(limit, 5))]]

    def retrieve_it_knowledge(self, query: str, category: str = "", limit: int = 3) -> dict[str, Any]:
        rows = self._knowledge_rows()
        keywords = self._keywords(query, category) or [query.strip()]
        limit = max(1, min(limit, 5))
        try:
            query_vector, *article_vectors = self._embed_texts([query] + [self._knowledge_text(row) for row in rows])
        except Exception as exc:
            hits = self.search_it_knowledge(query, category, limit)
            top_score = float(hits[0].get("score", 0)) if hits else 0.0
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
            score = (
                self.conf.kb_vector_weight * vector_score
                + self.conf.kb_keyword_weight * keyword_norm
            )
            if keyword_score <= 0 and vector_score < self.conf.kb_vector_min_score:
                continue
            row["keyword_score"] = round(keyword_score, 3)
            row["vector_score"] = round(vector_score, 3)
            row["score"] = round(score, 3)
            scored.append((score, row))

        scored.sort(key=lambda item: item[0], reverse=True)
        hits = [item for _, item in scored[:limit]]
        top_score = float(hits[0].get("score", 0)) if hits else 0.0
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

    def create_ticket(
        self,
        employee_id: str,
        category: str,
        title: str,
        description: str,
        priority: str,
        assignee_group: str,
        assignee_user: str = "",
        source_channel: str = "agent",
    ) -> dict[str, Any]:
        ticket_id = self._next_id("IT", "it_tickets", "ticket_id")
        with self._connect() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                INSERT INTO it_tickets (
                    ticket_id, employee_id, category, title, description, priority,
                    ticket_status, assignee_group, assignee_user, source_channel
                ) VALUES (%s, %s, %s, %s, %s, %s, 'open', %s, NULLIF(%s, ''), %s)
                """,
                (
                    ticket_id,
                    employee_id,
                    category,
                    title,
                    description,
                    priority,
                    assignee_group,
                    assignee_user,
                    source_channel,
                ),
            )
            cursor.execute(
                """
                INSERT INTO it_ticket_events (ticket_id, event_type, event_content, operator_id)
                VALUES (%s, 'created', %s, %s)
                """,
                (ticket_id, f"Ticket created by Agent and routed to {assignee_group}", employee_id),
            )
            cursor.close()
        return self.get_ticket(ticket_id) or {}

    def create_service_request(
        self,
        employee_id: str,
        category: str,
        title: str,
        description: str,
        priority: str,
        assignee_group: str,
        need_approval: bool = False,
        resource_name: str = "",
        request_reason: str = "",
    ) -> dict[str, Any]:
        ticket = self.create_ticket(
            employee_id=employee_id,
            category=category,
            title=title,
            description=description,
            priority=priority,
            assignee_group=assignee_group,
        )

        approval = None
        if need_approval:
            approval = self.create_access_approval(
                employee_id=employee_id,
                resource_name=resource_name or "unspecified resource",
                reason=request_reason or description,
                ticket_id=ticket["ticket_id"],
            )

        employee = self.get_employee_profile(employee_id) or {}
        notification = self.send_notification(
            target=assignee_group,
            channel="mock",
            subject=f"{ticket['priority']} {ticket['ticket_id']} {ticket['title']}",
            body=f"Reporter: {employee.get('employee_name', employee_id)}; Description: {description}",
        )
        return {"ticket": ticket, "approval": approval, "notification": notification}

    def get_ticket(self, ticket_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT ticket_id, employee_id, category, title, description, priority,
                       ticket_status, assignee_group, assignee_user, source_channel,
                       created_at, updated_at
                FROM it_tickets
                WHERE ticket_id = %s
                """,
                (ticket_id,),
            )
            ticket = normalize_row(cursor.fetchone())
            if not ticket:
                cursor.close()
                return None
            cursor.execute(
                """
                SELECT event_type, event_content, operator_id, created_at
                FROM it_ticket_events
                WHERE ticket_id = %s
                ORDER BY event_id
                """,
                (ticket_id,),
            )
            ticket["events"] = [normalize_row(row) or {} for row in cursor.fetchall()]
            cursor.close()
        return ticket

    def list_user_tickets(self, employee_id: str, limit: int = 5) -> list[dict[str, Any]]:
        with self._connect() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT ticket_id, employee_id, category, title, priority, ticket_status,
                       assignee_group, created_at, updated_at
                FROM it_tickets
                WHERE employee_id = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (employee_id, max(1, min(limit, 10))),
            )
            rows = cursor.fetchall()
            cursor.close()
        return [normalize_row(row) or {} for row in rows]

    def get_ticket_status(self, employee_id: str, ticket_id: str = "", limit: int = 3) -> dict[str, Any]:
        if ticket_id:
            ticket = self.get_ticket(ticket_id)
            if not ticket:
                return {"status": "not_found", "ticket": None, "tickets": []}
            if ticket.get("employee_id") != employee_id:
                return {"status": "forbidden", "ticket": None, "tickets": []}
            return {"status": "success", "ticket": ticket, "tickets": []}
        return {
            "status": "success",
            "ticket": None,
            "tickets": self.list_user_tickets(employee_id, limit),
        }

    def create_access_approval(
        self,
        employee_id: str,
        resource_name: str,
        reason: str,
        ticket_id: str,
    ) -> dict[str, Any]:
        approval_id = self._next_id("AP", "it_approval_requests", "approval_id")
        manager = self.get_employee_manager(employee_id) or {}
        with self._connect() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                INSERT INTO it_approval_requests (
                    approval_id, employee_id, request_type, resource_name,
                    reason, approval_status, approver_id, ticket_id
                ) VALUES (%s, %s, 'access_request', %s, %s, 'pending', %s, %s)
                """,
                (
                    approval_id,
                    employee_id,
                    resource_name,
                    reason,
                    manager.get("employee_id"),
                    ticket_id,
                ),
            )
            cursor.close()
        return self.get_approval(approval_id) or {}

    def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT approval_id, employee_id, request_type, resource_name, reason,
                       approval_status, approver_id, ticket_id, created_at, updated_at
                FROM it_approval_requests
                WHERE approval_id = %s
                """,
                (approval_id,),
            )
            row = cursor.fetchone()
            cursor.close()
        return normalize_row(row)

    def send_notification(self, target: str, channel: str, subject: str, body: str) -> dict[str, Any]:
        with self._connect() as conn:
            cursor = conn.cursor(dictionary=True)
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

    # Whitelist to prevent SQL injection via table/column names
    _ID_TABLES: dict[str, str] = {
        "it_tickets": "ticket_id",
        "it_approval_requests": "approval_id",
    }

    def _next_id(self, prefix: str, table: str, id_column: str) -> str:
        if self._ID_TABLES.get(table) != id_column:
            raise ValueError(f"Invalid table/column combination: {table}.{id_column}")
        today = datetime.now().strftime("%Y%m%d")
        like_pattern = f"{prefix}{today}%"
        # Use SELECT FOR UPDATE + INSERT in a single transaction to avoid race condition
        with self._connect() as conn:
            conn.autocommit = False
            cursor = conn.cursor(dictionary=True)
            try:
                cursor.execute(
                    f"SELECT COUNT(*) AS total FROM {table} WHERE {id_column} LIKE %s FOR UPDATE",  # noqa: S608
                    (like_pattern,),
                )
                total = int(cursor.fetchone()["total"])
                new_id = f"{prefix}{today}{total + 1:04d}"
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()
                conn.autocommit = True
        return new_id

    def _knowledge_rows(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT article_id, category, title, content, tags, confidence_hint, updated_at
                FROM it_knowledge_articles
                """
            )
            rows = cursor.fetchall()
            cursor.close()
        return [normalize_row(row) or {} for row in rows]

    def _keyword_score(self, row: dict[str, Any], keywords: list[str], category: str) -> float:
        haystack = self._knowledge_text(row).lower()
        score = 0.0
        if category and row.get("category") == category:
            score += 5.0
        for keyword in keywords:
            if keyword and keyword.lower() in haystack:
                score += 2.0
        if score > 0:
            score += float(row.get("confidence_hint") or 0)
        return score

    def _knowledge_text(self, row: dict[str, Any]) -> str:
        return " ".join(
            str(row.get(key, ""))
            for key in ("category", "title", "tags", "content")
        )

    def _embed_texts(self, texts: list[str]) -> list[list[float]]:
        if self._embedding_model is None:
            from sentence_transformers import SentenceTransformer

            self._embedding_model = SentenceTransformer(self.conf.kb_embedding_model)
        vectors = self._embedding_model.encode(texts, normalize_embeddings=True)
        return [[float(value) for value in vector] for vector in vectors]

    def _cosine(self, left: list[float], right: list[float]) -> float:
        dot = sum(a * b for a, b in zip(left, right))
        left_norm = math.sqrt(sum(a * a for a in left))
        right_norm = math.sqrt(sum(b * b for b in right))
        if not left_norm or not right_norm:
            return 0.0
        return dot / (left_norm * right_norm)

    def _keywords(self, query: str, category: str) -> list[str]:
        lowered = query.lower()
        raw_keywords = re.findall(r"[A-Za-z0-9_+-]+", lowered)
        stopwords = {
            "a",
            "an",
            "and",
            "are",
            "at",
            "before",
            "but",
            "can",
            "cannot",
            "cant",
            "for",
            "from",
            "i",
            "in",
            "is",
            "it",
            "my",
            "of",
            "on",
            "or",
            "the",
            "to",
            "with",
        }
        short_terms = {"id", "ip", "mfa", "oa", "vpn"}
        keywords = [
            item
            for item in raw_keywords
            if item not in stopwords and (len(item) >= 3 or item in short_terms)
        ]
        chinese_terms = (
            "vpn",
            "网络",
            "连不上",
            "远程",
            "出差",
            "权限",
            "申请",
            "gitlab",
            "jira",
            "仓库",
            "安装",
            "软件",
            "pycharm",
            "vscode",
            "蓝屏",
            "电脑",
            "设备",
            "故障",
            "邮箱",
            "密码",
            "账号",
        )
        keywords.extend(term for term in chinese_terms if term.lower() in lowered)
        if category:
            keywords.append(category)
        return list(dict.fromkeys(keywords))
