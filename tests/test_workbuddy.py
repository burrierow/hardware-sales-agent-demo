import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import create_app
import workbuddy_runtime


class WorkBuddyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.client = create_app(Path(directory.name), codex_enabled=False).test_client()

    def send(self, message, **kwargs):
        return self.client.post("/api/assistant", json={"provider": "workbuddy", "message": message, **kwargs})

    @patch.dict("os.environ", {"WORKBUDDY_ACCESS_TOKEN": "fixture"})
    @patch("workbuddy_runtime.token_hex", return_value="expected-turn-id")
    @patch("workbuddy_runtime.sleep")
    @patch("workbuddy_runtime._opener.open")
    def test_local_assistant_reply_is_correlated_and_passes_through_citation_and_history(self, request, *_):
        chat = self.client.post("/api/conversations", json={}).get_json()
        reply = {"demo_request_id": "expected-turn-id", "text": "按适用的发文核对付款期限。",
                 "routes": ["source:release-1", "https://example.org"], "proposal": None}
        unrelated = {**reply, "demo_request_id": "unrelated-turn-id", "text": "不相关回复"}

        def message(answer, role="assistant"):
            return {"role": role, "msg_type": "text", "content": [json.dumps(answer)]}

        def response(data):
            return io.BytesIO(json.dumps({"code": 0, "data": data}).encode())

        request.side_effect = [response({"online": True}), response({"message_id": "msg/1"}),
                               response({"messages": [message(unrelated), message(reply, "user")]}),
                               response({"messages": [message(reply)]})]
        result = self.send("验收后 70 天付款可以签吗？", context={"page": "policy", "project": "east"},
                           conversation_id=chat["id"])
        self.assertEqual(200, result.status_code)
        self.assertEqual("workbuddy", result.json["engine"])
        self.assertEqual(["#policy/source/release-1"], [link["href"] for link in result.json["links"]])
        requests = [call.args[0] for call in request.call_args_list]
        self.assertEqual(["GET", "POST", "GET", "GET"], [item.get_method() for item in requests])
        self.assertTrue(requests[2].full_url.endswith("/message?message_id=msg%2F1"))
        post = json.loads(requests[1].data)
        self.assertEqual("text", post["msg_type"])
        self.assertIn("expected-turn-id", post["content"])
        self.assertNotIn("fixture", post["content"])
        history = self.client.get(f"/api/conversations/{chat['id']}").json["messages"]
        self.assertEqual("workbuddy", history[1]["engine"])

    @patch("workbuddy_runtime.ask_assistant")
    def test_provider_can_generate_verified_draft(self, provider):
        provider.return_value = {
            "status": "ok", "text": "采用通算服务器。", "routes": ["quote"],
            "proposal": {"title": "通算方案", "description": "通算需求", "segment": "政企",
                         "budget": 100000, "deadline": 30, "topology": None,
                         "lines": [{"code": "SV-G210", "quantity": 2, "reason": "通算", "unit_price": 1}]},
        }
        result = self.send("请出两台通算服务器的方案")
        self.assertEqual("workbuddy", result.json["engine"], result.json)
        draft = result.json["solution"]
        self.assertEqual(46800, draft["lines"][0]["unit_price"])
        self.assertEqual(200, self.client.get(f"/api/config-drafts/{draft['id']}").status_code)

    @patch("workbuddy_runtime._request", return_value={"online": False})
    def test_missing_authorization_and_offline_are_reported_without_sending_a_message(self, request):
        with patch.dict("os.environ", {"WORKBUDDY_ACCESS_TOKEN": ""}):
            self.assertEqual("auth_required", self.send("查询政策").json["status"])
        request.assert_not_called()
        with patch.dict("os.environ", {"WORKBUDDY_ACCESS_TOKEN": "fixture"}):
            self.assertEqual("offline", self.send("查询政策").json["status"])
        request.assert_called_once()
        self.assertEqual(400, self.send("查询政策", provider="custom").status_code)
