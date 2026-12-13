"""Read-only context and verified navigation for the workbench assistant."""

import codex_runtime
import solution_engine
import workbuddy_runtime
from agents import QUOTE_APPROVAL_RULE, QUOTE_APPROVAL_SOURCE
from domain import DemoError
import policy_sources
from seed import PROJECTS


PAGES = {
    "chat": "AI 对话",
    "overview": "工作总览",
    "quote": "配置报价",
    "tender": "招投标",
    "policy": "政策中心",
    "resources": "资料库",
    "inbox": "我的待办",
}
FAILURES = {
    "disabled": "工作台当前未启用 Codex 对话。",
    "unavailable": "当前环境无法启动 Codex CLI。",
    "auth_required": "请先在本机登录 Codex CLI，再试一次。",
    "model_unavailable": "当前 Codex 登录方式无法使用所配置的模型。",
    "busy": "Codex 正在处理上一条请求，请稍后再试。",
    "timeout": "Codex 请求超时，请稍后再试。",
    "invalid_input": "对话内容过长，请缩短后再试。",
    "failed": "Codex 未返回可用回答，请稍后再试。",
}
WORKBUDDY_FAILURES = {
    "auth_required": "请配置有效的 WorkBuddy 开放平台访问令牌，并确认已授予本地助理读写权限。",
    "offline": "WorkBuddy 本地助理离线。请打开 PC 客户端，登录并连接本地助理。",
    "unavailable": "暂时无法连接 WorkBuddy 开放平台。",
    "busy": "WorkBuddy 正在处理上一条请求，请稍后再试。",
    "timeout": "等待 WorkBuddy 本地助理回复超时。可在 WorkBuddy 客户端查看该请求。",
    "invalid_input": FAILURES["invalid_input"],
    "failed": "WorkBuddy 未返回可用结果，请在客户端检查助理状态后重试。",
}
PROVIDERS = {"codex": codex_runtime, "workbuddy": workbuddy_runtime}


def _failure(state, provider):
    failures = WORKBUDDY_FAILURES if provider == "workbuddy" else FAILURES
    if state not in failures:
        state = "failed"
    return {"text": failures[state], "links": [], "engine": "none", "status": state}


def _history(entries):
    if not isinstance(entries, list) or len(entries) > 50:
        raise DemoError("对话历史格式无效。")
    for entry in entries:
        if (
            not isinstance(entry, dict)
            or entry.get("role") not in ("user", "assistant")
            or not isinstance(entry.get("content"), str)
        ):
            raise DemoError("对话历史格式无效。")
    return [{"role": entry["role"], "content": entry["content"].strip()[:320]} for entry in entries[-6:]]


def _case_metadata(case):
    return {key: case[key] for key in ("id", "kind", "status", "project")}


def _case_context(case):
    result = _case_metadata(case)
    result["tasks"] = [
        {key: task[key] for key in ("role", "status", "can_decide")}
        for task in case["tasks"][:8]
    ]
    events = {event["stage"]: event["payload"] for event in case["events"]}
    fields = {
        "quote": {"configuration": ("total", "over_budget", "lead_days", "late"), "decision": ("budget",)},
        "tender": {"contract": ("version",), "configuration": ("linked", "lead_days")},
        "policy": {"diff": ("previous", "version")},
    }
    result["results"] = {
        stage: {
            key: value for key in names
            if type(value := events[stage].get(key)) in (bool, int, float) or
            (key in ("version", "previous") and type(value) is str and len(value) <= 10)
        }
        for stage, names in fields[case["kind"]].items() if stage in events
    }
    if case["kind"] == "tender" and "contract" in events:
        checks = events["contract"].get("checks", [])
        result["checks"] = [{"key": item["key"], "pass": item["pass"]} for item in checks[:10]]
    return result


def respond(body, member, store, workflow, *, enabled=True):
    provider = body.get("provider", "codex")
    if not isinstance(provider, str) or provider not in PROVIDERS:
        raise DemoError("请选择 Codex 或 WorkBuddy。")
    message = body.get("message")
    if not isinstance(message, str) or not 0 < len(message.strip()) <= 1000:
        raise DemoError("请输入 1 到 1000 字的消息。")
    history = _history(body.get("history", []))
    context = body.get("context", {})
    if not isinstance(context, dict):
        raise DemoError("页面上下文格式无效。")
    page = context.get("page", "chat")
    if not isinstance(page, str) or page not in PAGES:
        raise DemoError("页面上下文无效。")

    project = context.get("project")
    if project is not None and (not isinstance(project, str) or project not in ("", "*", *PROJECTS)):
        raise DemoError("请选择有效的项目范围。")
    if project is not None and not store.can_read(member, project):
        raise DemoError("当前身份无权访问该项目。", 403)

    case = None
    case_id = context.get("case_id")
    if case_id is not None:
        if type(case_id) is not int or not 0 < case_id < 2**63:
            raise DemoError("工作项编号无效。")
        case = workflow.case(case_id, member)
        if project in PROJECTS and case["project"] not in ("", "*", project):
            raise DemoError("工作项不属于当前项目。", 403)
        if page in ("quote", "tender", "policy") and case["kind"] != page:
            raise DemoError("工作项不属于当前业务页面。")
    if not enabled and provider == "codex":
        return _failure("disabled", provider)

    previous = body.get("_previous_solution")
    previous_project = previous.get("project") if isinstance(previous, dict) else None
    scope = project if project in PROJECTS else None
    scope = scope or (case["project"] if case and case["project"] in PROJECTS else None)
    if not scope and previous_project in PROJECTS and store.can_read(member, previous_project):
        scope = previous_project
    scope = scope or member["project"] or ""
    context_facts = {"page": page, "project": scope, "role": member["role"]}
    if case and page != "policy":
        context_facts["case"] = _case_context(case)
    if page in ("chat", "tender", "quote"):
        policy = store.policy(scope)
        context_facts["pricing_authorization"] = {"rule": QUOTE_APPROVAL_RULE, "source": QUOTE_APPROVAL_SOURCE}
        context_facts["policy"] = {"version": policy["version"], "limits": {
            key: value for key, value in policy["limits"].items()
            if key not in ("discount_director_pct", "premium_director_pct")
        }}
    sources = policy_sources.search(store, member, scope, message, grounded=True) if page == "policy" else []
    if page == "policy":
        context_facts["policy_sources"] = [
            {key: record[key] for key in ("id", "title", "kind", "issuer", "date", "version", "scope", "text")}
            for record in sources
        ]
    if page == "resources":
        catalog = store.resources()["catalog"]
        context_facts["catalog"] = [
            {key: item[key] for key in ("code", "name", "category")} for item in catalog[:10]
        ]
    if page == "inbox":
        inbox = workflow.inbox(member)
        tasks = [item for item in inbox["tasks"] if not scope or item["project"] in ("", "*", scope)]
        notices = [item for item in inbox["notifications"] if not scope or item["project"] in ("", "*", scope)]
        context_facts["inbox"] = {
            "pending_count": len(tasks), "unread_count": sum(not item["read_at"] for item in notices),
        }

    cases = []
    if case and page != "policy":
        cases.append(_case_metadata(case))
    visible_cases = [] if page == "policy" else workflow.overview(member)["cases"]
    for item in visible_cases:
        if len(cases) >= 10:
            break
        if item["id"] != case_id and (not scope or item["project"] in ("", "*", scope)):
            cases.append(_case_metadata(item))

    links = {code: {"title": title, "href": f"#{code}"} for code, title in PAGES.items()}
    links.update({f"source:{record['id']}": policy_sources.link(record) for record in sources})
    for item in cases:
        kind, identifier = item["kind"], item["id"]
        links[f"case:{identifier}"] = {"title": f"{PAGES[kind]} #{identifier}", "href": f"#{kind}/{identifier}"}
    facts = {
        "message": message.strip(), "history": history, "context": context_facts,
        "cases": cases, "routes": {code: link["title"] for code, link in links.items()},
    }
    if page != "policy":
        resources = store.resources()
        facts["planning"] = solution_engine.planning_facts(store, resources, previous)
    result = PROVIDERS[provider].ask_assistant(facts)
    if result["status"] != "ok":
        return _failure(result["status"], provider)
    routes = dict.fromkeys(route for route in result["routes"] if isinstance(route, str) and route in links)
    if page == "policy":
        citations = [route for route in routes if route.startswith("source:")]
        if not citations:
            citations = [f"source:{record['id']}" for record in sources]
        routes = dict.fromkeys([*citations, *routes])
    response = {
        "text": result["text"], "links": [links[route] for route in list(routes)[:3]],
        "engine": provider, "status": "ok",
    }
    if page == "policy":
        return response
    if result.get("proposal") is not None and scope not in PROJECTS:
        return {"text": "请先进入所属项目的业务页，再通过 AI 助手生成配置方案。",
                "links": [], "engine": "none", "status": "project_required"}
    solution = solution_engine.verify_proposal(store, resources, result.get("proposal"), scope, message.strip())
    if solution is not None and not solution["lines"]:
        return {"text": "方案没有可通过目录核对的设备。请补充用途或型号后重试。",
                "links": [], "engine": "none", "status": "unverified_configuration"}
    if solution:
        response["solution"] = solution
    return response
