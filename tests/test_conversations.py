import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app


class ConversationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.data_dir = Path(folder.name)
        self.client = create_app(self.data_dir).test_client()

    def create(self):
        return self.client.post("/api/conversations", json={}).get_json()

    def send(self, chat_id, message):
        return self.client.post("/api/assistant", json={
            "message": message, "conversation_id": chat_id, "context": {"page": "chat"},
        })

    @patch("app.codex_runtime.ask_assistant")
    def test_direct_attach_proposal_prices_and_shipping_come_from_local_records(self, model):
        model.return_value = {
            "status": "ok", "text": "建议采用两台 I420 及一根匹配线缆。", "routes": [],
            "proposal": {
                "title": "双机参数面直连", "description": "两台推理服务器，同机型直连",
                "segment": "政企", "budget": 3_000_000, "deadline": None,
                "topology": "direct_attach_100gbe",
                "lines": [
                    {"code": "SV-I420", "quantity": 2, "reason": "同型号组对", "unit_price": 1, "lead_days": 1},
                    {"code": "C-DAC-100-3M", "quantity": 1, "reason": "兼容记录指定的线缆"},
                ],
            },
        }
        chat = self.create()
        response = self.send(chat["id"], "政企客户采购 2 台智算服务器，300 万预算，背靠背参数面互联")
        self.assertEqual(200, response.status_code, response.get_data(as_text=True))
        result = response.get_json()["solution"]
        lines = {line["code"]: line for line in result["lines"]}
        self.assertEqual(148000, lines["SV-I420"]["unit_price"])
        self.assertEqual(10, lines["SV-I420"]["lead_days"])
        self.assertEqual(3, lines["C-DAC-100-3M"]["lead_days"])
        self.assertEqual(297680, result["total"])
        self.assertTrue(any(source.get("id") == "KB-DA-I420" for source in result["sources"]))
        self.assertEqual([], result["blockers"])
        quote = {**result["quote_input"], "deadline": 20, "lines": result["quote_input"]["lines"][:1]}
        refused = self.client.post("/api/cases", json={"kind": "quote", "draft_id": result["id"], "input": quote})
        self.assertEqual(409, refused.status_code)

    @patch("app.assistant_api.respond")
    def test_solution_and_history_survive_restart_and_are_private(self, model):
        chat = self.create()
        quote_input = {
            "title": "政企推理节点", "description": "两个推理节点",
            "project": "east", "segment": "政企", "budget": 3_000_000, "deadline": 30,
            "lines": [{"code": "SV-I420", "quantity": 2, "unit_price": 148000}],
        }
        solution = {
            **quote_input, "total": 296000, "lead_days": 10, "quote_input": quote_input,
            "lines": [{
                "code": "SV-I420", "name": "启衡 I420 · AI 推理型", "spec": "100 GbE",
                "quantity": 2, "unit_price": 148000, "total": 296000, "lead_days": 10,
            }], "blockers": [], "sources": [],
        }
        model.return_value = {"status": "ok", "engine": "codex", "text": "建议采用两台推理服务器。", "links": [],
                              "solution": solution}
        response = self.send(chat["id"], "给政企客户出个两台智算服务器的方案")
        self.assertEqual(200, response.status_code, response.get_data(as_text=True))
        saved = response.get_json()["solution"]
        draft_id = saved["id"]
        self.assertEqual(f"#quote/draft/{draft_id}", response.get_json()["links"][0]["href"])

        self.client = create_app(self.data_dir).test_client()
        messages = self.client.get(f"/api/conversations/{chat['id']}").get_json()["messages"]
        self.assertEqual(["user", "assistant"], [message["role"] for message in messages])
        self.assertEqual(draft_id, messages[1]["solution"]["id"])
        loaded = self.client.get(f"/api/config-drafts/{draft_id}").get_json()
        self.assertEqual(solution["lines"], loaded["lines"])
        self.assertEqual(quote_input, loaded["quote_input"])

        model.return_value = {"status": "ok", "engine": "codex", "text": "已看到此前方案。", "links": []}
        self.send(chat["id"], "上一版是多少台？")
        given = model.call_args.args[0]
        self.assertEqual(2, len(given["history"]))
        self.assertEqual(solution["lines"], given["_previous_solution"]["lines"])
        other = self.create()
        self.assertNotEqual(chat["id"], other["id"])
        self.assertEqual([], other["messages"])

        submit = self.client.post("/api/cases", json={"kind": "quote", "draft_id": draft_id, "input": quote_input})
        self.assertEqual(201, submit.status_code, submit.get_data(as_text=True))
        case_id = submit.get_json()["id"]
        again = self.client.post("/api/cases", json={"kind": "quote", "draft_id": draft_id, "input": quote_input})
        self.assertEqual(case_id, again.get_json()["id"])
        self.assertEqual(case_id, self.client.get(f"/api/config-drafts/{draft_id}").get_json()["submitted_case_id"])

        self.client.post("/api/session", json={"role": "sales", "member_id": "u5"})
        self.assertEqual([], self.client.get("/api/conversations").get_json()["conversations"])
        self.assertEqual(404, self.client.get(f"/api/conversations/{chat['id']}").status_code)
        self.assertEqual(404, self.client.get(f"/api/config-drafts/{draft_id}").status_code)
