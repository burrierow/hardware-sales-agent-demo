"""Enterprise demo knowledge, proposal evidence and quote verification."""

from collections import Counter

from agents import QUOTE_LINE_FIELDS, approval_line, configuration_agent, validate
from domain import DemoError
from seed import PROJECTS, SEGMENTS


DIRECT_ATTACH = "direct_attach_100gbe"
CABLE = "C-DAC-100-3M"
CABLE_SPEC = "100 GbE QSFP28 至 QSFP28 · 3 米 · 无源铜缆"
NOTES = [
    ("KB-DA-I420", "I420 参数面直连配置记录", "SV-I420", "C-NIC-100", 1, 1,
     "两台同型 I420 各使用 1 块标配 C-NIC-100 的 1 个 QSFP28 口。一条 100 GbE 直连链路，另一端口预留。"),
    ("KB-DA-T880", "T880 参数面直连配置记录", "SV-T880", "C-NIC-100", 2, 2,
     "两台同型 T880 各使用 2 块标配 C-NIC-100，每卡 1 个 QSFP28 口。逐卡对接形成两条 100 GbE 链路。"),
    ("KB-DA-BASE", "QSFP28 参数面直连实施前提", "", "C-NIC-100", 0, 0,
     "演示配置记录。匹配 3 米 C-DAC-100-3M 无源 QSFP28 DAC，每条链路一根，线缆两端自带接头，无需另配光模块或参数面交换机。"
     "两机路由长度须满足 3 米线缆。联调须核对实际端口、线缆编码、固件、FEC、MTU、独立地址和网口绑定，实测吞吐。"
     "训练平台若要求 RDMA、特定互联协议或聚合带宽，需核对软硬件栈并实测。未覆盖混合机型、集群扩容及其他介质。"),
]


def initialize(store):
    with store.connect() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS solution_knowledge(
            id TEXT PRIMARY KEY, title TEXT NOT NULL, server TEXT NOT NULL,
            adapter TEXT NOT NULL, adapters INTEGER NOT NULL, links INTEGER NOT NULL, note TEXT NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS solution_knowledge_server ON solution_knowledge(server)")
        db.executemany("INSERT OR IGNORE INTO solution_knowledge VALUES(?,?,?,?,?,?,?)", NOTES)
        db.execute("UPDATE catalog SET spec=? WHERE code=? AND spec=?", (CABLE_SPEC, CABLE, "可作为整机配套部件"))


def _knowledge(store, servers=None):
    with store.connect() as db:
        if servers is None:
            rows = db.execute("SELECT * FROM solution_knowledge ORDER BY server,id").fetchall()
        else:
            rows = [
                row for code in ("", *servers) for row in db.execute(
                    "SELECT * FROM solution_knowledge WHERE server=? ORDER BY id", (code,)
                )
            ]
    return [dict(row) for row in rows]


def planning_facts(store, resources, previous):
    facts = {
        "catalog": [
            {key: row[key] for key in ("code", "category", "name", "spec", "list_price", "stock",
                                       "lead_days", "batch_capacity", "bom")}
            for row in resources["catalog"][:40]
        ],
        "knowledge": _knowledge(store),
        "segments": SEGMENTS,
    }
    if isinstance(previous, dict):
        facts["previous_solution"] = {
            **{key: previous.get(key) for key in (
                "title", "description", "project", "segment", "budget", "deadline", "topology", "total", "lead_days"
            )},
            "lines": [{key: row.get(key) for key in ("code", "quantity", "unit_price", "lead_days")}
                      for row in previous.get("lines", ())[:60]],
        }
    return facts


def topology_blockers(store, lines, topology, resources=None):
    if topology != DIRECT_ATTACH:
        return []
    resources = resources or store.resources()
    catalog = {row["code"]: row for row in resources["catalog"]}
    quantities = Counter()
    for row in lines:
        quantities[row["code"]] += row["quantity"]
    servers = [code for code in quantities if code.startswith("SV-")]
    profiles = [row for row in _knowledge(store, servers) if row["server"]]
    if len(servers) != 1 or quantities[servers[0]] != 2 or len(profiles) != 1:
        return ["参数面直连需要两台相同且有兼容记录的整机，可选 SV-I420 或 SV-T880。"]
    profile = profiles[0]
    server = catalog.get(profile["server"], {})
    adapter_count = sum(row["quantity"] for row in server.get("bom", ()) if row["code"] == profile["adapter"])
    blockers = []
    if adapter_count != profile["adapters"] or profile["adapter"] not in catalog or CABLE not in catalog:
        blockers.append("整机标配网卡或线缆目录与直连兼容记录不一致，需核对配置。")
    if quantities[CABLE] != profile["links"]:
        blockers.append(f"{profile['server']} 双机直连需要 {profile['links']} 根 {CABLE}。")
    if any(catalog.get(code, {}).get("category") == "数通" for code in quantities):
        blockers.append("直连参数面清单含交换机，请核对交换机用途并分列其他网络。")
    return blockers


def _bounded_int(value, minimum, maximum):
    return value if type(value) is int and minimum <= value <= maximum else None


def _text(value, maximum):
    return value.strip()[:maximum] if isinstance(value, str) else ""


def verify_proposal(store, resources, proposal, scope, message):
    if not isinstance(proposal, dict):
        return None
    catalog = {row["code"]: row for row in resources["catalog"]}
    title = _text(proposal.get("title"), 72) or "设备配置方案"
    description = _text(proposal.get("description"), 800) or message[:800]
    segment = proposal.get("segment")
    segment = segment if segment in SEGMENTS else None
    budget = _bounded_int(proposal.get("budget"), 1000, 1000000000)
    deadline = _bounded_int(proposal.get("deadline"), 1, 365)
    topology = proposal.get("topology")
    if topology != DIRECT_ATTACH:
        topology = DIRECT_ATTACH if "背靠背" in message and "参数面" in message else None
    lines = []
    blockers = []
    rows = proposal.get("lines")
    if not isinstance(rows, list) or len(rows) > 60:
        rows = []
        blockers.append("方案清单格式无效或超过 60 行。")
    for row in rows:
        code = row.get("code") if isinstance(row, dict) else None
        quantity = _bounded_int(row.get("quantity"), 1, 1000) if isinstance(row, dict) else None
        if not isinstance(code, str) or code not in catalog or quantity is None:
            blockers.append("方案包含无法核验的 SKU 或数量。")
            continue
        lines.append({"code": code, "quantity": quantity, "unit_price": catalog[code]["list_price"],
                      "reason": _text(row.get("reason"), 250) or "目录配置"})
    if not lines:
        blockers.append("缺少可核验的设备清单。")
    if scope not in PROJECTS:
        blockers.append("请选择项目范围后再进入配置报价。")
    blockers.extend(topology_blockers(store, lines, topology, resources))
    quote_input = {
        "title": title, "description": description, "project": scope, "segment": segment,
        "budget": budget, "deadline": deadline, "preference": "auto", "lines": lines,
    }
    normalized = {
        **quote_input, "project": scope if scope in PROJECTS else next(iter(PROJECTS)),
        "segment": segment or SEGMENTS[0], "budget": budget or 1000000000,
        "deadline": deadline or 365, "adjustment": 0,
    }
    plan = None
    if lines:
        try:
            validated = validate("quote", normalized)
            plan = configuration_agent(validated, resources)
        except DemoError:
            blockers.append("设备清单无法通过配置报价校验。")
    sources = [{"title": "产品目录、典配 BOM 与供应数据"}]
    if topology:
        servers = [row["code"] for row in lines if row["code"].startswith("SV-")]
        sources.extend({"id": row["id"], "title": row["title"], "note": row["note"]}
                       for row in _knowledge(store, dict.fromkeys(servers)))
    verified_lines = []
    if plan:
        if budget is not None and plan["over_budget"]:
            blockers.append(f"按目录价核算，方案超过客户预算 ¥{plan['total'] - budget:,}。")
        if deadline is not None and plan["late"]:
            blockers.append(f"供应估算 {plan['lead_days']} 天，超过客户要求的 {deadline} 天。")
        if plan["unavailable"]:
            blockers.append(f"缺少补货来源：{'、'.join(plan['unavailable'])}。")
        for row in map(approval_line, plan["lines"]):
            if segment is None:
                row.update(segment=None, average_price=None, average_sample_count=0, role=None, role_label=None,
                           approval_reason="请选择客户群后计算审批层级。")
            verified_lines.append({key: row[key] for key in QUOTE_LINE_FIELDS})
    return {
        **quote_input, "lines": verified_lines, "topology": topology,
        "total": plan["total"] if plan else None, "lead_days": plan["lead_days"] if plan else None,
        "blockers": list(dict.fromkeys(blockers)), "sources": sources, "quote_input": quote_input,
    }
