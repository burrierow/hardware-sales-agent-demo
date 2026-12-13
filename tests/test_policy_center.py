import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app


class PolicyCenterTests(unittest.TestCase):
    def setUp(self):
        data = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(data.cleanup)
        pin = patch.dict("os.environ", {"DEMO_POLICY_PIN": "policy-test-access"})
        pin.start()
        self.addCleanup(pin.stop)
        self.client = create_app(Path(data.name)).test_client()

    def switch(self, role, member, pin=None):
        selection = {"role": role, "member_id": member}
        if pin is not None:
            selection["policy_pin"] = pin
        return self.client.post("/api/session", json=selection)

    def sources(self, project="east", text=""):
        result = self.client.get("/api/policy/sources", query_string={"project": project, "q": text})
        self.assertEqual(200, result.status_code, result.get_data(as_text=True))
        return result.get_json()["sources"]

    def document(self, document_id):
        return self.client.get(f"/api/policy/sources/{document_id}")

    def create_publication(self):
        return self.client.post("/api/cases", json={
            "kind": "policy",
            "client_key": "policy-center-auth-fixture",
            "input": {
                "title": "东区政策发文验收", "project": "east",
                "notify_project": "east", "audiences": ["sales"],
            },
        })

    def approve(self, case):
        return self.client.post(f"/api/cases/{case['id']}/decisions", json={
            "task_id": case["tasks"][0]["id"], "action": "approve", "note": "发布验收",
        })

    def test_seed_library_is_searchable_beyond_first_thirty_and_respects_scope(self):
        all_sources = self.sources()
        by_id = {item["id"]: item for item in all_sources}
        self.assertGreaterEqual(len(by_id), 50)
        self.assertEqual(len(by_id), len(all_sources))
        self.assertEqual({"document", "email"}, {item["kind"] for item in all_sources})
        self.assertIn("service-handover", by_id)
        for source_id in by_id:
            result = self.document(source_id)
            self.assertEqual(200, result.status_code, source_id)
            self.assertTrue(result.get_json()["source"]["sections"][0]["text"])
        self.assertIn("direct-rdma", {item["id"] for item in self.sources(text="背靠背")})
        self.assertIn("east-interop-test", by_id)
        self.assertNotIn("north-dock-window", by_id)
        self.assertEqual(404, self.document("north-dock-window").status_code)
        self.assertEqual(200, self.switch("sales", "u5").status_code)
        self.assertIn("north-dock-window", {item["id"] for item in self.sources("north")})
        self.assertEqual(404, self.document("east-interop-test").status_code)

    @patch("app.codex_runtime.ask_assistant")
    def test_policy_question_retrieves_new_library_document(self, provider):
        def answer(facts):
            self.assertIn("source:serial-trace", facts["routes"])
            return {"status": "ok", "text": "装箱时采集序列号。", "routes": ["source:serial-trace"]}

        provider.side_effect = answer
        result = self.client.post("/api/assistant", json={
            "message": "装箱时怎样记录 SN 和序列号？", "context": {"page": "policy", "project": "east"},
        })
        self.assertEqual(200, result.status_code)
        self.assertEqual("#policy/source/serial-trace", result.get_json()["links"][0]["href"])

    def test_authorized_release_and_project_source_access(self):
        self.assertEqual(403, self.create_publication().status_code)
        self.assertEqual(403, self.switch("policy_director", "a4").status_code)
        self.assertEqual(403, self.switch("policy_director", "a4", "wrong").status_code)
        self.assertEqual(200, self.switch("policy_director", "a4", "policy-test-access").status_code)
        pending = self.create_publication()
        self.assertEqual(201, pending.status_code, pending.get_data(as_text=True))
        case = pending.get_json()
        self.assertEqual(403, self.approve(case).status_code)

        self.assertEqual(200, self.switch("sales", "u1").status_code)
        overview = self.client.get("/api/bootstrap").get_json()
        self.assertFalse(any(item["kind"] == "policy" for item in overview["cases"]))
        self.assertIn(self.client.get(f"/api/cases/{case['id']}").status_code, (403, 404))
        self.assertEqual(403, self.approve(case).status_code)
        self.assertFalse(any(item.get("version") == "2.1" for item in self.sources()))

        self.assertEqual(200, self.switch("policy_director", "a5", "policy-test-access").status_code)
        result = self.approve(case)
        self.assertEqual(200, result.status_code, result.get_data(as_text=True))
        self.assertEqual("approved", result.get_json()["status"])
        self.assertEqual(200, self.switch("sales", "u1").status_code)
        project_source = next(item for item in self.sources() if item.get("version") == "2.1")
        seen = self.document(project_source["id"])
        self.assertEqual(200, seen.status_code, seen.get_data(as_text=True))
        self.assertIn("60", seen.get_data(as_text=True))
        self.assertEqual(200, self.switch("sales", "u5").status_code)
        self.assertNotIn(project_source["id"], {item["id"] for item in self.sources("north")})
        self.assertIn(self.document(project_source["id"]).status_code, (403, 404))

    @patch("app.codex_runtime.ask_assistant")
    def test_chat_citations_are_real_local_sources(self, provider):
        payment = self.sources(text="付款")
        pricing = self.sources(text="均价")
        self.assertTrue(payment)
        self.assertTrue(pricing)
        sample_ids = {item["id"] for item in payment}

        def answer(facts):
            relevant = [key for key in facts["routes"] if key.startswith("source:")]
            self.assertTrue(relevant)
            route = next(key for key in relevant if key.removeprefix("source:") in sample_ids)
            return {"status": "ok", "text": "付款期限请核对正式发文。", "routes": [
                route, "source:missing", "https://example.org",
            ]}

        provider.side_effect = answer
        result = self.client.post("/api/assistant", json={
            "message": "验收后的付款期限是多少天？请引用发文。",
            "context": {"page": "policy", "project": "east"},
        })
        self.assertEqual(200, result.status_code, result.get_data(as_text=True))
        response = result.get_json()
        self.assertEqual("codex", response["engine"])
        links = response["links"]
        self.assertTrue(links)
        for link in links:
            self.assertTrue(link["href"].startswith("#policy/source/"), link)
            doc = self.document(link["href"].split("/")[-1])
            self.assertEqual(200, doc.status_code, doc.get_data(as_text=True))
