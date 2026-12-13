"""Member-scoped conversation and configuration draft records."""

import json
from datetime import datetime, timezone

from domain import DemoError, encode


def _timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class ConversationStore:
    def __init__(self, store):
        self.store = store
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY,
                    owner TEXT NOT NULL REFERENCES members(id),
                    title TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS conversations_by_owner
                    ON conversations(owner,updated_at DESC);
                CREATE TABLE IF NOT EXISTS configuration_drafts (
                    id INTEGER PRIMARY KEY,
                    owner TEXT NOT NULL REFERENCES members(id),
                    project TEXT NOT NULL,
                    conversation_id INTEGER REFERENCES conversations(id),
                    solution TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS conversation_turns (
                    conversation_id INTEGER NOT NULL REFERENCES conversations(id),
                    revision INTEGER NOT NULL,
                    question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    PRIMARY KEY (conversation_id,revision)
                );
            """)

    def list(self, member):
        with self.store.connect() as db:
            return [dict(row) for row in db.execute(
                """SELECT id,title,updated_at FROM conversations
                   WHERE owner=? ORDER BY updated_at DESC,id DESC""",
                (member["id"],),
            )]

    def create(self, member):
        title, updated = "新对话", _timestamp()
        with self.store.connect() as db:
            row_id = db.execute(
                "INSERT INTO conversations(owner,title,updated_at) VALUES(?,?,?)",
                (member["id"], title, updated),
            ).lastrowid
        return {"id": row_id, "title": title, "updated_at": updated, "messages": []}

    @staticmethod
    def _conversation(db, chat_id, member):
        if type(chat_id) is not int or not 0 < chat_id < 2**63:
            raise DemoError("对话编号无效。")
        row = db.execute(
            "SELECT * FROM conversations WHERE id=? AND owner=?", (chat_id, member["id"]),
        ).fetchone()
        if not row:
            raise DemoError("找不到该对话。", 404)
        return row

    @staticmethod
    def _messages(rows):
        messages = []
        for row in rows:
            answer = json.loads(row["answer"])
            messages.append({"role": "user", "content": row["question"]})
            messages.append({
                "role": "assistant", "content": answer["text"], "links": answer["links"],
                "engine": answer.get("engine", "codex"),
                **({"solution": answer["solution"]} if answer.get("solution") else {}),
            })
        return messages

    def get(self, chat_id, member):
        with self.store.connect() as db:
            row = self._conversation(db, chat_id, member)
            turns = db.execute(
                "SELECT question,answer FROM conversation_turns WHERE conversation_id=? ORDER BY revision",
                (chat_id,),
            )
            return {**{key: row[key] for key in ("id", "title", "updated_at")}, "messages": self._messages(turns)}

    def context(self, chat_id, member):
        with self.store.connect() as db:
            db.execute("BEGIN")
            row = self._conversation(db, chat_id, member)
            recent = db.execute(
                """SELECT question,answer FROM conversation_turns
                   WHERE conversation_id=? ORDER BY revision DESC LIMIT 3""",
                (chat_id,),
            ).fetchall()
            snapshot = db.execute(
                """SELECT solution FROM configuration_drafts WHERE conversation_id=?
                   ORDER BY id DESC LIMIT 1""",
                (chat_id,),
            ).fetchone()
            verified = json.loads(snapshot["solution"]) if snapshot else None
            return row["revision"], self._messages(reversed(recent)), verified

    def complete(self, member, question, result, chat_id=None, revision=None):
        if result["status"] != "ok" or result["engine"] not in ("codex", "workbuddy"):
            return result
        reply = dict(result)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._conversation(db, chat_id, member) if chat_id is not None else None
            if row and row["revision"] != revision:
                raise DemoError("这条对话已有更新，请重新打开后继续。", 409)
            updated = _timestamp()
            solution = reply.get("solution")
            if solution:
                project = solution["project"]
                if not project or not self.store.can_read(member, project):
                    raise DemoError("当前身份无权保存该项目的配置。", 403)
                draft_id = db.execute(
                    """INSERT INTO configuration_drafts(owner,project,conversation_id,solution,created_at)
                       VALUES(?,?,?,?,?)""",
                    (member["id"], project, chat_id, encode(solution), updated),
                ).lastrowid
                href = f"#quote/draft/{draft_id}"
                reply["solution"] = {**solution, "id": draft_id, "href": href, "conversation_id": chat_id}
                reply["links"] = [
                    {"title": "打开配置方案", "href": href},
                    *(link for link in reply["links"] if link["href"] != "#quote"),
                ]
            if row:
                title = row["title"] if revision else " ".join(question.split())[:42]
                revision += 1
                db.execute(
                    "INSERT INTO conversation_turns VALUES(?,?,?,?)", (chat_id, revision, question, encode(reply)),
                )
                db.execute(
                    "UPDATE conversations SET title=?,updated_at=?,revision=? WHERE id=?",
                    (title, updated, revision, chat_id),
                )
        return reply

    @staticmethod
    def submission_key(draft_id):
        return f"configuration-draft:{draft_id}"

    def draft(self, draft_id, member):
        if type(draft_id) is not int or not 0 < draft_id < 2**63:
            raise DemoError("配置草稿编号无效。")
        with self.store.connect() as db:
            row = db.execute(
                "SELECT * FROM configuration_drafts WHERE id=? AND owner=?", (draft_id, member["id"]),
            ).fetchone()
            if not row or not self.store.can_read(member, row["project"]):
                raise DemoError("找不到该配置草稿。", 404)
            case = db.execute(
                "SELECT id FROM cases WHERE kind='quote' AND client_key=?", (self.submission_key(draft_id),),
            ).fetchone()
            return {
                **json.loads(row["solution"]), "id": draft_id, "href": f"#quote/draft/{draft_id}",
                "conversation_id": row["conversation_id"], "submitted_case_id": case["id"] if case else None,
            }
