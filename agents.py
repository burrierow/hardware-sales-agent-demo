import math
import re
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_UP
from itertools import product

from domain import DemoError
from seed import AUDIENCES, CATEGORIES, COMPONENTS, PRODUCTS, PROJECTS, ROLES, SEGMENTS


QUOTE_APPROVAL_RULE = "同 SKU、同客户群历史成交均价审批"
QUOTE_APPROVAL_SOURCE = "成交历史中同 SKU、同客户群的全部样本取算术平均，四舍五入到分。低于均价或缺少匹配样本由商务总监复核，其余由销售经理审核。"


NEED_WORDS = {
    "通算": r"通算(?:服务器)?|通用服务器",
    "智算推理": r"智算(?!训练)(?:推理)?(?:节点|服务器)?|推理(?:节点|服务器)?",
    "智算训练": r"训练(?:节点|服务器)?|智算训练(?:节点|服务器)?",
    "数通": r"数据中心交换机|交换机|数通",
    "无线": r"无线(?:接入点)?|AP",
    "存储": r"全闪存阵列|存储(?:阵列)?",
    "服务": r"部署(?:服务)?|实施(?:服务)?",
    "延保": r"高级维保|延保",
}


def text_field(data, field, label, maximum, *, required=True):
    value = data.get(field, "")
    if not isinstance(value, str) or len(value.strip()) > maximum or (required and not value.strip()):
        raise DemoError(f"{label}须填写，最多 {maximum} 个字符。" if required else f"{label}最多 {maximum} 个字符。")
    return value.strip()


def int_field(data, field, label, minimum, maximum):
    value = data.get(field)
    if type(value) is not int or not minimum <= value <= maximum:
        raise DemoError(f"{label}须为 {minimum}–{maximum} 的整数。")
    return value


def money_cents(value, label):
    try:
        if type(value) not in (str, int, float):
            raise InvalidOperation
        amount = Decimal(str(value))
        cents = amount * 100
        if not amount.is_finite() or not 0 < amount <= 1000000000 or cents != cents.to_integral_value():
            raise InvalidOperation
        return int(cents)
    except (InvalidOperation, ValueError):
        raise DemoError(f"{label}须大于 0 元，不超过 10 亿元，且至多两位小数。") from None


def yuan(cents):
    return cents // 100 if cents % 100 == 0 else cents / 100


def parse_needs(description, quantities):
    needs = {}
    for category, names in NEED_WORDS.items():
        quantity = quantities.get(category)
        if quantity is None:
            match = re.search(rf"(?:{names})\s*[×xX：:]?\s*(\d+)\s*(?:台|套|项|个)?", description, re.I)
            if not match:
                match = re.search(rf"(\d+)\s*(?:台|套|项|个)\s*(?:{names})", description, re.I)
            quantity = int(match[1]) if match else 0
        if type(quantity) is not int or not 0 <= quantity <= 1000:
            raise DemoError(f"{category}数量须为 0–1000 的整数。")
        if quantity:
            needs[category] = quantity
    if not needs:
        raise DemoError("请填写数量，或在需求中写明品类及数量，例如“通算 4 台、推理 2 台、交换机 2 台”。")
    return needs


def validate(kind, data, *, allow_empty_lines=False):
    title = text_field(data, "title", "工作项名称", 72)
    project = data.get("project", "")
    if not isinstance(project, str) or (project not in PROJECTS and (kind != "policy" or project != "")):
        raise DemoError("请选择有效的项目范围。")
    payload = {"title": title, "project": project}
    if kind == "quote":
        description = text_field(data, "description", "客户需求", 800, required=False)
        quantities = data.get("quantities", {})
        segment, preference = data.get("segment"), data.get("preference", "auto")
        if not isinstance(quantities, dict) or segment not in SEGMENTS or preference not in ("auto", "standard", "enhanced"):
            raise DemoError("所选客户群、配置偏好或数量无效。")
        adjustment = data.get("adjustment")
        if adjustment is not None and (type(adjustment) not in (float, int) or not -40 <= adjustment <= 40):
            raise DemoError("报价调整须介于 -40% 和 +40% 之间。")
        allowed_codes = {row[0]: row[2] for row in PRODUCTS + COMPONENTS}
        rows = data.get("lines", [])
        changes = data.get("unit_prices", {})
        if not isinstance(rows, list) or len(rows) > 60 or not isinstance(changes, dict):
            raise DemoError("请检查报价行格式，最多可提交 60 行。")
        if any(code not in allowed_codes for code in changes):
            raise DemoError("单价覆盖含目录中不存在的 SKU。")
        prices = {code: money_cents(value, f"{code} 单价") for code, value in changes.items()}
        lines = []
        needs = {}
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("code"), str) or row["code"] not in allowed_codes:
                raise DemoError("报价行含无效的 SKU。")
            code = row["code"]
            quantity = int_field(row, "quantity", "报价行数量", 1, 1000)
            unit_price = row.get("unit_price")
            cents = money_cents(unit_price, f"{code} 单价") if unit_price not in ("", None) else None
            reason = text_field(row, "reason", "报价理由", 250, required=False)
            lines.append({"code": code, "quantity": quantity, "unit_price_cents": cents, "reason": reason})
            category = allowed_codes[code]
            needs[category] = needs.get(category, 0) + quantity
        payload.update(segment=segment, description=description, needs=needs if needs or allow_empty_lines else parse_needs(description, quantities),
                       preference=preference, budget=int_field(data, "budget", "客户预算", 1000, 1000000000),
                       deadline=int_field(data, "deadline", "交付天数", 1, 365), adjustment=adjustment,
                       lines=lines, unit_prices_cents=prices)
    elif kind == "tender":
        competitor = text_field(data, "competitor", "竞争对手", 50, required=False)
        quote_id = data.get("quote_id")
        if quote_id is not None and (type(quote_id) is not int or quote_id < 1):
            raise DemoError("关联方案编号无效。")
        estimate = int_field(data, "estimate", "预计交付天数", 1, 365) if data.get("estimate") is not None else None
        payload.update(contract=text_field(data, "contract", "客户合同正文", 24000), competitor=competitor,
                       estimate=estimate or (None if quote_id else 24), quote_id=quote_id)
    elif kind == "policy":
        audiences = data.get("audiences", [])
        recipients = data.get("recipient_ids", [])
        notify_project = data.get("notify_project", project)
        if not isinstance(audiences, list) or any(not isinstance(role, str) or role not in AUDIENCES for role in audiences):
            raise DemoError("通知角色包含无效选项。")
        if not isinstance(recipients, list) or len(recipients) > 50 or any(not isinstance(item, str) for item in recipients):
            raise DemoError("通知人员包含无效选项。")
        if notify_project not in ["", *PROJECTS]:
            raise DemoError("通知项目范围无效。")
        payload.update(version="2.1", audiences=sorted(set(audiences)), recipient_ids=sorted(set(recipients)),
                       notify_project=notify_project)
    return payload


def requirement_agent(case, policy):
    return {"summary": f"已确认 {len(case['needs'])} 类需求，交付期限 {case['deadline']} 天",
            "needs": case["needs"], "budget": case["budget"], "deadline": case["deadline"],
            "segment": case["segment"], "policy_version": policy["version"]}


def build_candidate(selection, inputs, index, *, keep_rows=False):
    explicit = bool(inputs.get("lines"))
    entries = inputs.get("lines") or [
        {"code": item["code"], "quantity": inputs["needs"][item["category"]]}
        for item in selection
    ]
    inventory = Counter()
    for entry in entries:
        inventory[entry["code"]] += entry["quantity"]
    fixed_cents = 0
    flexible_cents = 0
    overrides = inputs.get("unit_prices_cents", {})

    def entry_price(entry):
        price = entry.get("unit_price_cents")
        if explicit and price is None:
            return index[entry["code"]]["list_price"] * 100
        return price if price is not None else overrides.get(entry["code"])
    for entry in entries:
        override = entry_price(entry)
        if override is None:
            flexible_cents += index[entry["code"]]["list_price"] * 100 * entry["quantity"]
        else:
            fixed_cents += override * entry["quantity"]
    rate = None if explicit else inputs["adjustment"]
    budget_cents = inputs["budget"] * 100
    if rate is None and flexible_cents:
        raw = 1000 * (Decimal(budget_cents - fixed_cents) / flexible_cents - 1)
        rate = float(max(Decimal(-400), min(Decimal(0), raw.to_integral_value(rounding=ROUND_FLOOR))) / 10)
    rate = rate or 0
    multiplier = 1 + Decimal(str(rate)) / 100
    grouped = {}
    for row_index, entry in enumerate(entries):
        code = entry["code"]
        listing = index[code]["list_price"] * 100
        cents = entry_price(entry)
        cents = cents or int((listing * multiplier).to_integral_value(rounding=ROUND_HALF_UP))
        group = grouped.setdefault((code, cents, row_index if keep_rows else None), {"quantity": 0, "reasons": []})
        group["quantity"] += entry["quantity"]
        reason = entry.get("reason")
        if reason and reason not in group["reasons"]:
            group["reasons"].append(reason)
    demand = Counter()
    bom_total = Counter()
    build_times = {}
    assigned = {}
    for code, quantity in inventory.items():
        item = index[code]
        assigned[code] = item["stock"]
        if item["type"] == "部件":
            demand[code] += quantity
            bom_total[code] += quantity
            continue
        make = max(0, quantity - item["stock"])
        for part in item["bom"]:
            demand[part["code"]] += make * part["quantity"]
            bom_total[part["code"]] += quantity * part["quantity"]
        if make and item["batch_capacity"] > 0:
            build_times[code] = math.ceil(make / item["batch_capacity"]) * item["lead_days"]
    lines = []
    for (code, cents, _), group in grouped.items():
        item, quantity = index[code], group["quantity"]
        listing = item["list_price"] * 100
        stock = min(quantity, assigned[code])
        assigned[code] -= stock
        history = [row for row in item["history"] if row["segment"] == inputs["segment"]]
        average_cents = int((
            sum(Decimal(str(row["price"])) * 100 for row in history) / len(history)
        ).to_integral_value(rounding=ROUND_HALF_UP)) if history else None
        deviation = round((cents - listing) * 100 / listing, 6)
        reason = "；".join(group["reasons"]) or (
            "按目录价申请" if not deviation else f"按客户商务条件申请 {deviation:+g}% 价格调整"
        )
        lines.append({"id": f"L{len(lines) + 1:02d}", "code": code, "name": item["name"],
                      "category": item["category"], "quantity": quantity, "list_price": item["list_price"],
                      "list_price_cents": listing, "unit_price_cents": cents, "unit_price": yuan(cents),
                      "total_cents": cents * quantity, "total": yuan(cents * quantity),
                      "deviation_pct": deviation, "reason": reason, "stock": stock,
                      "to_make": quantity - stock, "spec": item["spec"], "floor_pct": item["floor_pct"],
                      "bom": item["bom"], "history": history, "segment": inputs["segment"],
                      "average_price_cents": average_cents, "average_sample_count": len(history),
                      "average_price": yuan(average_cents) if history else None,
                      "reference": yuan(average_cents) if history else None})
    supply = []
    unavailable = [code for code, qty in inventory.items()
                   if index[code]["type"] != "部件" and qty > index[code]["stock"] and index[code]["batch_capacity"] <= 0]
    for code, needed in sorted(demand.items()):
        part = index[code]
        shortage = max(0, needed - part["stock"])
        capacity = part["batch_capacity"]
        delay = math.ceil(shortage / capacity) * part["lead_days"] if capacity > 0 else 0
        if shortage and capacity <= 0:
            unavailable.append(code)
        supply.append({"code": code, "name": part["name"], "needed": needed, "stock": part["stock"],
                       "shortage": shortage, "days": delay if not shortage or capacity else None,
                       "bom_quantity": bom_total[code]})
    component_delays = {row["code"]: row["days"] for row in supply}
    for line in lines:
        code = line["code"]
        item = index[code]
        parts = [code] if item["type"] == "部件" else [
            part["code"] for part in item["bom"] if inventory[code] > item["stock"]
        ]
        delays = [component_delays[part] for part in parts]
        production = None if code in unavailable or None in delays else max(delays, default=0) + build_times.get(code, 0)
        line.update(production_days=production, logistics_days=3, lead_days=production + 3 if production is not None else None)
    component_days = max((row["days"] or 0 for row in supply), default=0)
    lead = 3 + component_days + max(build_times.values(), default=0)
    listing = sum(line["list_price"] * line["quantity"] for line in lines)
    total = sum(line["total_cents"] for line in lines)
    margin_issues = list(dict.fromkeys(
        line["code"] for line in lines if line["unit_price_cents"] * 100 < line["list_price_cents"] * line["floor_pct"]
    ))
    return {"lines": lines, "supply": supply, "bom_totals": dict(bom_total), "lead_days": lead,
            "assembly_days": max(build_times.values(), default=0), "component_days": component_days, "logistics_days": 3,
            "listing": listing, "total": yuan(total), "total_cents": total,
            "rate": rate, "below_floor": margin_issues, "over_budget": total > budget_cents,
            "late": lead > inputs["deadline"], "unavailable": unavailable}


def configuration_agent(inputs, resources):
    catalog = resources["catalog"]
    index = {row["code"]: row for row in catalog}
    choices = []
    for category in CATEGORIES:
        if category not in inputs["needs"]:
            continue
        items = sorted([row for row in catalog if row["category"] == category], key=lambda row: row["list_price"])
        overrides = [item for item in items if item["code"] in inputs.get("unit_prices_cents", {})]
        if overrides:
            if len(overrides) > 1 and not inputs.get("lines"):
                raise DemoError("同一品类的多个单价覆盖请直接填写分行。")
            items = overrides
        elif category == "通算" and inputs["preference"] != "auto":
            items = [items[0] if inputs["preference"] == "standard" else items[-1]]
        choices.append(items)
    candidates = [build_candidate(selection, inputs, index) for selection in product(*choices)]
    candidates.sort(key=lambda row: (
        sum((bool(row["below_floor"]), row["over_budget"], row["late"], bool(row["unavailable"]))),
        max(0, row["lead_days"] - inputs["deadline"]), max(0, row["total"] - inputs["budget"]),
        -row["rate"], row["total"],
    ))
    selected = candidates[0]
    selected["alternatives"] = [{"codes": [line["code"] for line in row["lines"]], "total": row["total"],
                                 "days": row["lead_days"], "rate": row["rate"],
                                 "pass": not (row["below_floor"] or row["over_budget"] or row["late"] or row["unavailable"])}
                                for row in candidates[1:]]
    selected["summary"] = f"已生成 {len(selected['lines'])} 项典配与服务，预计 {selected['lead_days']} 天交付"
    return selected


def approval_line(line):
    average = line.get("average_price_cents")
    if average is None:
        role = "commercial_director"
        reason = "无同 SKU、同客户群成交历史，需商务总监人工复核。"
    elif line["unit_price_cents"] < average:
        role = "commercial_director"
        reason = "申请单价低于同 SKU、同客户群历史成交均价，需商务总监复核。"
    else:
        role = "sales_manager"
        reason = "申请单价达到同 SKU、同客户群历史成交均价，由销售经理审核。"
    return {**line, "role": role, "role_label": ROLES[role], "approval_reason": reason}


def pricing_agent(plan, policy):
    lines = [approval_line(line) for line in plan["lines"]]
    roles = list(dict.fromkeys(line["role"] for line in lines))
    deviation = round((plan["total_cents"] - plan["listing"] * 100) / plan["listing"], 6)
    return {
        "summary": f"已核算 {len(lines)} 条报价行及各行审批层级",
        "role": roles[0] if len(roles) == 1 else None, "roles": roles, "lines": lines, "rate": deviation,
        "listing": plan["listing"], "total": plan["total"],
        "version": policy["version"], "rule": QUOTE_APPROVAL_RULE, "source": QUOTE_APPROVAL_SOURCE,
        "reference": sum(line["reference"] * line["quantity"] for line in lines) if all(
            line["reference"] is not None for line in lines
        ) else None,
    }


def quote_blockers(inputs, plan):
    blockers = []
    if plan["late"]:
        blockers.append(f"供货估算 {plan['lead_days']} 天，超过客户要求的 {inputs['deadline']} 天。可协商货期或调整典配。")
    if plan["over_budget"]:
        excess = yuan(plan["total_cents"] - inputs["budget"] * 100)
        blockers.append(f"拟报价超过预算 ¥{excess:,}。请调整方案或商务条件。")
    if plan["below_floor"]:
        blockers.append(f"以下 SKU 报价低于授权底线：{'、'.join(plan['below_floor'])}。请降低折扣或重拟清单。")
    if plan["unavailable"]:
        blockers.append(f"缺少补货来源：{'、'.join(plan['unavailable'])}。请确认供给后重拟。")
    return blockers


QUOTE_LINE_FIELDS = (
    "code", "name", "spec", "quantity", "segment", "list_price", "average_price", "average_sample_count",
    "unit_price", "total", "production_days", "logistics_days", "lead_days", "role", "role_label",
    "approval_reason", "reason",
)


def quote_preview(data, member, store):
    budget, deadline = data.get("budget"), data.get("deadline")
    inputs = validate("quote", {
        "title": "配置报价预览", "project": data.get("project"), "segment": data.get("segment"),
        "budget": 1000000000 if budget is None else budget,
        "deadline": 365 if deadline is None else deadline,
        "lines": data.get("lines"),
    }, allow_empty_lines=True)
    if not store.can_read(member, inputs["project"]):
        raise DemoError("当前成员无权访问该项目。", 403)
    if not inputs["lines"]:
        return {"lines": [], "total": 0, "lead_days": 0, "blockers": []}
    catalog = {row["code"]: row for row in store.resources()["catalog"]}
    plan = build_candidate([], inputs, catalog, keep_rows=True)
    plan["over_budget"] = budget is not None and plan["over_budget"]
    plan["late"] = deadline is not None and plan["late"]
    lines = [{key: row[key] for key in QUOTE_LINE_FIELDS} for row in map(approval_line, plan["lines"])]
    return {"lines": lines, "total": plan["total"], "lead_days": plan["lead_days"],
            "blockers": quote_blockers(inputs, plan)}


def quote_verdict(inputs, plan, pricing):
    blockers = quote_blockers(inputs, plan)
    brief = (f"{inputs['title']}，面向{inputs['segment']}客户。拟交付 {sum(inputs['needs'].values())} 件/项，"
             f"报价 ¥{plan['total']:,}，目录合计 ¥{plan['listing']:,}，预算 ¥{inputs['budget']:,}，"
             f"估算 {plan['lead_days']} 天交付。行审批采用{QUOTE_APPROVAL_RULE}。")
    return {"summary": "决策 Agent 放行，已生成领导审批摘要" if not blockers else "决策 Agent 拦截，需修改方案",
            "pass": not blockers, "role": pricing["role"], "brief": brief, "blockers": blockers,
            "action": f"已按报价行分派 {len(pricing['lines'])} 项独立审批"}


def evidence(lines, words):
    return [line for line in lines if any(word in line for word in words)]


def bounded_rule(key, label, lines, pattern, limit, unit, suggestion, months=False):
    values = []
    for line in lines:
        for match in re.finditer(pattern, line):
            value = int(match[1])
            if months and match[2] == "年":
                value *= 12
            values.append((value, line))
    if not values:
        return {"key": key, "label": label, "pass": False, "evidence": " / ".join(lines)[:650] or "未找到明确条款",
                "result": "无法自动确认", "suggestion": suggestion}
    value, line = max(values)
    passed = value <= limit
    return {"key": key, "label": label, "pass": passed, "value": value, "evidence": line,
            "result": f"{value}{unit}，政策上限 {limit}{unit}", "suggestion": "" if passed else suggestion}


def tender_audit(inputs, policy, delivery_estimate):
    lines = [line.strip() for line in re.split(r"[\n。；;]", inputs["contract"]) if line.strip()]
    limits = policy["limits"]
    days = r"(?<![\d.])(\d{1,4})\s*(?:个\s*)?(?:自然日|工作日|天|日)"
    payment_lines = evidence(lines, ("付款", "账期", "支付", "回款"))
    payment = bounded_rule("payment", "付款账期", payment_lines, days, limits["payment_days"], "天",
                           f"建议约定验收后 {limits['payment_days']} 个自然日内付款。")
    if payment["pass"] and not re.search(r"验收.{0,12}(?:后|起)", payment["evidence"]):
        payment.update(**{"pass": False}, result="付款期限起算点需核实", suggestion="请明确从验收合格之日起算。")
    if any("工作日" in line for line in payment_lines):
        payment.update(**{"pass": False}, result="含工作日口径，需明确为自然日",
                       suggestion=f"请改为最长 {limits['payment_days']} 个自然日。")
    warranty = bounded_rule("warranty", "标准质保", evidence(lines, ("质保", "保修", "维保")),
                            r"(?<![\d.])(\d{1,4})\s*(个月|月|年)", limits["warranty_months"], "个月",
                            f"建议采用 {limits['warranty_months']} 个月标准质保，超出部分单独购买延保。", months=True)
    liability_lines = evidence(lines, ("赔偿", "责任", "违约"))
    liability = bounded_rule("liability", "赔偿责任上限", [line for line in liability_lines if "合同总" in line],
                             r"(?<![\d.])(\d{1,3})\s*[%％]", limits["liability_pct"], "%",
                             f"建议约定累计赔偿责任不超过合同总价的 {limits['liability_pct']}%。")
    unlimited = [line for line in liability_lines if "无限责任" in line
                 and not re.search(r"(?:不承担|不接受|无须承担|排除)无限责任", line)]
    if unlimited:
        liability.update(**{"pass": False}, result="包含无限责任条款", evidence=" / ".join(unlimited)[:650],
                         suggestion=f"删除无限责任，明确累计赔偿以合同总价的 {limits['liability_pct']}% 为上限。")
    delivery_lines = evidence(lines, ("交付", "货期", "供货"))
    windows = [(int(match[1]), line) for line in delivery_lines for match in re.finditer(days, line)]
    shortest = min(windows) if windows else (0, "未找到明确交付期限")
    minimum = delivery_estimate + limits.get("tender_buffer_days", 0)
    delivery_origin = re.search(r"合同(?:签署|签订|生效).{0,8}(?:后|起)", shortest[1])
    delivery_ok = bool(windows) and shortest[0] >= minimum and delivery_origin and not any(
        "工作日" in line for line in delivery_lines
    )
    delivery_detail = f"交付要求 {shortest[0]} 天，内部至少需 {minimum} 天" if windows else "无法自动确认"
    if windows and not delivery_origin:
        delivery_detail += "，起算点待核实"
    delivery = {"key": "delivery", "label": "交付承诺", "pass": delivery_ok, "value": shortest[0],
                "evidence": shortest[1], "result": delivery_detail,
                "suggestion": "" if delivery_ok else f"建议约定合同生效后不少于 {minimum} 个自然日交付。"}
    checks = [payment, warranty, liability, delivery]
    return {"summary": f"完成 {len(checks)} 项合同条款核对，{sum(not row['pass'] for row in checks)} 项需沟通",
            "checks": checks, "version": policy["version"], "estimate": delivery_estimate}


def tender_strategy(inputs, resources):
    competitor = next((row for row in resources["competitors"] if row["name"] == inputs["competitor"]), None)
    return {"summary": f"已生成{competitor['name']}对标策略" if competitor else "已生成通用投标策略",
            "profile": competitor["profile"] if competitor else "暂无匹配的友商情报样例",
            "strategy": competitor["strategy"] if competitor else "按招标评分点逐条响应，附典配、交付计划和维保范围，避免代替客户确认技术分值。"}


def tender_response(inputs, audit, resources, plan):
    certificates = [row for row in resources["certificates"] if re.search(row["pattern"], inputs["contract"], re.I)]
    expired = [row["name"] for row in certificates if row["expires"] < date.today().isoformat()]
    unanswered = []
    technical = []
    quantities = Counter()
    all_codes = {row["code"] for row in resources["catalog"]}
    for line in (plan or {}).get("lines", []):
        quantities[line["code"]] += line["quantity"]
    for number, sentence in enumerate(re.split(r"[\n。；;]+", inputs["contract"]), start=1):
        terms = re.split(r"[、，,]|以及|及(?=第|需)|和(?=第|需)", sentence)
        for term in terms:
            if re.search(r"无需|免于|不要求", term):
                continue
            if re.search(r"证书|证照|认证|资质|检测报告|测试报告|体系证明", term):
                if not any(re.search(row["pattern"], term, re.I) for row in certificates):
                    unanswered.append(term.strip()[:150])
                continue
            match = re.search(r"\b(?:SV|NW|WL|ST|PS|C)-[A-Z0-9-]+\b", term, re.I)
            if match:
                code = match[0].upper()
                count = re.search(r"(?:[×xX]|数量\s*[:：]?)\s*(\d+)", term) or re.search(r"(\d+)\s*(?:台|件|套|颗|项)", term)
                requested = int(count[1]) if count else 1
                passed = code in all_codes and (plan is None or quantities[code] >= requested)
                technical.append({"label": f"设备 {code}", "pass": passed, "code": code, "required": requested,
                                  "actual": quantities[code] if plan else None,
                                  "evidence": term.strip(), "location": f"条款 {number}"})
            elif re.search(r"技术要求|强制要求|必须|强制|★|\bshall\b|\bmandatory\b", term, re.I) and not any(
                term.strip() and term.strip() in check["evidence"] for check in audit["checks"]
            ):
                technical.append({"label": "未映射的强制要求", "pass": False, "evidence": term.strip(),
                                  "location": f"条款 {number}"})
    deviations = [{"label": row["label"], "original": row["evidence"], "proposed": row["suggestion"]}
                  for row in audit["checks"] if not row["pass"]]
    return {"summary": f"已整理 {len(certificates)} 份证书及 {len(deviations)} 条商务偏离建议",
            "certificates": [{**row, "sample": True} for row in certificates], "deviations": deviations,
            "technical": technical, "missing": unanswered + expired}


def tender_verdict(inputs, audit, strategy, response, configuration):
    blockers = [f"{row['label']}：{row['result']}" for row in audit["checks"] if not row["pass"]]
    blockers += [f"资格证据需补充：{entry}" for entry in response["missing"]]
    blockers += [f"{row['location']}：{row['label']}需补充证据" for row in response["technical"] if not row["pass"]]
    if configuration.get("blocker"):
        blockers.append(configuration["blocker"])
    brief = (f"{inputs['title']}，按政策 v{audit['version']} 审查 {len(audit['checks'])} 项商务条款。"
             f"已准备 {len(response['certificates'])} 份证书。竞争策略：{strategy['strategy']}")
    ready = not blockers and configuration["linked"]
    return {"summary": ("配置与条款证据已通过，待定稿归档" if ready else "单独条款预审通过") if not blockers
            else "审查发现待处理的证据或条款",
            "pass": not blockers, "archive_ready": ready, "role": "seal_officer", "brief": brief, "blockers": blockers,
            "action": "由销售确认定稿并归档" if ready else "补充同项目已批报价及待处理证据"}


def policy_diff(previous, current):
    changes = [{"key": key, "label": rule["label"], "old": previous["rules"].get(key, {}).get("value", "此前无对应条款"),
                "new": rule["value"], "reason": rule["reason"]}
               for key, rule in current["rules"].items()
               if key != "pricing" and previous["rules"].get(key, {}).get("value") != rule["value"]]
    return {"summary": f"已对比 v{previous['version']} 与 v{current['version']}，识别 {len(changes)} 个更新",
            "previous": previous["version"], "version": current["version"], "changes": changes}


def audience_agent(inputs, members):
    name = PROJECTS[inputs["project"]] if inputs["project"] else "全部项目"
    return {"summary": f"{name}发布范围内符合阅读权限的接收人共 {len(members)} 位", "members": members,
            "audiences": [AUDIENCES[role] for role in inputs["audiences"]], "scope": inputs["project"],
            "notify_project": inputs["notify_project"]}


def policy_verdict(inputs, diff, audience):
    lines = [f"{row['label']}：{row['new']} 变更原因：{row['reason']}" for row in diff["changes"]]
    message = f"硬件商务授权及合同审核政策 v{diff['version']} 已在本范围更新。\n" + "\n".join(lines)
    blockers = []
    if diff.get("same_scope"):
        blockers.append("此版本已在该范围生效，无新增变更。")
    return {"summary": "政策发布包已准备" if not blockers else "当前范围无需发布或没有接收人",
            "pass": not blockers, "role": "policy_director", "blockers": blockers,
            "brief": f"版本 v{diff['version']}，变更 {len(lines)} 项，预计推送给 {len(audience['members'])} 人。",
            "action": "政策发布申请已提交，等待发布负责人确认",
            "version": diff["version"], "scope": audience["scope"], "members": audience["members"],
            "warning": None if audience["members"] else "此次发布没有匹配的站内通知接收人。",
            "title": inputs["title"], "message": message}
