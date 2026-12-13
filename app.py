"""Local Flask entry point for the hardware sales agent demo."""

from argparse import ArgumentParser
from hmac import compare_digest
from io import BytesIO
from os import environ
from pathlib import Path
from secrets import token_hex
import sys


ROOT = Path(__file__).resolve().parent
DEFAULT_DATA_DIR = ROOT / ".demo-data"
LOCAL_PACKAGES = DEFAULT_DATA_DIR / "vendor"
if LOCAL_PACKAGES.is_dir():
    sys.path.append(str(LOCAL_PACKAGES))

from flask import Flask, jsonify, render_template, request, send_file, session
from werkzeug.exceptions import HTTPException

import assistant_api
import codex_runtime
import policy_sources
import solution_engine
import workbuddy_runtime
from agents import quote_preview, validate
from conversation_store import ConversationStore
from domain import DemoError, Store
from seed import AUDIENCES, CATEGORIES, MEMBERS, PROJECTS, ROLES, SEGMENTS, TENDER_OK, TENDER_RISK
from tender_documents import MAX_FILE_BYTES, extract_document


_MEMBER_INDEX = {
    member_id: {"id": member_id, "name": name, "role": role, "project": project}
    for member_id, name, role, project in MEMBERS
}


def _member():
    return _MEMBER_INDEX.get(session.get("member_id"), _MEMBER_INDEX["u1"])


def _json_body():
    if not request.is_json:
        raise DemoError("请以 JSON 格式提交请求。", 415)
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise DemoError("请求正文必须为有效的 JSON 对象。")
    return body


def create_app(data_dir=None, *, codex_enabled=None):
    from workflow import Workflow

    data_path = Path(data_dir) if data_dir is not None else DEFAULT_DATA_DIR
    data_path.mkdir(parents=True, exist_ok=True)
    store = Store(data_path / "business.sqlite3")
    store.initialize()
    solution_engine.initialize(store)
    chats = ConversationStore(store)
    workflow = Workflow(store, data_path / "checkpoints.sqlite3")
    workflow.recover()

    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=token_hex(32),
        DEMO_POLICY_PIN=environ.get("DEMO_POLICY_PIN", "2601"),
        SESSION_COOKIE_NAME="hardware_sales_demo",
        SESSION_COOKIE_SAMESITE="Strict",
        TRUSTED_HOSTS=["127.0.0.1", "localhost"],
        MAX_CONTENT_LENGTH=MAX_FILE_BYTES + 64 * 1024,
        MAX_FORM_PARTS=10,
    )
    app.json.ensure_ascii = False
    app.json.sort_keys = False

    def use_codex(body):
        return codex_enabled is not False and body.get("use_codex") is True

    @app.before_request
    def check_request_origin():
        if request.method != "POST" or not request.path.startswith("/api/"):
            return
        origin = request.headers.get("Origin")
        if origin and origin != request.host_url.rstrip("/"):
            raise DemoError("请在本地工作台中提交请求。", 403)
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            raise DemoError("请在本地工作台中提交请求。", 403)

    @app.after_request
    def response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.errorhandler(DemoError)
    def demo_error(error):
        return jsonify(error=str(error)), error.status

    @app.errorhandler(HTTPException)
    def http_error(error):
        if not request.path.startswith("/api/"):
            return error
        messages = {
            400: "请求格式或访问地址无效。",
            404: "找不到该资源。",
            405: "该请求方法不可用。",
            413: "请求过大，附件大小上限为 2 MB。",
            415: "请求格式不受支持。",
            500: "本地工作台暂时无法完成请求。",
        }
        response = error.get_response()
        response.set_data(app.json.dumps({"error": messages.get(error.code, "无法完成该请求。")}))
        response.content_type = "application/json"
        return response

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/bootstrap")
    def bootstrap():
        member = _member()
        overview = workflow.overview(member)
        resources = store.resources()
        codex = codex_runtime.status()
        if codex_enabled is False:
            codex.update(enabled=False, engine="rules", status="disabled", message="当前由本地规则提供分析。")
        samples = {
            "quote": {"budget": 650_000, "deadline": 30, "preference": "standard", "adjustment": 0},
            "tender_ok": {"contract": TENDER_OK, "competitor": "云栈科技", "estimate": 24},
            "tender_risk": {"contract": TENDER_RISK, "competitor": "云栈科技", "estimate": 24},
            "policy": {"project": "east", "notify_project": "east", "audiences": ["sales", "presales"]},
            "policy_question": "验收后 70 天付款可以签吗？",
        }
        return jsonify({
            **overview, "catalog": resources["catalog"], "resources": resources,
            "projects": PROJECTS, "roles": ROLES, "role": member["role"], "member": member,
            "members": list(_MEMBER_INDEX.values()), "member_id": member["id"],
            "categories": CATEGORIES, "segments": SEGMENTS, "audiences": AUDIENCES,
            "samples": samples, "codex": codex, "workbuddy": {"status": workbuddy_runtime.status()},
        })

    @app.post("/api/session")
    def change_identity():
        body = _json_body()
        role = body.get("role")
        member_id = body.get("member_id")
        if not isinstance(role, str) or role not in ROLES:
            raise DemoError("请选择有效的演示角色。")
        if member_id is None:
            member = next((record for record in _MEMBER_INDEX.values() if record["role"] == role), None)
        elif isinstance(member_id, str):
            member = _MEMBER_INDEX.get(member_id)
        else:
            member = None
        if not member or member["role"] != role:
            raise DemoError("请选择与所选角色匹配的演示成员。")
        if role == "policy_director":
            pin = body.get("policy_pin")
            expected = app.config["DEMO_POLICY_PIN"]
            if (not isinstance(pin, str) or not expected
                    or not compare_digest(pin.encode("utf-8", "surrogatepass"), expected.encode())):
                raise DemoError("请输入有效的演示决策身份口令。", 403)
        session["member_id"] = member["id"]
        return jsonify(role=role, member=member)

    @app.get("/api/cases/<int:case_id>")
    def case_detail(case_id):
        return jsonify(workflow.case(case_id, _member()))

    @app.post("/api/quote/preview")
    def preview_quote():
        return jsonify(quote_preview(_json_body(), _member(), store))

    @app.post("/api/cases")
    def case_submit():
        body = _json_body()
        member = _member()
        draft_id = body.get("draft_id")
        client_key = body.get("client_key")
        if draft_id is not None:
            draft = chats.draft(draft_id, member)
            inputs = body.get("input")
            if body.get("kind") != "quote" or not isinstance(inputs, dict) or inputs.get("project") != draft["project"]:
                raise DemoError("报价须使用该配置草稿的所属项目。", 409)
            if draft.get("topology"):
                topology_lines = validate("quote", inputs)["lines"]
                blockers = solution_engine.topology_blockers(store, topology_lines, draft["topology"])
                if blockers:
                    raise DemoError("；".join(blockers), 409)
            client_key = chats.submission_key(draft_id)
        elif isinstance(client_key, str) and client_key.startswith("configuration-draft:"):
            raise DemoError("请从配置草稿提交该方案。", 409)
        case = workflow.submit(
            body.get("kind"), body.get("input"), client_key, member, use_codex=use_codex(body)
        )
        return jsonify(case), 201

    @app.post("/api/cases/<int:case_id>/archive")
    def case_archive(case_id):
        return jsonify(workflow.archive(case_id, _member()))

    @app.post("/api/cases/<int:case_id>/decisions")
    def case_decide(case_id):
        body = _json_body()
        case = workflow.decide(case_id, body.get("task_id"), body.get("action"), body.get("note"), _member())
        return jsonify(case)

    @app.get("/api/cases/<int:case_id>/download")
    def case_download(case_id):
        content, filename = workflow.download(case_id, _member())
        return send_file(BytesIO(content), as_attachment=True, download_name=filename)

    @app.get("/api/inbox")
    def inbox():
        return jsonify(workflow.inbox(_member()))

    @app.post("/api/inbox/<int:notice_id>/read")
    def notice_read(notice_id):
        return jsonify(workflow.mark_read(notice_id, _member()))

    @app.post("/api/policy/ask")
    def policy_ask():
        body = _json_body()
        answer = workflow.ask_policy(body.get("project"), body.get("question"), _member(), use_codex=use_codex(body))
        return jsonify(answer)

    @app.get("/api/policy/sources")
    def policy_search():
        return jsonify(sources=policy_sources.search(store, _member(), request.args.get("project"),
                                                  request.args.get("q", "")))

    @app.get("/api/policy/sources/<source_id>")
    def policy_source_detail(source_id):
        return jsonify(source=policy_sources.detail(store, _member(), request.args.get("project"), source_id))

    @app.post("/api/assistant")
    def assistant():
        body, member = _json_body(), _member()
        chat_id = body.get("conversation_id")
        revision = None
        body.pop("_previous_solution", None)
        if chat_id is not None:
            revision, body["history"], previous = chats.context(chat_id, member)
            if previous:
                body["_previous_solution"] = previous
        context = body.get("context")
        if isinstance(context, dict) and context.get("draft_id") is not None:
            draft = chats.draft(context["draft_id"], member)
            if context.get("page") != "quote" or context.get("project") not in (None, draft["project"]):
                raise DemoError("当前页面与配置草稿不匹配。", 409)
            body["context"] = {**context, "project": draft["project"]}
            body["_previous_solution"] = draft
        result = assistant_api.respond(body, member, store, workflow, enabled=codex_enabled is not False)
        return jsonify(chats.complete(member, body["message"].strip(), result, chat_id, revision))

    @app.get("/api/conversations")
    def conversation_list():
        return jsonify(conversations=chats.list(_member()))

    @app.post("/api/conversations")
    def conversation_create():
        return jsonify(chats.create(_member())), 201

    @app.get("/api/conversations/<int:chat_id>")
    def conversation_detail(chat_id):
        return jsonify(chats.get(chat_id, _member()))

    @app.get("/api/config-drafts/<int:draft_id>")
    def configuration_draft(draft_id):
        return jsonify(chats.draft(draft_id, _member()))

    @app.post("/api/tender/document")
    def tender_document():
        upload = request.files.get("file")
        if not upload or not upload.filename:
            raise DemoError("请选择要提取正文的招标附件。")
        return jsonify(extract_document(upload.filename, upload.stream))

    return app


if __name__ == "__main__":
    parser = ArgumentParser(description="在本机启动企业硬件销售智能体工作台。")
    parser.add_argument("--port", type=int, default=8765, help="本机监听端口，默认 8765。")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="SQLite 数据所在目录。")
    options = parser.parse_args()
    if not 1 <= options.port <= 65535:
        parser.error("--port 须为 1–65535 之间的整数")
    create_app(options.data_dir).run(host="127.0.0.1", port=options.port, debug=False)
