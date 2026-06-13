import json
import re
import unittest

from config import Config
from llm_router import LLMRouter
from route_agent import small_talk_reply
from tools import ServiceDeskTools
from workflow import ITServiceDeskWorkflow


class FakeRouterLLMClient:
    def complete(self, prompt: str) -> str:
        match = re.search(r"User query:\s*(.*)", prompt)
        query = match.group(1) if match else prompt
        if "not resolved" in query:
            return json.dumps(
                {
                    "intent": "unresolved_followup",
                    "category": "general_it",
                    "urgency": "P2",
                    "missing_slots": [],
                    "confidence": 0.93,
                    "reason": "User says the previous issue is still unresolved.",
                }
            )
        if "GitLab" in query:
            return json.dumps(
                {
                    "intent": "access_request",
                    "category": "access_request",
                    "urgency": "P2",
                    "resource_name": "GitLab",
                    "request_reason": "payment system development",
                    "missing_slots": [],
                    "confidence": 0.96,
                    "reason": "User requests access to GitLab.",
                }
            )
        if "ticket status" in query:
            return json.dumps(
                {
                    "intent": "ticket_status",
                    "category": "ticket",
                    "urgency": "P3",
                    "ticket_id": "",
                    "missing_slots": [],
                    "confidence": 0.91,
                    "reason": "User asks for ticket progress.",
                }
            )
        return json.dumps(
            {
                "intent": "incident",
                "category": "network_vpn",
                "urgency": "P1",
                "missing_slots": [],
                "confidence": 0.97,
                "reason": "VPN connectivity issue with business travel impact.",
            }
        )


class CompanyITProblemWorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conf = Config()
        cls.tools = ServiceDeskTools(cls.conf)
        cls.router = LLMRouter(cls.conf, FakeRouterLLMClient())
        cls.workflow = ITServiceDeskWorkflow(cls.tools, cls.router)

    def test_employee_it_context(self):
        context = self.tools.get_employee_it_context("E1001")

        self.assertEqual(context["employee"]["employee_id"], "E1001")
        self.assertEqual(context["manager"]["employee_id"], "E9001")
        self.assertTrue(any(asset["asset_id"] == "LT-1001" for asset in context["assets"]))
        self.assertIn("open_ticket_count", context)

    def test_retrieve_it_knowledge_hits_vpn(self):
        result = self.tools.retrieve_it_knowledge("VPN cannot connect before travel", "network_vpn")
        hits = result["hits"]

        self.assertGreaterEqual(len(hits), 1)
        self.assertEqual(hits[0]["article_id"], "KA-VPN-001")
        self.assertIn(result["search_mode"], {"hybrid_keyword_vector", "keyword_fallback"})
        if result["search_mode"] == "hybrid_keyword_vector":
            self.assertIn("vector_score", hits[0])
            self.assertIn("keyword_score", hits[0])
        self.assertTrue(result["should_try_self_service"])

    def test_vpn_unresolved_creates_ticket_from_llm_route(self):
        state1 = self.workflow.handle("VPN cannot connect before business travel", "E1001", "unit-vpn")
        state2 = self.workflow.handle(
            "not resolved",
            "E1001",
            "unit-vpn",
            {"last_issue": state1.get("last_issue")},
        )

        self.assertEqual(state1["trace"][0], "route_request")
        self.assertEqual(state1["graph_backend"], "langgraph")
        self.assertEqual(state1["route_confidence"], 0.97)
        self.assertEqual(state2["ticket"]["category"], "network_vpn")
        self.assertEqual(state2["ticket"]["priority"], "P1")
        self.assertEqual(state2["ticket"]["assignee_group"], "Network Support")
        self.assertIn("notification", state2)

    def test_access_request_creates_ticket_and_approval_from_llm_route(self):
        state = self.workflow.handle(
            "Need GitLab access because I am joining payment system development",
            "E1001",
            "unit-access",
        )

        self.assertEqual(state["intent"], "access_request")
        self.assertEqual(state["resource_name"], "GitLab")
        self.assertEqual(state["ticket"]["assignee_group"], "IAM Support")
        self.assertEqual(state["approval"]["approval_status"], "pending")
        self.assertEqual(state["approval"]["approver_id"], "E9001")

    def test_get_ticket_status_by_employee(self):
        result = self.tools.get_ticket_status("E1001", limit=2)

        self.assertEqual(result["status"], "success")
        self.assertIsInstance(result["tickets"], list)

    def test_retrieve_it_knowledge_hits_password_reset(self):
        result = self.tools.retrieve_it_knowledge("我忘记公司账号密码了，还被锁了", "general_it")
        hits = result["hits"]

        self.assertGreaterEqual(len(hits), 1)
        self.assertEqual(hits[0]["article_id"], "KA-ACC-004")

    def test_small_talk_reply(self):
        self.assertIn("企业 IT 服务台 Agent", small_talk_reply("你好"))
        self.assertIn("不客气", small_talk_reply("谢谢"))
        self.assertEqual("", small_talk_reply("VPN 连不上"))


if __name__ == "__main__":
    unittest.main()
