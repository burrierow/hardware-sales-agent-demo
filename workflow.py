import re
from threading import RLock
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

import agents
import codex_runtime
import policy_sources
from domain import DemoError, KINDS
from seed import PROJECTS


class FlowState(TypedDict):
    case_id: int


def advisory_facts(case):
    events = {row["stage"]: row["payload"] for row in case["events"]}
    kind = case["kind"]
    facts = {"case_kind": kind, "status": case["status"], "task_count": len(case["tasks"])}
    if kind == "quote":
        plan, pricing, verdict = (events[name] for name in ("configuration", "pricing", "decision"))
        facts.update(
            quote={key: plan[key] for key in ("total", "listing", "over_budget", "below_floor", "lead_days",
                                             "component_days", "assembly_days", "logistics_days", "late")},
            budget=verdict["budget"], deadline=events["requirement"]["deadline"],
            material_gaps=[{key: row[key] for key in ("code", "needed", "stock", "shortage", "days")}
                           for row in plan["supply"] if row["shortage"]],
            pricing_authorization={"rule": pricing.get("rule"), "source": pricing["source"]},
            pricing_lines=[{key: row.get(key) for key in ("code", "quantity", "list_price", "unit_price",
                                                         "segment", "average_price", "average_sample_count",
                                                         "approval_reason", "deviation_pct", "role")}
                           for row in pricing["lines"]],
        )
    elif kind == "tender":
        audit, config, response = (events[name] for name in ("contract", "configuration", "response"))
        facts.update(
            policy_version=audit["version"], linked_quote=config["linked"], lead_days=config["lead_days"],
            checks=[{key: row[key] for key in ("key", "pass", "result")} for row in audit["checks"]],
            strategy=events["strategy"]["strategy"], certificate_count=len(response["certificates"]),
            unresolved_technical_checks=sum(not item["pass"] for item in response["technical"]),
            missing_material_count=len(response["missing"]),
        )
    else:
        diff, audience = events["diff"], events["audience"]
        facts.update(previous_version=diff["previous"], candidate_version=diff["version"],
                     change_summary=diff["changes"], recipient_count=len(audience["members"]))
    return facts


class Workflow:
    def __init__(self, store, checkpoints):
        self.store = store
        self.checkpoints = checkpoints
        self.lock = RLock()
        self.graph = StateGraph(FlowState)
        self.graph.add_node("review", self._review)
        self.graph.add_node("gate", self._gate)
        self.graph.add_edge(START, "review")
        self.graph.add_edge("review", "gate")
        self.graph.add_edge("gate", END)

    def _review(self, state):
        case_id = state["case_id"]
        store = self.store
        case = store.case(case_id, details=False)
        if case["status"] != "running":
            return {}
        inputs, kind = case["input"], case["kind"]
        active = store.policy(inputs["project"])
        resources = store.resources()
        basis = {"policy_release": active["release"], "resource_hash": store.resource_version()}

        def step(stage, name, fn):
            return store.step(case_id, stage, name, fn)

        pricing = None
        if kind == "quote":
            step("requirement", "需求 Agent", lambda: agents.requirement_agent(inputs, active))
            plan = step("configuration", "配置 Agent", lambda: agents.configuration_agent(inputs, resources))
            pricing = step("pricing", "定价 Agent", lambda: agents.pricing_agent(plan, active))
            verdict = step("decision", "决策 Agent", lambda: {
                **agents.quote_verdict(inputs, plan, pricing), **basis,
                "budget": inputs["budget"], "lead_days": plan["lead_days"],
            })
        elif kind == "tender":
            link, blocker = None, None
            if inputs["quote_id"]:
                try:
                    link = store.quote_link(inputs["project"], inputs["quote_id"])
                except DemoError as error:
                    blocker = str(error)
            plan = link["plan"] if link else None
            estimate = plan["lead_days"] if plan else inputs["estimate"] or 24
            configuration = step("configuration", "配置 Agent", lambda: {
                "summary": "已核对关联报价与交付估算", "linked": bool(link), "blocker": blocker,
                "quote_ref": link["ref"] if link else None, "lead_days": estimate,
                "lines": plan["lines"] if plan else [],
            })
            audit = step("contract", "条款 Agent", lambda: agents.tender_audit(inputs, active, estimate))
            strategy = step("strategy", "策略 Agent", lambda: agents.tender_strategy(inputs, resources))
            answer = step("response", "应答 Agent", lambda: agents.tender_response(inputs, audit, resources, plan))
            verdict = step("decision", "决策 Agent", lambda: {
                **agents.tender_verdict(inputs, audit, strategy, answer, configuration), **basis,
            })
        else:
            with store.connect() as db:
                exact = store.active_release(db, inputs["project"], exact=True)
            exact_version = exact["version"] if exact else None
            candidate = store.policy(version=inputs["version"])
            diff = step("diff", "差异 Agent", lambda: {
                **agents.policy_diff(active, candidate), "same_scope": exact_version == candidate["version"],
            })
            audience = step("audience", "通知 Agent", lambda: agents.audience_agent(inputs, store.recipients(inputs)))
            verdict = step("decision", "决策 Agent", lambda: {
                **agents.policy_verdict(inputs, diff, audience),
                "previous_release": active["release"], "same_scope_version": exact_version,
            })
        store.mark_review(case_id, verdict, pricing)
        return {}

    def _gate(self, state):
        case_id = state["case_id"]
        if self.store.case_status(case_id) in {"pending", "archive_ready", "signed"}:
            interrupt({"case_id": case_id})
            self.store.finalize(case_id)
        return {}

    def _advance(self, case_id):
        with self.lock, SqliteSaver.from_conn_string(str(self.checkpoints)) as saver:
            graph = self.graph.compile(checkpointer=saver)
            config = {"configurable": {"thread_id": str(case_id)}}
            state = graph.get_state(config)
            if not state.values:
                graph.invoke({"case_id": case_id}, config)
                state = graph.get_state(config)
            elif state.next and not state.interrupts:
                graph.invoke(None, config)
                state = graph.get_state(config)
            if self.store.case_status(case_id) == "signed":
                if state.interrupts:
                    graph.invoke(Command(resume=True), config)
                else:
                    self.store.finalize(case_id)

    def recover(self):
        for case_id in self.store.incomplete():
            self._advance(case_id)

    def submit(self, kind, inputs, client_key, member, *, use_codex=False):
        if not isinstance(kind, str) or kind not in KINDS or not isinstance(inputs, dict):
            raise DemoError("请填写有效的工作项类型和表单。")
        required_role = "policy_director" if kind == "policy" else "sales"
        if member["role"] != required_role:
            raise DemoError("当前演示身份不能发起此类申请。", 403)
        if not isinstance(client_key, str) or not client_key.strip() or len(client_key) > 128:
            raise DemoError("提交标识无效。")
        payload = agents.validate(kind, inputs)
        if not self.store.can_read(member, payload["project"]):
            raise DemoError("当前身份无权访问该项目。", 403)
        case_id = self.store.new_case(kind, payload, client_key, member, use_codex)
        self._advance(case_id)
        if use_codex:
            case = self.case(case_id, member)
            self.store.step(case_id, "codex", "Codex 咨询", lambda: {
                "summary": "辅助分析", **codex_runtime.ask("依据演示业务结论给出下一步建议", advisory_facts(case), opted_in=True),
            })
        return self.case(case_id, member)

    def case(self, case_id, member):
        return self.store.case(case_id, member=member)

    def decide(self, case_id, task_id, action, note, member):
        if type(task_id) is not int or task_id < 1 or action not in ("approve", "reject"):
            raise DemoError("请选择有效的审批任务和审批动作。")
        note = agents.text_field({"note": "" if note is None else note}, "note", "审批备注", 800, required=action == "reject")
        self.store.save_decision(case_id, task_id, action, note, member)
        self._advance(case_id)
        return self.case(case_id, member)

    def archive(self, case_id, member):
        self.store.archive(case_id, member)
        return self.case(case_id, member)

    def download(self, case_id, member):
        return self.store.download(case_id, member)

    def inbox(self, member):
        return self.store.inbox(member)

    def mark_read(self, case_id, member):
        self.store.mark_read(member, case_id)
        return self.inbox(member)

    def overview(self, member):
        return self.store.overview(member)

    def ask_policy(self, project, question, member, *, use_codex=False):
        if not isinstance(project, str) or project not in ("", "*", *PROJECTS):
            raise DemoError("请选择有效的项目范围。")
        if not self.store.can_read(member, project):
            raise DemoError("当前身份无权访问该项目。", 403)
        question = agents.text_field({"question": question}, "question", "政策问题", 500)
        active = self.store.policy(project)
        previous = self.store.prior_policy(active)
        historical_pricing = active["rules"]["pricing"]
        rules = {**active["rules"], "pricing": {
            **historical_pricing, "label": agents.QUOTE_APPROVAL_RULE, "value": agents.QUOTE_APPROVAL_SOURCE,
            "reason": "按成交历史确定当前新报价的行审批层级。低于 SKU 授权底线的报价须调整后重拟。",
            "keywords": historical_pricing["keywords"] + " 报价 成交 均价 同组 折扣 溢价 审批 商务总监 销售经理",
        }}
        matches = [key for key, rule in rules.items() if any(word in question for word in rule["keywords"].split())]
        if not matches and any(word in question for word in ("变化", "更新", "区别", "政策", "原因")):
            matches = list(rules)
        answers = [{"label": rules[key]["label"], "value": rules[key]["value"], "reason": rules[key]["reason"],
                    "old": previous["rules"][key]["value"] if previous["version"] != active["version"] else None}
                   for key in matches]
        if "pricing" in matches:
            answers[matches.index("pricing")]["old"] = None
        codex_clauses = [answer.copy() for answer in answers]
        if "payment" in matches:
            terms = set(re.findall(r"(?<![\d.])([1-9]\d{0,3})\s*(?:个\s*)?(自然日|工作日|天|日)", question))
            if len(terms) == 1:
                number, unit = terms.pop()
                days, limit = int(number), active["limits"]["payment_days"]
                if unit == "工作日":
                    conclusion = f"政策按验收后自然日计，上限 {limit} 天。请确认 {days} 个工作日对应的实际期限。"
                else:
                    relation = "超过" if days > limit else "等于" if days == limit else "低于"
                    outcome = "付款账期需调整。" if days > limit else "此项账期符合条款。"
                    conclusion = f"按验收后自然日计，{days} 天{relation}现行上限 {limit} 天，{outcome}"
                answers[matches.index("payment")]["conclusion"] = conclusion
        result = {"version": active["version"], "scope": active["release"]["scope"],
                  "source": active["release"], "answers": answers,
                  "sources": [policy_sources.link(record) for record in
                              policy_sources.search(self.store, member, project, question, grounded=True)],
                  "summary": "已定位有效政策条款" if answers else "未匹配到演示政策条款。"}
        if use_codex:
            result["codex"] = codex_runtime.ask("依据演示政策条款生成解释",
                                               {"version": active["version"], "clauses": codex_clauses,
                                "pricing_authorization": agents.QUOTE_APPROVAL_SOURCE}, opted_in=True)
        return result
