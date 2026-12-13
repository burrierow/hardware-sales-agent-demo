"""Route demo prompts to the authorized WorkBuddy PC assistant via its Open API."""

import json
import os
from secrets import token_hex
from threading import Lock
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from codex_runtime import ASSISTANT_PROMPT, ASSISTANT_SCHEMA, MAX_INPUT_BYTES, validate_assistant


BASE_URL = "https://www.workbuddy.cn/openapi/v2/localassistant"
TIMEOUT_SECONDS = 60
MAX_RESPONSE_BYTES = 1024 * 1024
POLL_SECONDS = 1.5
_slot = Lock()


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener = build_opener(_NoRedirect())


class _WorkBuddyError(Exception):
    pass


def _token():
    return os.environ.get("WORKBUDDY_ACCESS_TOKEN", "").strip()


def status():
    return "ready" if _token() else "auth_required"


def _request(token, deadline, path="", payload=None):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise _WorkBuddyError("timeout")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(BASE_URL + path, data=data, headers=headers)
    try:
        with _opener.open(request, timeout=min(10, remaining)) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            raise _WorkBuddyError("failed")
        result = json.loads(body)
    except HTTPError as exc:
        raise _WorkBuddyError("auth_required" if exc.code in (401, 403) else "failed") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise _WorkBuddyError("unavailable") from exc
    except ValueError as exc:
        raise _WorkBuddyError("failed") from exc
    if not isinstance(result, dict) or result.get("code") != 0 or not isinstance(result.get("data"), dict):
        raise _WorkBuddyError("failed")
    return result["data"]


def _correlated_reply(messages, request_id):
    if not isinstance(messages, list):
        raise _WorkBuddyError("failed")
    for message in messages:
        if not isinstance(message, dict) or message.get("role") != "assistant" or message.get("msg_type") != "text":
            continue
        parts = message.get("content")
        if not isinstance(parts, list) or any(not isinstance(part, str) for part in parts):
            continue
        text = "".join(parts).strip()
        if text.startswith("```json\n") and text.endswith("\n```"):
            text = text.removeprefix("```json\n").removesuffix("\n```").strip()
        try:
            answer = json.loads(text)
        except ValueError:
            continue
        if isinstance(answer, dict) and answer.pop("demo_request_id", None) == request_id:
            if validated := validate_assistant(answer):
                return validated
            raise _WorkBuddyError("failed")
    return None


def ask_assistant(facts):
    token = _token()
    if not token or not token.isascii() or not all(33 <= ord(character) < 127 for character in token):
        return {"status": "auth_required"}
    try:
        data = json.dumps(facts, ensure_ascii=False, allow_nan=False)
        if len(data.encode("utf-8")) > MAX_INPUT_BYTES:
            return {"status": "invalid_input"}
    except (TypeError, ValueError, RecursionError):
        return {"status": "invalid_input"}
    if not _slot.acquire(blocking=False):
        return {"status": "busy"}
    try:
        deadline = monotonic() + TIMEOUT_SECONDS
        if _request(token, deadline).get("online") is not True:
            return {"status": "offline"}
        request_id = token_hex(16)
        schema = {**ASSISTANT_SCHEMA,
                  "properties": {**ASSISTANT_SCHEMA["properties"], "demo_request_id": {"const": request_id}},
                  "required": [*ASSISTANT_SCHEMA["required"], "demo_request_id"]}
        prompt = f"{ASSISTANT_PROMPT}\n只输出一个 JSON 对象，不加解释。按此 Schema 回传请求标识及完整结果。\n"
        prompt += f"{json.dumps(schema, ensure_ascii=False)}\n\n业务输入 JSON：\n{data}"
        sent = _request(token, deadline, "/message", {"content": prompt, "msg_type": "text"})
        message_id = sent.get("message_id")
        if not isinstance(message_id, str) or not message_id or len(message_id) > 256:
            return {"status": "failed"}
        path = "/message?" + urlencode({"message_id": message_id})
        while monotonic() < deadline:
            sleep(min(POLL_SECONDS, max(0, deadline - monotonic())))
            received = _request(token, deadline, path)
            if reply := _correlated_reply(received.get("messages"), request_id):
                return {"status": "ok", **reply}
        return {"status": "timeout"}
    except _WorkBuddyError as exc:
        return {"status": str(exc)}
    finally:
        _slot.release()
