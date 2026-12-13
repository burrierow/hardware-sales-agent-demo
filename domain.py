import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256

from seed import CERTIFICATES, COMPETITORS, COMPONENTS, MEMBERS, POLICIES, PRODUCTS, ROLES, SEGMENTS


KINDS = {"quote": "方案与商务授权", "tender": "投标合同与用印", "policy": "政策贯宣"}
PREFIX = {"quote": "CPQ", "tender": "BID", "policy": "POL"}
STATUS = {"running": "处理中", "blocked": "待修订", "precheck": "预审完成", "archive_ready": "待归档",
          "pending": "待审批", "approved": "已完成", "rejected": "已退回", "signed": "已签待生效"}


class DemoError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def encode(value):
    return json.dumps(value, ensure_ascii=False)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def unpack(row, *columns):
    if row is None:
        return None
    data = dict(row)
    for column in columns:
        data[column] = json.loads(data[column]) if data[column] is not None else None
    if "kind" in data and "id" in data and data["kind"] in PREFIX:
        data["code"] = f"{PREFIX[data['kind']]}-{data['id']:04d}"
    return data


class Store:
    def __init__(self, path):
        self.path = path

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def initialize(self):
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS catalog(
                    code TEXT PRIMARY KEY, name TEXT, category TEXT, type TEXT, list_price INTEGER,
                    stock INTEGER, lead_days INTEGER, batch_capacity INTEGER, floor_pct INTEGER, spec TEXT);
                CREATE TABLE IF NOT EXISTS bom(
                    product TEXT REFERENCES catalog(code), component TEXT REFERENCES catalog(code),
                    quantity INTEGER, PRIMARY KEY(product,component));
                CREATE TABLE IF NOT EXISTS price_history(
                    code TEXT REFERENCES catalog(code), segment TEXT, at TEXT, price INTEGER,
                    PRIMARY KEY(code,segment,at));
                CREATE TABLE IF NOT EXISTS policies(version TEXT PRIMARY KEY, document TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS members(id TEXT PRIMARY KEY,name TEXT,role TEXT,project TEXT);
                CREATE TABLE IF NOT EXISTS certificates(code TEXT PRIMARY KEY,name TEXT,pattern TEXT,expires TEXT);
                CREATE TABLE IF NOT EXISTS competitors(name TEXT PRIMARY KEY,profile TEXT,strategy TEXT);
                CREATE TABLE IF NOT EXISTS cases(
                    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, project TEXT NOT NULL,
                    input TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'running', approval_role TEXT,
                    decision TEXT, note TEXT, final_ref TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    client_key TEXT NOT NULL UNIQUE);
                CREATE TABLE IF NOT EXISTS events(
                    id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id), stage TEXT NOT NULL,
                    agent TEXT NOT NULL, summary TEXT NOT NULL, payload TEXT NOT NULL, at TEXT NOT NULL,
                    UNIQUE(case_id,stage));
                CREATE TABLE IF NOT EXISTS publications(
                    scope TEXT PRIMARY KEY, version TEXT NOT NULL REFERENCES policies(version),
                    case_id INTEGER UNIQUE REFERENCES cases(id), at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS notifications(
                    case_id INTEGER REFERENCES cases(id), member_id TEXT REFERENCES members(id),
                    version TEXT REFERENCES policies(version), title TEXT, body TEXT, at TEXT, read_at TEXT,
                    PRIMARY KEY(case_id,member_id));
                CREATE TABLE IF NOT EXISTS tasks(
                    id INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id), task_key TEXT NOT NULL,
                    role TEXT NOT NULL, label TEXT NOT NULL, line_code TEXT, line_id TEXT,
                    payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', actor TEXT REFERENCES members(id),
                    note TEXT, created_at TEXT NOT NULL, decided_at TEXT, UNIQUE(case_id,task_key));
                CREATE TABLE IF NOT EXISTS snapshots(
                    case_id INTEGER NOT NULL REFERENCES cases(id), kind TEXT NOT NULL, ref TEXT NOT NULL UNIQUE,
                    sha256 TEXT NOT NULL, body BLOB NOT NULL, manifest TEXT NOT NULL, at TEXT NOT NULL,
                    PRIMARY KEY(case_id,kind));
                CREATE TABLE IF NOT EXISTS seals(
                    case_id INTEGER PRIMARY KEY REFERENCES cases(id), ref TEXT NOT NULL UNIQUE,
                    archive_ref TEXT NOT NULL REFERENCES snapshots(ref), sha256 TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending', at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS publication_history(
                    id INTEGER PRIMARY KEY, scope TEXT NOT NULL, version TEXT NOT NULL REFERENCES policies(version),
                    case_id INTEGER UNIQUE REFERENCES cases(id), at TEXT NOT NULL, end_at TEXT, sha256 TEXT NOT NULL);
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(cases)")}
            if "applicant" not in columns:
                db.execute("ALTER TABLE cases ADD COLUMN applicant TEXT REFERENCES members(id)")
            if "use_codex" not in columns:
                db.execute("ALTER TABLE cases ADD COLUMN use_codex INTEGER NOT NULL DEFAULT 0")
            for code, name, category, price, stock, lead, capacity in COMPONENTS:
                db.execute("INSERT OR IGNORE INTO catalog VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (code, name, category, "部件", price, stock, lead, capacity, 92, "可作为整机配套部件"))
            for code, name, category, price, stock, lead, capacity, floor, spec, bom in PRODUCTS:
                db.execute("INSERT OR IGNORE INTO catalog VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (code, name, category, "典配" if bom else "成品/服务", price, stock, lead, capacity, floor, spec))
                db.executemany("INSERT OR IGNORE INTO bom VALUES(?,?,?)", [(code, c, q) for c, q in bom.items()])
            for row in db.execute("SELECT code,list_price FROM catalog").fetchall():
                for segment, percentages in zip(SEGMENTS, [(99, 98, 100), (97, 95, 99), (96, 94, 98)]):
                    for date, rate in zip(("2026-10-23", "2026-11-16", "2026-12-02"), percentages):
                        db.execute("INSERT OR IGNORE INTO price_history VALUES(?,?,?,?)",
                                   (row["code"], segment, date, round(row["list_price"] * rate / 100)))
            db.executemany("INSERT OR IGNORE INTO policies VALUES(?,?)",
                           [(version, encode(document)) for version, document in POLICIES.items()])
            db.executemany("INSERT OR IGNORE INTO members VALUES(?,?,?,?)", MEMBERS)
            db.executemany("INSERT OR IGNORE INTO certificates VALUES(?,?,?,?)", CERTIFICATES)
            db.executemany("INSERT OR IGNORE INTO competitors VALUES(?,?,?)", COMPETITORS)
            db.execute("INSERT OR IGNORE INTO publications VALUES('*','2.0',NULL,?)", (now(),))
            if not db.execute("SELECT 1 FROM publication_history WHERE scope='*'").fetchone():
                db.execute("INSERT INTO publication_history(scope,version,case_id,at,sha256) VALUES('*','2.0',NULL,?,?)",
                           (now(), sha256(canonical(POLICIES["2.0"])).hexdigest()))

    def resources(self):
        with self.connect() as db:
            catalog = [dict(row) for row in db.execute("SELECT * FROM catalog ORDER BY type,code")]
            index = {row["code"]: row for row in catalog}
            for item in catalog:
                item["bom"] = []
                item["history"] = []
            for row in db.execute("SELECT * FROM bom ORDER BY component"):
                index[row["product"]]["bom"].append({"code": row["component"], "quantity": row["quantity"]})
            for row in db.execute("SELECT * FROM price_history ORDER BY at DESC"):
                index[row["code"]]["history"].append(dict(row))
            return {
                "catalog": catalog,
                "certificates": [dict(row) for row in db.execute("SELECT * FROM certificates ORDER BY code")],
                "competitors": [dict(row) for row in db.execute("SELECT * FROM competitors ORDER BY name")],
            }

    def active_release(self, db, project, *, exact=False):
        if exact:
            return db.execute("SELECT * FROM publications WHERE scope=?", (project or "*",)).fetchone()
        return db.execute(
            "SELECT * FROM publications WHERE scope IN (?, '*') ORDER BY scope='*' LIMIT 1",
            (project,),
        ).fetchone()

    def policy(self, project="", version=None):
        with self.connect() as db:
            release = self.active_release(db, project) if version is None else None
            version = release["version"] if release is not None else version
            row = db.execute("SELECT document FROM policies WHERE version=?", (version,)).fetchone()
            if row is None:
                raise DemoError("该政策版本不存在。", 404)
            return {"version": version, **json.loads(row["document"]), "release": dict(release) if release else None}

    def prior_policy(self, active):
        release = active["release"]
        with self.connect() as db:
            history = db.execute(
                """SELECT version FROM publication_history WHERE scope=? AND case_id IS NOT ?
                   ORDER BY id DESC LIMIT 1""",
                (release["scope"], release["case_id"]),
            ).fetchone()
            version = history["version"] if history else ("2.0" if active["version"] != "2.0" else active["version"])
        return self.policy(version=version)

    @staticmethod
    def can_read(member, project):
        return not project or project == "*" or not member["project"] or member["project"] == project

    @classmethod
    def can_read_case(cls, member, case):
        return cls.can_read(member, case["project"]) and (
            case["kind"] != "policy" or member["role"] == "policy_director"
        )

    def authorized_recipients(self, db, inputs):
        roles, project = inputs["audiences"], inputs.get("notify_project", "")
        ids = inputs.get("recipient_ids", [])
        return [dict(row) for row in db.execute("SELECT * FROM members ORDER BY id")
                if self.can_read(row, inputs["project"])
                and (row["id"] in ids or (row["role"] in roles and (not project or row["project"] == project)))]

    def recipients(self, inputs):
        with self.connect() as db:
            return self.authorized_recipients(db, inputs)

    def new_case(self, kind, payload, key, member, use_codex):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT id,kind,input,applicant,use_codex FROM cases WHERE client_key=?", (key,)).fetchone()
            if old:
                if (old["kind"], old["applicant"], bool(old["use_codex"])) != (kind, member["id"], use_codex) or json.loads(old["input"]) != payload:
                    raise DemoError("提交标识已被使用，请重新打开工作项。", 409)
                return old["id"]
            created_at = now()
            case_id = db.execute(
                """INSERT INTO cases(kind,title,project,input,client_key,created_at,updated_at,applicant,use_codex)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (kind, payload["title"], payload["project"], encode(payload), key, created_at, created_at, member["id"], use_codex),
            ).lastrowid
            self.log(db, case_id, "submitted", "业务工作台", "申请已进入工作流", {})
            return case_id

    def log(self, db, case_id, stage, agent, summary, payload):
        db.execute(
            "INSERT OR IGNORE INTO events(case_id,stage,agent,summary,payload,at) VALUES(?,?,?,?,?,?)",
            (case_id, stage, agent, summary, encode(payload), now()),
        )

    def step(self, case_id, stage, agent, calculate):
        with self.connect() as db:
            cached = db.execute("SELECT payload FROM events WHERE case_id=? AND stage=?", (case_id, stage)).fetchone()
        if cached:
            return json.loads(cached["payload"])
        result = calculate()
        with self.connect() as db:
            self.log(db, case_id, stage, agent, result["summary"], result)
            db.execute("UPDATE cases SET updated_at=? WHERE id=?", (now(), case_id))
        return result

    @staticmethod
    def event_payload(db, case_id, stage):
        row = db.execute("SELECT payload FROM events WHERE case_id=? AND stage=?", (case_id, stage)).fetchone()
        return json.loads(row["payload"]) if row else None

    def add_task(self, db, case_id, key, role, label, payload, line_code=None, line_id=None):
        db.execute(
            """INSERT OR IGNORE INTO tasks(case_id,task_key,role,label,line_code,line_id,payload,created_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (case_id, key, role, label, line_code, line_id, encode(payload), now()),
        )

    def mark_review(self, case_id, verdict, pricing=None):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            case = db.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
            if case["status"] != "running":
                return
            role = None
            if not verdict["pass"]:
                status = "blocked"
            elif case["kind"] == "tender":
                status = "archive_ready" if verdict["archive_ready"] else "precheck"
            elif case["kind"] == "quote":
                status, role = "pending", pricing["role"]
                for line in pricing["lines"]:
                    self.add_task(db, case_id, line["id"], line["role"], f"{line['code']} 报价行 {line['id']} 签批",
                                  {**line, "version": pricing["version"], "pricing_rule": pricing.get("rule"),
                                   "pricing_source": pricing["source"], "budget": verdict["budget"],
                                   "lead_days": verdict["lead_days"]}, line["code"], line["id"])
            else:
                status, role = "pending", "policy_director"
                self.add_task(db, case_id, "publish", role, "政策发布审批", verdict)
            db.execute("UPDATE cases SET status=?,approval_role=?,updated_at=? WHERE id=?", (status, role, now(), case_id))
            if status == "pending":
                self.log(db, case_id, "waiting", "人工审批闸门", verdict["action"], {"role": role})

    def assert_quote_link(self, db, project, quote_id, *, current=True):
        quote = db.execute("SELECT * FROM cases WHERE id=?", (quote_id,)).fetchone()
        if not quote or quote["kind"] != "quote" or quote["project"] != project:
            raise DemoError("只能关联同项目的报价。", 409)
        snapshot = db.execute("SELECT * FROM snapshots WHERE case_id=? AND kind='quote'", (quote_id,)).fetchone()
        if quote["status"] != "approved" or not snapshot:
            raise DemoError("关联报价须完成全部设备行审批。", 409)
        pricing = self.event_payload(db, quote_id, "pricing")
        if current and self.active_release(db, project)["version"] != pricing["version"]:
            raise DemoError("关联报价的审批政策已变化，请在当前政策下重拟。", 409)
        basis = self.event_payload(db, quote_id, "decision")
        if current and not self.resources_match(db, basis.get("resource_hash")):
            raise DemoError("目录或货源已变化，请重新计算关联报价。", 409)
        if sha256(snapshot["body"]).hexdigest() != snapshot["sha256"]:
            raise DemoError("关联报价快照校验失败。", 409)
        return quote, snapshot

    def quote_link(self, project, quote_id):
        with self.connect() as db:
            quote, snapshot = self.assert_quote_link(db, project, quote_id)
            return {"id": quote["id"], "ref": quote["final_ref"], "sha256": snapshot["sha256"],
                    "plan": json.loads(snapshot["body"])["configuration"]}

    @staticmethod
    def resource_hash(db, *, legacy=False):
        values = []
        for table in ("catalog", "bom", "price_history", "certificates"):
            where, params = "", ()
            if legacy and table in ("catalog", "price_history"):
                where, params = " WHERE code<>?", ("C-DAC-100-3M",)
            elif legacy and table == "bom":
                where, params = " WHERE product<>? AND component<>?", ("C-DAC-100-3M",) * 2
            values.append([list(row) for row in db.execute(f"SELECT * FROM {table}{where} ORDER BY rowid", params)])
        return sha256(canonical(values)).hexdigest()

    @classmethod
    def resources_match(cls, db, expected):
        if cls.resource_hash(db) == expected:
            return True
        # Decisions made before the DAC was added have no dependency on it.
        return cls.resource_hash(db, legacy=True) == expected

    def resource_version(self):
        with self.connect() as db:
            return self.resource_hash(db)

    def verify_review(self, db, case):
        result = self.event_payload(db, case["id"], "decision")
        if case["kind"] == "policy":
            active = self.active_release(db, case["project"])
            exact = self.active_release(db, case["project"], exact=True)
            if result["previous_release"] != dict(active) or result["same_scope_version"] != (exact["version"] if exact else None):
                raise DemoError("此范围的政策发布依据已变化，请重新提交。", 409)
        else:
            active = self.active_release(db, case["project"])
            if result["policy_release"] != dict(active) or not self.resources_match(db, result["resource_hash"]):
                raise DemoError("适用政策、目录或证据已变化，请重新提交。", 409)
            if case["kind"] == "tender":
                inputs = json.loads(case["input"])
                self.assert_quote_link(db, case["project"], inputs["quote_id"])
                evidence = self.event_payload(db, case["id"], "response")
                if any(row["expires"] < now()[:10] for row in evidence["certificates"]):
                    raise DemoError("投标证书有效期已变化，请重新提交。", 409)
        return result

    def archive(self, case_id, member):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            case = self.get_case_row(db, case_id)
            if not self.can_read_case(member, case):
                raise DemoError("当前身份无权访问该工作项。", 403)
            if case["kind"] != "tender":
                raise DemoError("仅投标工作项可定稿归档。", 409)
            if not self.can_read(member, case["project"]) or member["role"] != "sales":
                raise DemoError("当前身份没有定稿归档权限。", 403)
            if db.execute("SELECT 1 FROM snapshots WHERE case_id=? AND kind='tender'", (case_id,)).fetchone():
                return
            if case["status"] != "archive_ready":
                raise DemoError("需通过配置、条款与证据审查并关联同项目已批报价，方可归档。", 409)
            result = self.verify_review(db, case)
            if not result["archive_ready"]:
                raise DemoError("材料校验尚未通过。", 409)
            inputs = json.loads(case["input"])
            quote, snapshot = self.assert_quote_link(db, case["project"], inputs["quote_id"])
            plan = json.loads(snapshot["body"])["configuration"]
            response = self.event_payload(db, case_id, "response")
            audit = self.event_payload(db, case_id, "contract")
            ref = f"ARC-{case_id:04d}"
            packet = {
                "archive_ref": ref, "title": case["title"], "project": case["project"], "quote_id": quote["id"],
                "quote_ref": quote["final_ref"], "quote_sha256": snapshot["sha256"],
                "materials": {
                    "招标与合同正文": inputs["contract"],
                    "设备配置与报价": [{key: line[key] for key in ("code", "name", "spec", "quantity", "unit_price", "total")} for line in plan["lines"]],
                    "商务条款应答": [{"label": row["label"], "evidence": row["evidence"], "pass": row["pass"]} for row in audit["checks"]],
                    "技术条款应答": response["technical"],
                    "资质证明样件": [{key: row[key] for key in ("code", "name", "expires", "sample")} for row in response["certificates"]],
                    "商务偏离表": response["deviations"] or "无商务偏离",
                },
            }
            body = canonical(packet)
            digest = sha256(body).hexdigest()
            at = now()
            manifest = list(packet["materials"])
            db.execute("INSERT INTO snapshots VALUES(?,?,?,?,?,?,?)",
                       (case_id, "tender", ref, digest, body, encode({"manifest": manifest, "quote_id": quote["id"]}), at))
            self.log(db, case_id, "archived", "定稿归档", "定稿标书已归档并锁定内容哈希",
                     {"ref": ref, "sha256": digest, "manifest": manifest, "quote_id": quote["id"]})
            seal = {"ref": f"SR-{case_id:04d}", "archive_ref": ref, "sha256": digest, "at": at}
            db.execute("INSERT INTO seals(case_id,ref,archive_ref,sha256,at) VALUES(?,?,?,?,?)",
                       (case_id, seal["ref"], ref, digest, at))
            self.add_task(db, case_id, "seal", "seal_officer", "已归档投标包用印审批", seal)
            self.log(db, case_id, "seal_requested", "用印 Agent", "已为归档包自动创建用印申请", seal)
            db.execute("UPDATE cases SET status='pending',approval_role='seal_officer',updated_at=? WHERE id=?", (at, case_id))

    def save_decision(self, case_id, task_id, action, note, member):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            case = self.get_case_row(db, case_id)
            if not self.can_read_case(member, case):
                raise DemoError("当前身份无权访问该工作项。", 403)
            task = db.execute("SELECT * FROM tasks WHERE case_id=? AND id=?", (case_id, task_id)).fetchone()
            if not task:
                raise DemoError("找不到该审批任务。", 404)
            if (not self.can_read(member, case["project"]) or member["role"] != task["role"]
                    or member["id"] == case["applicant"]):
                raise DemoError("当前身份没有此项签批权限。", 403)
            status = "approved" if action == "approve" else "rejected"
            if task["status"] != "pending":
                if task["status"] == status and task["actor"] == member["id"]:
                    return
                raise DemoError("该任务已有决定或因整单退回而关闭。", 409)
            if case["status"] != "pending":
                raise DemoError("当前工作项不能签批。", 409)
            if action == "approve":
                self.verify_review(db, case)
            if case["kind"] == "tender":
                seal = db.execute("""SELECT s.sha256,s.archive_ref,a.body FROM seals s JOIN snapshots a ON a.ref=s.archive_ref
                                     WHERE s.case_id=? AND a.kind='tender' AND a.sha256=s.sha256""", (case_id,)).fetchone()
                if not seal or sha256(seal["body"]).hexdigest() != seal["sha256"]:
                    raise DemoError("用印申请所绑定的归档包无法校验。", 409)
            at = now()
            db.execute("UPDATE tasks SET status=?,actor=?,note=?,decided_at=? WHERE id=?",
                       (status, member["id"], note, at, task_id))
            self.log(db, case_id, f"task_{task_id}", ROLES[member["role"]], f"{task['label']}：{'通过' if action == 'approve' else '退回'}",
                     {"task_id": task_id, "line_code": task["line_code"], "action": action, "note": note, "actor": member["id"]})
            pending = db.execute("SELECT 1 FROM tasks WHERE case_id=? AND status='pending'", (case_id,)).fetchone()
            if action == "reject":
                db.execute("UPDATE tasks SET status='cancelled' WHERE case_id=? AND status='pending'", (case_id,))
            if action == "reject" or not pending:
                db.execute("UPDATE cases SET status='signed',decision=?,note=?,updated_at=? WHERE id=?",
                           (action, note, at, case_id))
            else:
                db.execute("UPDATE cases SET updated_at=? WHERE id=?", (at, case_id))

    def finalize(self, case_id):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            case = self.get_case_row(db, case_id)
            if case["status"] != "signed":
                return
            action = case["decision"]
            status = "approved" if action == "approve" else "rejected"
            reference = None
            summary = "流程已退回，审批意见已保留"
            if status == "approved":
                try:
                    result = self.verify_review(db, case)
                except DemoError as exc:
                    db.execute("UPDATE cases SET status='blocked',note=?,updated_at=? WHERE id=?", (str(exc), now(), case_id))
                    self.log(db, case_id, "stale", "生效复核", str(exc), {})
                    return
                if case["kind"] == "policy":
                    reference, summary = self.publish(db, case, result)
                elif case["kind"] == "tender":
                    reference = f"SEAL-{case_id:04d}"
                    summary = "用印审批通过，已生成模拟用印登记"
                else:
                    reference = f"AUTH-{case_id:04d}"
                    summary = "全部报价行已通过，商务授权及冻结配置已登记"
                    self.freeze_quote(db, case, reference)
            if case["kind"] == "tender":
                db.execute("UPDATE seals SET status=? WHERE case_id=?", (status, case_id))
            db.execute("UPDATE cases SET status=?,final_ref=?,updated_at=? WHERE id=?", (status, reference, now(), case_id))
            self.log(db, case_id, "completed", "结果登记 Agent", summary, {"reference": reference})

    def freeze_quote(self, db, case, reference):
        case_id = case["id"]
        document = {"ref": reference, "case_id": case_id, "project": case["project"], "title": case["title"],
                    "configuration": self.event_payload(db, case_id, "configuration"),
                    "pricing": self.event_payload(db, case_id, "pricing"),
                    "decisions": [dict(row) for row in db.execute(
                        "SELECT line_id,line_code,role,status,actor,note,decided_at FROM tasks WHERE case_id=? ORDER BY id", (case_id,)
                    )]}
        body = canonical(document)
        db.execute("INSERT INTO snapshots VALUES(?,?,?,?,?,?,?)",
                   (case_id, "quote", reference, sha256(body).hexdigest(), body, encode({}), now()))

    def publish(self, db, case, result):
        case_id = case["id"]
        version, scope = result["version"], result["scope"] or "*"
        inputs = json.loads(case["input"])
        at = now()
        db.execute("UPDATE publication_history SET end_at=? WHERE scope=? AND end_at IS NULL", (at, scope))
        db.execute("INSERT INTO publication_history(scope,version,case_id,at,sha256) VALUES(?,?,?,?,?)",
                   (scope, version, case_id, at, sha256(canonical(POLICIES[version])).hexdigest()))
        db.execute("""INSERT INTO publications VALUES(?,?,?,?)
                      ON CONFLICT(scope) DO UPDATE SET version=excluded.version,case_id=excluded.case_id,at=excluded.at""",
                   (scope, version, case_id, at))
        members = self.authorized_recipients(db, inputs)
        for member in members:
            db.execute("INSERT OR IGNORE INTO notifications VALUES(?,?,?,?,?,?,NULL)",
                       (case_id, member["id"], version, result["title"], result["message"], at))
        return f"PUB-{case_id:04d}", f"政策 v{version} 已生效，向 {len(members)} 位获权成员投递站内通知"

    @staticmethod
    def get_case_row(db, case_id):
        row = db.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
        if row is None:
            raise DemoError("找不到该工作项。", 404)
        return row

    def case(self, case_id, details=True, member=None):
        with self.connect() as db:
            case = unpack(self.get_case_row(db, case_id), "input")
            if member is not None and not self.can_read_case(member, case):
                raise DemoError("当前身份无权访问该工作项。", 403)
            case["archive"] = case["seal"] = case["quote_snapshot"] = None
            for row in db.execute("SELECT kind,ref,sha256,manifest,at FROM snapshots WHERE case_id=?", (case_id,)):
                key = "archive" if row["kind"] == "tender" else "quote_snapshot"
                case[key] = {"ref": row["ref"], "sha256": row["sha256"], "at": row["at"],
                             "filename": row["ref"] + ".json", **json.loads(row["manifest"])}
            seal = db.execute("SELECT * FROM seals WHERE case_id=?", (case_id,)).fetchone()
            if seal:
                case["seal"] = dict(seal)
            if details:
                case["events"] = [unpack(row, "payload") for row in db.execute(
                    "SELECT stage,agent,summary,payload,at FROM events WHERE case_id=? ORDER BY id", (case_id,),
                )]
                case["tasks"] = [self.format_task(row, member) for row in db.execute(
                    """SELECT t.*,c.kind,c.title,c.project,c.applicant,c.status AS case_status FROM tasks t
                       JOIN cases c ON c.id=t.case_id WHERE t.case_id=? ORDER BY t.id""", (case_id,),
                )]
            return case

    @staticmethod
    def format_task(row, member):
        task = unpack(row, "payload")
        task["can_decide"] = bool(member and task["status"] == "pending" and task["case_status"] == "pending"
                                  and task["role"] == member["role"] and task["applicant"] != member["id"])
        return task

    def case_status(self, case_id):
        with self.connect() as db:
            return self.get_case_row(db, case_id)["status"]

    def incomplete(self):
        with self.connect() as db:
            return [row["id"] for row in db.execute(
                "SELECT id FROM cases WHERE status IN ('running','pending','archive_ready','signed') ORDER BY id"
            )]

    def overview(self, member):
        with self.connect() as db:
            all_cases = [unpack(row) for row in db.execute("""
                SELECT id,kind,title,project,status,approval_role,updated_at,final_ref
                FROM cases ORDER BY id DESC""") if self.can_read_case(member, row)]
            counts = {status: sum(row["status"] == status for row in all_cases) for status in STATUS}
            counts["total"] = len(all_cases)
            releases = [dict(row) for row in db.execute("SELECT * FROM publications ORDER BY scope")
                        if self.can_read(member, row["scope"])]
            return {"cases": all_cases[:100], "counts": counts, "releases": releases,
                    "members": [dict(row) for row in db.execute("SELECT * FROM members ORDER BY id")]}

    def inbox(self, member):
        with self.connect() as db:
            notifications = [dict(row) for row in db.execute(
                """SELECT n.*,c.project, '#policy/source/release-' || p.id AS source_href
                   FROM notifications n JOIN cases c ON c.id=n.case_id
                   LEFT JOIN publication_history p ON p.case_id=n.case_id
                   WHERE n.member_id=? ORDER BY n.at DESC,n.case_id DESC""", (member["id"],),
            ) if self.can_read(member, row["project"])]
            tasks = [self.format_task(row, member) for row in db.execute(
                """SELECT t.*,c.kind,c.title,c.project,c.applicant,c.status AS case_status FROM tasks t
                   JOIN cases c ON c.id=t.case_id WHERE t.role=? AND t.status='pending' ORDER BY t.id DESC""",
                (member["role"],),
            ) if self.can_read_case(member, row)]
            return {"member": member, "notifications": notifications, "tasks": tasks}

    def mark_read(self, member, case_id):
        with self.connect() as db:
            case = self.get_case_row(db, case_id)
            if not self.can_read(member, case["project"]):
                raise DemoError("当前身份无权阅读该通知。", 403)
            changed = db.execute("UPDATE notifications SET read_at=COALESCE(read_at,?) WHERE member_id=? AND case_id=?",
                                 (now(), member["id"], case_id))
            if not changed.rowcount:
                raise DemoError("当前身份没有该通知。", 404)

    def download(self, case_id, member):
        with self.connect() as db:
            case = self.get_case_row(db, case_id)
            if not self.can_read_case(member, case):
                raise DemoError("当前身份无权访问该材料。", 403)
            row = db.execute("SELECT ref,body,sha256 FROM snapshots WHERE case_id=?", (case_id,)).fetchone()
            if row is None:
                raise DemoError("暂无可下载的冻结材料。", 404)
            if sha256(row["body"]).hexdigest() != row["sha256"]:
                raise DemoError("存档校验失败。", 409)
            return row["body"], row["ref"] + ".json"
