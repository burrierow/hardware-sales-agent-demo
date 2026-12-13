import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app


class AssistantTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        self.app = create_app(Path(temporary.name))
        self.app.testing = True
        self.client = self.app.test_client()

    def ask(self, message, context, history=None):
        return self.client.post("/api/assistant", json={
            "message": message,
            "context": context,
            "history": history or [],
        })

    @patch("app.codex_runtime.ask_assistant")
    def test_chat_uses_model_route_and_filters_unknown_destinations(self, model):
        model.return_value = {
            "text": "可以在配置报价页面录入需求。",
            "routes": ["quote", "quote", "https://example.org", "javascript:alert(1)", "case:999"],
            "status": "ok",
        }
        response = self.ask("我想准备服务器报价", {"page": "chat"}, [
            {"role": "user", "content": "我要配四台通算服务器"},
            {"role": "assistant", "content": "可以继续提供供货日期。"},
        ])
        self.assertEqual(200, response.status_code, response.get_data(as_text=True))
        body = response.get_json()
        self.assertEqual("codex", body["engine"])
        self.assertEqual("ok", body["status"])
        self.assertEqual(["#quote"], [link["href"] for link in body["links"]])
        facts = model.call_args.args[0]
        self.assertEqual("我想准备服务器报价", facts["message"])
        self.assertEqual(2, len(facts["history"]))

    @patch("app.codex_runtime.ask_assistant")
    def test_distinct_case_context_respects_existing_project_access(self, model):
        created = self.client.post("/api/cases", json={
            "kind": "quote",
            "client_key": "assistant-private-case-test",
            "input": {
                "title": "报价助手验收",
                "project": "east",
                "segment": "政企",
                "preference": "standard",
                "budget": 90_000,
                "deadline": 20,
                "quantities": {"通算": 1},
            },
        })
        self.assertEqual(201, created.status_code, created.get_data(as_text=True))
        case_id = created.get_json()["id"]
        model.return_value = {"text": "查看当前报价的审批任务。", "routes": [f"case:{case_id}"], "status": "ok"}
        context = {"page": "quote", "case_id": case_id}
        response = self.ask("下一步由谁处理？", context)
        self.assertEqual(200, response.status_code, response.get_data(as_text=True))
        self.assertEqual(f"#quote/{case_id}", response.get_json()["links"][0]["href"])
        model.reset_mock()
        session = self.client.post("/api/session", json={"role": "sales", "member_id": "u5"})
        self.assertEqual(200, session.status_code)
        response = self.ask("下一步由谁处理？", context)
        self.assertEqual(403, response.status_code, response.get_data(as_text=True))
        model.assert_not_called()

    @patch("app.codex_runtime.ask_assistant")
    def test_provider_timeout_never_becomes_an_ai_answer_or_link(self, model):
        model.return_value = {"status": "timeout"}
        response = self.ask("我想看投标", {"page": "tender"})
        self.assertEqual(200, response.status_code, response.get_data(as_text=True))
        body = response.get_json()
        self.assertEqual("timeout", body["status"])
        self.assertNotEqual("codex", body["engine"])
        self.assertEqual([], body["links"])


if __name__ == "__main__":
    unittest.main()
