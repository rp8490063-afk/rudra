import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from time import time

from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

from .config import APP_ENV, MONGODB_DATABASE, MONGODB_URI

DATABASE_PATH = Path(__file__).resolve().parent.parent / "chat.db"
_mongo_client: MongoClient | None = None
_mongo_database = None


@contextmanager
def get_connection():
    if MONGODB_URI:
        raise RuntimeError("SQLite connections are disabled while MongoDB is configured.")
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    try:
        yield connection
    except Exception:
        connection.rollback()
        raise
    else:
        connection.commit()
    finally:
        connection.close()


def init_database():
    if MONGODB_URI:
        _init_mongodb()
        return

    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS subscriptions (
                device_id TEXT PRIMARY KEY,
                plan TEXT NOT NULL DEFAULT 'free',
                cycle TEXT NOT NULL DEFAULT 'monthly',
                active INTEGER NOT NULL DEFAULT 0,
                expires_at TEXT,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                trust_version INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id)
            )
            """
        )
        conversation_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(conversations)")
        }
        if "owner_id" not in conversation_columns:
            connection.execute(
                "ALTER TABLE conversations ADD COLUMN owner_id TEXT NOT NULL DEFAULT ''"
            )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_conversations_owner ON conversations(owner_id, id DESC)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS rate_limit_hits (
                bucket TEXT NOT NULL,
                occurred_at REAL NOT NULL
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_rate_limit_bucket_time ON rate_limit_hits(bucket, occurred_at)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        subscription_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(subscriptions)")
        }
        if "trust_version" not in subscription_columns:
            connection.execute(
                "ALTER TABLE subscriptions ADD COLUMN trust_version INTEGER NOT NULL DEFAULT 0"
            )
        connection.execute(
            "UPDATE subscriptions SET active = 0, trust_version = 1 WHERE trust_version = 0"
        )


def _init_mongodb():
    global _mongo_client, _mongo_database

    client = MongoClient(
        MONGODB_URI,
        appname="RUDE-AI",
        connectTimeoutMS=10000,
        serverSelectionTimeoutMS=10000,
        tls=APP_ENV == "production",
    )
    try:
        client.admin.command("ping")
    except PyMongoError as error:
        client.close()
        raise RuntimeError(
            "MongoDB connection failed. Check MONGODB_URI and database network access."
        ) from error

    _mongo_client = client
    _mongo_database = client[MONGODB_DATABASE]
    _mongo_database.conversations.create_index(
        [("owner_id", ASCENDING), ("_id", DESCENDING)]
    )
    _mongo_database.messages.create_index(
        [("conversation_id", ASCENDING), ("_id", ASCENDING)]
    )
    _mongo_database.rate_limit_hits.create_index(
        "expires_at",
        expireAfterSeconds=0,
    )


def _mongo_collection(name: str):
    if _mongo_database is None:
        raise RuntimeError("MongoDB has not been initialized.")
    return _mongo_database[name]


def _next_id(name: str) -> int:
    counters = _mongo_collection("counters")
    try:
        result = counters.find_one_and_update(
            {"_id": name},
            {"$inc": {"sequence": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
    except DuplicateKeyError:
        result = counters.find_one_and_update(
            {"_id": name},
            {"$inc": {"sequence": 1}},
            return_document=ReturnDocument.AFTER,
        )
    return result["sequence"]


def get_subscription_record(principal_id: str):
    if MONGODB_URI:
        record = _mongo_collection("subscriptions").find_one(
            {"_id": principal_id},
            {"_id": 0, "plan": 1, "cycle": 1, "active": 1, "expires_at": 1},
        )
        if record and isinstance(record.get("expires_at"), datetime):
            record["expires_at"] = record["expires_at"].isoformat()
        return record
    with get_connection() as connection:
        row = connection.execute(
            "SELECT plan, cycle, active, expires_at FROM subscriptions WHERE device_id = ?",
            (principal_id,),
        ).fetchone()
    return dict(row) if row else None


def is_rate_limited(buckets: list[tuple[str, int]], window_seconds: int) -> bool:
    if MONGODB_URI:
        now = time()
        cutoff = now - window_seconds
        expires_at = datetime.fromtimestamp(
            now + (window_seconds * 2),
            tz=timezone.utc,
        )
        limited = False
        collection = _mongo_collection("rate_limit_hits")
        for bucket, limit in buckets:
            update_pipeline = [
                {
                    "$set": {
                        "hits": {
                            "$filter": {
                                "input": {"$ifNull": ["$hits", []]},
                                "as": "hit",
                                "cond": {"$gt": ["$$hit", cutoff]},
                            }
                        }
                    },
                },
                {
                    "$set": {
                        "hits": {
                            "$cond": [
                                {"$lt": [{"$size": "$hits"}, limit + 1]},
                                {"$concatArrays": ["$hits", [now]]},
                                "$hits",
                            ]
                        },
                        "expires_at": expires_at,
                    }
                },
            ]
            try:
                document = collection.find_one_and_update(
                    {"_id": bucket},
                    update_pipeline,
                    upsert=True,
                    return_document=ReturnDocument.AFTER,
                )
            except DuplicateKeyError:
                document = collection.find_one_and_update(
                    {"_id": bucket},
                    update_pipeline,
                    return_document=ReturnDocument.AFTER,
                )
            limited = limited or len(document["hits"]) > limit
        return limited

    now = time()
    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "DELETE FROM rate_limit_hits WHERE occurred_at <= ?",
            (now - window_seconds,),
        )
        for bucket, limit in buckets:
            count = connection.execute(
                "SELECT COUNT(*) FROM rate_limit_hits WHERE bucket = ?",
                (bucket,),
            ).fetchone()[0]
            if count >= limit:
                return True
        connection.executemany(
            "INSERT INTO rate_limit_hits (bucket, occurred_at) VALUES (?, ?)",
            [(bucket, now) for bucket, _ in buckets],
        )
    return False


def get_setting(setting_key: str) -> str | None:
    if MONGODB_URI:
        setting = _mongo_collection("app_settings").find_one(
            {"_id": setting_key},
            {"_id": 0, "setting_value": 1},
        )
        return setting["setting_value"] if setting else None
    with get_connection() as connection:
        row = connection.execute(
            "SELECT setting_value FROM app_settings WHERE setting_key = ?",
            (setting_key,),
        ).fetchone()
    return row["setting_value"] if row else None


def save_setting(setting_key: str, setting_value: str) -> None:
    if MONGODB_URI:
        _mongo_collection("app_settings").update_one(
            {"_id": setting_key},
            {
                "$set": {
                    "setting_value": setting_value,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
            upsert=True,
        )
        return
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO app_settings (setting_key, setting_value)
            VALUES (?, ?)
            ON CONFLICT(setting_key) DO UPDATE SET
                setting_value=excluded.setting_value,
                updated_at=CURRENT_TIMESTAMP
            """,
            (setting_key, setting_value),
        )


def list_conversations(owner_id: str) -> list[dict]:
    if MONGODB_URI:
        rows = _mongo_collection("conversations").find(
            {"owner_id": owner_id},
            {"title": 1, "created_at": 1},
        ).sort("_id", DESCENDING)
        return [
            {"id": row["_id"], "title": row["title"], "created_at": row["created_at"]}
            for row in rows
        ]
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT id, title, created_at FROM conversations
            WHERE owner_id = ?
            ORDER BY id DESC
            """,
            (owner_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_conversation_messages(conversation_id: int, owner_id: str) -> list[dict] | None:
    if MONGODB_URI:
        conversation = _mongo_collection("conversations").find_one(
            {"_id": conversation_id, "owner_id": owner_id},
            {"_id": 1},
        )
        if not conversation:
            return None
        messages = _mongo_collection("messages").find(
            {"conversation_id": conversation_id},
            {"_id": 0, "role": 1, "content": 1, "created_at": 1},
        ).sort("_id", ASCENDING)
        return list(messages)

    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT role, content, created_at
            FROM messages
            WHERE conversation_id = ? AND EXISTS (
                SELECT 1 FROM conversations
                WHERE conversations.id = messages.conversation_id AND owner_id = ?
            )
            ORDER BY id ASC
            """,
            (conversation_id, owner_id),
        ).fetchall()
        exists = connection.execute(
            "SELECT 1 FROM conversations WHERE id = ? AND owner_id = ?",
            (conversation_id, owner_id),
        ).fetchone()
    return [dict(row) for row in rows] if exists else None


def delete_conversation(conversation_id: int, owner_id: str) -> bool:
    if MONGODB_URI:
        conversations = _mongo_collection("conversations")
        with _mongo_client.start_session() as session:
            with session.start_transaction():
                if not conversations.find_one(
                    {"_id": conversation_id, "owner_id": owner_id},
                    {"_id": 1},
                    session=session,
                ):
                    return False
                _mongo_collection("messages").delete_many(
                    {"conversation_id": conversation_id},
                    session=session,
                )
                conversations.delete_one(
                    {"_id": conversation_id, "owner_id": owner_id},
                    session=session,
                )
        return True
    with get_connection() as connection:
        owned = connection.execute(
            "SELECT 1 FROM conversations WHERE id = ? AND owner_id = ?",
            (conversation_id, owner_id),
        ).fetchone()
        if not owned:
            return False
        connection.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
        connection.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
    return True


def prepare_chat(
    owner_id: str,
    conversation_id: int | None,
    message: str,
) -> tuple[int | None, list[dict]]:
    if MONGODB_URI:
        conversations = _mongo_collection("conversations")
        if conversation_id is None:
            conversation_id = _next_id("conversations")
            conversations.insert_one(
                {
                    "_id": conversation_id,
                    "owner_id": owner_id,
                    "title": message[:40] + ("..." if len(message) > 40 else ""),
                    "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                }
            )
        elif not conversations.find_one(
            {"_id": conversation_id, "owner_id": owner_id},
            {"_id": 1},
        ):
            return None, []

        _mongo_collection("messages").insert_one(
            {
                "_id": _next_id("messages"),
                "conversation_id": conversation_id,
                "role": "user",
                "content": message,
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
        )
        history = list(
            _mongo_collection("messages")
            .find(
                {"conversation_id": conversation_id},
                {"role": 1, "content": 1},
            )
            .sort("_id", DESCENDING)
            .limit(20)
        )
        return conversation_id, history

    with get_connection() as connection:
        if conversation_id is not None:
            conversation = connection.execute(
                "SELECT id FROM conversations WHERE id = ? AND owner_id = ?",
                (conversation_id, owner_id),
            ).fetchone()
            if not conversation:
                return None, []
        else:
            title = message[:40] + ("..." if len(message) > 40 else "")
            cursor = connection.execute(
                "INSERT INTO conversations (title, owner_id) VALUES (?, ?)",
                (title, owner_id),
            )
            conversation_id = cursor.lastrowid

        connection.execute(
            "INSERT INTO messages (conversation_id, role, content) VALUES (?, 'user', ?)",
            (conversation_id, message),
        )
        history = connection.execute(
            """
            SELECT role, content FROM messages
            WHERE conversation_id = ?
            ORDER BY id DESC LIMIT 20
            """,
            (conversation_id,),
        ).fetchall()
    return conversation_id, history


def add_message(conversation_id: int, role: str, content: str) -> None:
    if MONGODB_URI:
        _mongo_collection("messages").insert_one(
            {
                "_id": _next_id("messages"),
                "conversation_id": conversation_id,
                "role": role,
                "content": content,
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
        )
        return
    with get_connection() as connection:
        connection.execute(
            "INSERT INTO messages (conversation_id, role, content) VALUES (?, ?, ?)",
            (conversation_id, role, content),
        )


def check_database_health() -> None:
    if MONGODB_URI:
        _mongo_client.admin.command("ping")
        return
    with get_connection() as connection:
        connection.execute("SELECT 1").fetchone()
