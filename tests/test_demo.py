import io
import os
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from app import create_app
from seed import TENDER_OK, TENDER_RISK


class DemoWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.folder.cleanup)
        self.data_dir = Path(self.folder.name)
        self.reopen()

    def reopen(self):
        self.app = create_app(self.data_dir, codex_enabled=False)
        self.app.testing = True
        self.client = self.app.test_client()

    def request(self, path, body=None, statuses=(200, 201)):
        response = self.client.get(path) if body is None else self.client.post(path, json=body)
        self.assertIn(response.status_code, statuses, response.get_data(as_text=True))
        return response.get_json()

    def as_role(self, role, member=None):
        selection = {"role": role, **({"member_id": member} if member else {})}
        if role == "policy_director":
            selection["policy_pin"] = os.getenv("DEMO_POLICY_PIN", "2601")
        self.request("/api/session", selection)

    def create(self, kind, payload, key=None):
        result = self.request("/api/cases", {"kind": kind, "input": payload, "client_key": key or str(uuid4())})
        return result.get("case", result)

    def case(self, case_id):
        result = self.request(f"/api/cases/{case_id}")
        return result.get("case", result)

    def decide(self, case_id, task, action="approve", statuses=(200, 201)):
        result = self.request(f"/api/cases/{case_id}/decisions", {
            "task_id": task["id"], "action": action, "note": "验收测试",
        }, statuses)
        return result.get("case", result)

    def quote_input(self, **changes):
        return {
            "title": "东区报价 · 验收夹具",
            "project": "east",
            "segment": "政企",
            "description": "4 台通算与 2 台推理节点",
            "quantities": {"通算": 4, "智算推理": 2},
            "preference": "standard",
            "budget": 650_000,
            "deadline": 30,
            "adjustment": 0,
            "unit_prices": {"SV-G210": 46_332, "SV-I420": 143_560},
            **changes,
        }

    def create_quote(self, **changes):
        self.as_role("sales")
        return self.create("quote", self.quote_input(**changes))

    def approve_quote(self):
        case = self.create_quote()
        for task in case["tasks"]:
            self.as_role(task["role"])
            case = self.decide(case["id"], task)
        return case

    def tender_input(self, quote_id, contract, **changes):
        return {
            "title": "东区招标 · 验收夹具",
            "project": "east",
            "contract": contract,
            "competitor": "云栈科技",
            "estimate": 14,
            "quote_id": quote_id,
            **changes,
        }

    def test_device_approvals_are_independent_and_resume_after_reopen(self):
        self.as_role("sales")
        payload, key = self.quote_input(), str(uuid4())
        quote = self.create("quote", payload, key)
        self.assertEqual(quote["id"], self.create("quote", payload, key)["id"])
        case_id = quote["id"]
        by_code = {task["line_code"]: task for task in quote["tasks"]}
        standard, below_average = by_code["SV-G210"], by_code["SV-I420"]
        self.assertEqual("sales_manager", standard["role"])
        self.assertEqual("commercial_director", below_average["role"])
        self.as_role("sales_manager")
        self.decide(case_id, below_average, statuses=(403,))
        partial = self.decide(case_id, standard)
        self.assertEqual("pending", partial["status"])
        self.assertFalse(partial["final_ref"])
        self.reopen()
        self.as_role("commercial_director")
        self.assertEqual("pending", self.case(case_id)["status"])
        complete = self.decide(case_id, below_average)
        self.assertEqual("approved", complete["status"])
        self.assertTrue(complete["final_ref"])
        self.assertEqual(complete["final_ref"], self.decide(case_id, below_average)["final_ref"])
        download = self.client.get(f"/api/cases/{case_id}/download")
        self.assertEqual(200, download.status_code)

    def test_one_line_below_floor_blocks_the_quote(self):
        case = self.create_quote(unit_prices={"SV-G210": 40_000})
        self.assertEqual("blocked", case["status"])
        self.assertEqual([], case["tasks"])

    def test_seal_application_exists_only_after_archival(self):
        quote = self.approve_quote()
        self.assertEqual("approved", quote["status"])
        self.as_role("sales")
        review = self.create("tender", self.tender_input(quote["id"], TENDER_OK))
        case_id = review["id"]
        self.assertEqual("archive_ready", review["status"])
        self.assertFalse(review["archive"])
        self.assertFalse(review["seal"])
        self.assertFalse(review["tasks"])
        first = self.request(f"/api/cases/{case_id}/archive", {})
        archived = first.get("case", first)
        self.assertEqual("pending", archived["status"])
        self.assertTrue(archived["archive"]["sha256"])
        self.assertEqual(archived["archive"]["ref"], archived["seal"]["archive_ref"])
        self.assertEqual(1, len(archived["tasks"]))
        repeated = self.request(f"/api/cases/{case_id}/archive", {})
        self.assertEqual(archived["seal"]["ref"], repeated.get("case", repeated)["seal"]["ref"])
        task = archived["tasks"][0]
        self.decide(case_id, task, statuses=(403,))
        self.as_role("seal_officer")
        self.assertEqual("approved", self.decide(case_id, task)["status"])
        self.assertEqual(200, self.client.get(f"/api/cases/{case_id}/download").status_code)

    def test_material_gaps_and_cross_project_quotes_block_archival(self):
        quote = self.approve_quote()
        self.as_role("sales")
        for contract, project in ((TENDER_RISK, "east"), (TENDER_OK, "north")):
            with self.subTest(project=project, risk=(contract == TENDER_RISK)):
                payload = self.tender_input(quote["id"], contract, project=project)
                response = self.client.post("/api/cases", json={
                    "kind": "tender", "input": payload, "client_key": str(uuid4()),
                })
                if project == "north" and response.status_code in (400, 403, 409):
                    continue
                self.assertIn(response.status_code, (200, 201), response.get_data(as_text=True))
                verdict = response.get_json()
                case = verdict.get("case", verdict)
                self.assertEqual("blocked", case["status"])
                self.assertFalse(case["seal"])
                self.request(f"/api/cases/{case['id']}/archive", {}, statuses=(400, 409))

    def test_tender_text_import(self):
        self.as_role("sales")
        response = self.client.post("/api/tender/document", data={
            "file": (io.BytesIO(TENDER_OK.encode("utf-8")), "sample.txt"),
        }, content_type="multipart/form-data")
        self.assertEqual(200, response.status_code, response.get_data(as_text=True))
        self.assertIn("质量管理体系", response.get_json()["text"])

    def test_project_policy_resolution_and_targeted_delivery(self):
        self.as_role("sales", "u1")
        question = {"project": "east", "question": "验收后 70 天的付款账期可以吗？"}
        before = self.request("/api/policy/ask", question)
        self.assertEqual("2.0", before["version"])
        self.as_role("policy_director", "a4")
        publication = self.create("policy", {
            "title": "东区硬件商务政策 v2.1",
            "project": "east",
            "notify_project": "east",
            "audiences": ["sales"],
            "recipient_ids": ["u1"],
        })
        self.assertEqual("pending", publication["status"])
        self.as_role("policy_director", "a5")
        complete = self.decide(publication["id"], publication["tasks"][0])
        self.assertEqual("approved", complete["status"])
        self.as_role("sales", "u1")
        self.assertEqual("2.1", self.request("/api/policy/ask", question)["version"])
        inbox = self.request("/api/inbox")
        messages = inbox.get("notifications", inbox.get("messages", [])) if isinstance(inbox, dict) else inbox
        self.assertEqual(1, sum(message["case_id"] == publication["id"] for message in messages))
        self.as_role("sales", "u5")
        self.assertEqual("2.0", self.request("/api/policy/ask", {**question, "project": "north"})["version"])
        self.request("/api/policy/ask", question, statuses=(403, 404))
        inbox = self.request("/api/inbox")
        messages = inbox.get("notifications", inbox.get("messages", [])) if isinstance(inbox, dict) else inbox
        self.assertFalse(any(message["case_id"] == publication["id"] for message in messages))


if __name__ == "__main__":
    unittest.main()
