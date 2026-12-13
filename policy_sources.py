"""Read-only policy records for the synthetic workbench."""

import re

from agents import QUOTE_APPROVAL_RULE, QUOTE_APPROVAL_SOURCE
from domain import DemoError
from policy_library import GLOBAL_NOTICES, PROJECT_NOTICES
from seed import PROJECTS


PRICING_SECTION = {
    "title": QUOTE_APPROVAL_RULE,
    "text": QUOTE_APPROVAL_SOURCE + " 低于 SKU 授权底线的报价须调整后重拟。",
}


def _project(store, member, project):
    if project not in (None, "", "*", *PROJECTS):
        raise DemoError("请选择有效的项目范围。")
    if not store.can_read(member, project):
        raise DemoError("当前身份无权访问该项目。", 403)
    return project or member["project"] or ""


def _record(identifier, title, kind, issuer, date, version, scope, status, sections, **extra):
    return {
        "id": identifier, "title": title, "kind": kind, "issuer": issuer, "date": date[:10],
        "version": version, "scope": scope, "status": status, "href": f"#policy/source/{identifier}",
        "snippet": sections[0]["text"], "text": "\n\n".join(f"{item['title']}\n{item['text']}" for item in sections),
        "sections": sections, **extra,
    }


def _notice(issuer, scope, notice):
    identifier, title, keywords, body = notice
    email = title.endswith("通知")
    sender = {"sender": f"{issuer} <policy@example.test>"} if email else {}
    return _record(identifier, title, "email" if email else "document", issuer, "2026-12-01",
                   "1.0", scope, "effective", [{"title": "执行要求", "text": body, "keywords": keywords}],
                   **sender)


def _records(store, member, project, *, current_only=False):
    with store.connect() as db:
        history = db.execute("""SELECT id,scope,version,case_id,at,end_at
                                FROM publication_history ORDER BY id DESC""").fetchall()
    for release in history:
        scope = release["scope"]
        if not store.can_read(member, scope) or (scope != "*" and scope != project):
            continue
        if current_only and release["end_at"]:
            continue
        document = store.policy(version=release["version"])
        sections = [{"title": rule["label"], "text": rule["value"] + rule["reason"],
                     "keywords": rule["keywords"]}
                    for key, rule in document["rules"].items() if key != "pricing"]
        sections.append({"title": "报价审批", "text": "新报价的行审批依据《新报价行审批规则通知》。",
                         "keywords": "价格 折扣 报价 均价 溢价 审批 商务总监 销售经理"})
        identifier = f"release-{release['id']}"
        overridden = project in PROJECTS and scope == "*" and any(
            row["scope"] == project and not row["end_at"] for row in history
        )
        status = "superseded" if release["end_at"] or overridden else "effective"
        if current_only and status == "superseded":
            continue
        yield _record(identifier, document["title"], "document", "商务管理部", release["at"],
                      release["version"], scope, status, sections)
    yield _record("pricing-cohort", "新报价行审批规则通知", "email", "商务管理部",
                  "2026-12-03", "2026-12", "*", "effective", [PRICING_SECTION],
                  sender="商务管理部 <commercial@example.test>")
    for issuer, notices in GLOBAL_NOTICES.items():
        for notice in notices:
            yield _notice(issuer, "*", notice)
    for scope, issuer, *notice in PROJECT_NOTICES:
        if scope == project and store.can_read(member, scope):
            yield _notice(issuer, scope, notice)


def _relevance(record, question):
    query = question.strip().casefold()
    metadata = " ".join((record["title"], record["issuer"], record["version"])).casefold()
    if query in metadata:
        return 10
    terms = set(re.findall(r"[a-z0-9][a-z0-9.-]*|[\u4e00-\u9fff]+", query))
    terms.update(word.casefold() for section in record["sections"] for word in section.get("keywords", "").split()
                 if word.casefold() in query)
    if record["id"] == "pricing-cohort":
        aliases = ("报价", "均价", "价格", "折扣", "溢价", "审批", "成交", "sku")
    elif record["id"].startswith("release-"):
        aliases = ("合同",)
    else:
        aliases = ()
    terms.update(word for word in aliases if word in query)
    corpus = " ".join((metadata, record["text"], *(s.get("keywords", "") for s in record["sections"]))).casefold()
    if query in ("邮件", "通知", "正式邮件") and record["kind"] == "email":
        return 4
    if query in ("政策", "文件", "发文", "正式发文") and record["kind"] == "document":
        return 4
    score = sum(1 for term in terms if len(term) > 1 and term in corpus)
    if not score and record["id"].startswith("release-") and any(
        term in query for term in ("当前适用", "有效政策", "生效政策", "现行政策")
    ):
        return 1
    return score


def search(store, member, project, query="", *, grounded=False):
    project = _project(store, member, project)
    query = query.strip()
    if len(query) > 1000:
        raise DemoError("检索词过长。")
    matches = []
    for record in _records(store, member, project, current_only=grounded):
        score = _relevance(record, query) if query else 1
        if score:
            matches.append((score, record))
    matches.sort(key=lambda item: (item[0], item[1]["status"] == "effective", item[1]["date"]), reverse=True)
    if grounded:
        return [record for _, record in matches[:3]]
    return [{key: value for key, value in record.items() if key not in ("text", "sections")}
            for _, record in matches]


def detail(store, member, project, identifier):
    project = _project(store, member, project)
    if not re.fullmatch(r"[a-z0-9-]{1,40}", identifier):
        raise DemoError("找不到该政策来源。", 404)
    # A scoped member can open their own project's records with a bare deep link.
    # A decision member opening a bare deep link may access any authorized project.
    if project in PROJECTS:
        projects = (project,)
    elif member["project"]:
        projects = (member["project"],)
    else:
        projects = ("", *PROJECTS)
    for scope in projects:
        for record in _records(store, member, scope):
            if record["id"] == identifier:
                return record
    raise DemoError("找不到该政策来源。", 404)


def link(record):
    return {"title": record["title"], "href": record["href"], "kind": record["kind"],
            "source_id": record["id"]}
