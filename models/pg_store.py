"""Postgres (Neon) JSONB document-collection adapter compatible with Kizora's MongoDB API."""

import copy
import json
import threading
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId


def _encode_value(val: Any) -> Any:
    if isinstance(val, datetime):
        if val.tzinfo is None:
            val = val.replace(tzinfo=timezone.utc)
        return {"__dt__": val.isoformat()}
    if isinstance(val, ObjectId):
        return str(val)
    if isinstance(val, dict):
        return {k: _encode_value(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_encode_value(v) for v in val]
    return val


def _decode_value(val: Any) -> Any:
    if isinstance(val, dict):
        if len(val) == 1 and "__dt__" in val:
            try:
                return datetime.fromisoformat(val["__dt__"])
            except Exception:
                return val["__dt__"]
        return {k: _decode_value(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_decode_value(v) for v in val]
    return val


class _PgInsertResult:
    def __init__(self, inserted_id):
        self.inserted_id = inserted_id


class _PgDeleteResult:
    def __init__(self, deleted_count: int):
        self.deleted_count = deleted_count


class _PgCursor(list):
    def sort(self, key_or_list, direction: int = 1):
        if isinstance(key_or_list, list):
            field, direction = key_or_list[0]
        else:
            field = key_or_list
        items = list(self)
        items.sort(key=lambda x: str(x.get(field, "")), reverse=(direction < 0))
        return _PgCursor(items)

    def limit(self, n: int):
        if n and n > 0:
            return _PgCursor(self[:n])
        return self


def _match_doc(doc: dict, query: dict) -> bool:
    if not query:
        return True
    for k, expected in query.items():
        actual = doc.get(k)
        if k == "_id":
            actual_str = str(actual) if actual is not None else ""
            if isinstance(expected, dict):
                pass
            elif actual_str != str(expected):
                return False
            continue
        if isinstance(expected, dict):
            if "$exists" in expected:
                exists = k in doc and doc[k] is not None
                if exists != bool(expected["$exists"]):
                    return False
            if "$ne" in expected and actual == expected["$ne"]:
                return False
            if "$lte" in expected:
                if actual is None or str(actual) > str(expected["$lte"]):
                    return False
            if "$gte" in expected:
                if actual is None or str(actual) < str(expected["$gte"]):
                    return False
        else:
            if actual != expected:
                return False
    return True


def _apply_update(target: dict, update: dict) -> dict:
    if "$set" in update:
        for k, v in update["$set"].items():
            if "." in k:
                top, sub = k.split(".", 1)
                target.setdefault(top, {})
                if isinstance(target[top], dict):
                    target[top][sub] = copy.deepcopy(v)
            else:
                target[k] = copy.deepcopy(v)
    if "$inc" in update:
        for k, v in update["$inc"].items():
            if "." in k:
                top, sub = k.split(".", 1)
                target.setdefault(top, {})
                if isinstance(target[top], dict):
                    target[top][sub] = int(target[top].get(sub, 0) or 0) + int(v)
            else:
                target[k] = int(target.get(k, 0) or 0) + int(v)
    if "$push" in update:
        for k, spec in update["$push"].items():
            if "." in k:
                top, sub = k.split(".", 1)
                parent = target.setdefault(top, {})
                if not isinstance(parent, dict):
                    parent = {}
                    target[top] = parent
                container, field_key = parent, sub
            else:
                container, field_key = target, k

            arr = container.setdefault(field_key, [])
            if not isinstance(arr, list):
                arr = []
                container[field_key] = arr
            if isinstance(spec, dict) and "$each" in spec:
                arr.extend(copy.deepcopy(spec["$each"]))
                sl = spec.get("$slice")
                if isinstance(sl, int) and sl < 0:
                    container[field_key] = arr[sl:]
            else:
                arr.append(copy.deepcopy(spec))
    return target


class PgCollection:
    def __init__(self, db: "PgDatabase", name: str):
        self._db = db
        self._name = name

    def _simple_contains_filter(self, query: dict) -> dict | None:
        """Build a JSONB @> containment filter for simple equality fields."""
        if not query:
            return None
        simple = {}
        for k, v in query.items():
            if k == "_id" or isinstance(v, dict):
                continue
            simple[k] = _encode_value(v)
        return simple or None

    def find_one(self, query: dict = None, projection: dict = None) -> dict | None:
        query = query or {}
        if "_id" in query and not isinstance(query["_id"], dict):
            row = self._db._fetch_one_by_id(self._name, str(query["_id"]))
            if not row:
                return None
            doc = _decode_value(row)
            return doc if _match_doc(doc, query) else None

        contains = self._simple_contains_filter(query)
        rows = self._db._fetch_rows(self._name, contains=contains)
        for doc_raw in rows:
            doc = _decode_value(doc_raw)
            if _match_doc(doc, query):
                return doc
        return None

    def find(self, query: dict = None, projection: dict = None, sort: list = None, limit: int = 0) -> _PgCursor:
        query = query or {}
        contains = self._simple_contains_filter(query)
        rows = self._db._fetch_rows(self._name, contains=contains)
        matched = []
        for doc_raw in rows:
            doc = _decode_value(doc_raw)
            if _match_doc(doc, query):
                matched.append(doc)
        cursor = _PgCursor(matched)
        if sort:
            cursor = cursor.sort(sort)
        if limit:
            cursor = cursor.limit(limit)
        return cursor

    def insert_one(self, doc: dict) -> _PgInsertResult:
        d = copy.deepcopy(doc)
        doc_id = str(d.get("_id") or ObjectId())
        d["_id"] = doc_id
        self._db._upsert_row(self._name, doc_id, _encode_value(d))
        return _PgInsertResult(doc_id)

    def insert_many(self, docs: list[dict]):
        for d in docs:
            self.insert_one(d)

    def update_one(self, query: dict, update: dict, upsert: bool = False):
        existing = self.find_one(query)
        if existing is None:
            if not upsert:
                return
            base = {k: v for k, v in (query or {}).items() if not isinstance(v, dict) and k != "_id"}
            doc_id = str(query.get("_id") or ObjectId()) if "_id" in (query or {}) and not isinstance(query["_id"], dict) else str(ObjectId())
            base["_id"] = doc_id
            _apply_update(base, update)
            self._db._upsert_row(self._name, doc_id, _encode_value(base))
            return

        doc_id = str(existing["_id"])
        _apply_update(existing, update)
        self._db._upsert_row(self._name, doc_id, _encode_value(existing))

    def push_array_if_room(self, doc_id: str, field: str, value: str, limit: int) -> bool:
        return self._db._push_array_if_room(self._name, str(doc_id), field, value, limit)

    def claim_feature_gap(self, owner_uid: int, capability: str, reason_code: str, now: str) -> bool:
        return self._db._claim_feature_gap(self._name, owner_uid, capability, reason_code, now)

    def delete_one(self, query: dict) -> _PgDeleteResult:
        existing = self.find_one(query)
        if not existing:
            return _PgDeleteResult(0)
        cnt = self._db._delete_ids(self._name, [str(existing["_id"])])
        return _PgDeleteResult(cnt)

    def delete_many(self, query: dict) -> _PgDeleteResult:
        docs = self.find(query)
        ids = [str(d["_id"]) for d in docs]
        if not ids:
            return _PgDeleteResult(0)
        cnt = self._db._delete_ids(self._name, ids)
        return _PgDeleteResult(cnt)

    def count_documents(self, query: dict = None) -> int:
        return len(self.find(query or {}))


class PgDatabase:
    def __init__(self, dsn: str):
        self._dsn = dsn
        self._pool = None
        self._lock = threading.Lock()
        self._schema_ready = False

    def _get_pool(self):
        if self._pool is None:
            with self._lock:
                if self._pool is None:
                    from psycopg2.pool import ThreadedConnectionPool
                    self._pool = ThreadedConnectionPool(1, 10, dsn=self._dsn, connect_timeout=5)
        return self._pool

    def _reset_pool(self):
        with self._lock:
            if self._pool is not None:
                try:
                    self._pool.closeall()
                except Exception:
                    pass
                self._pool = None

    def _ensure_schema(self, conn):
        if self._schema_ready:
            return
        with self._lock:
            if self._schema_ready:
                return
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS kizora_docs (
                        collection TEXT NOT NULL,
                        doc_id     TEXT NOT NULL,
                        doc        JSONB NOT NULL,
                        PRIMARY KEY (collection, doc_id)
                    );
                    CREATE INDEX IF NOT EXISTS idx_kizora_docs_col ON kizora_docs (collection);
                    CREATE INDEX IF NOT EXISTS idx_kizora_docs_gin ON kizora_docs USING GIN (doc);
                    """
                )
            conn.commit()
            self._schema_ready = True

    def _run_sql(self, fn):
        import psycopg2
        last_err = None
        for attempt in range(2):
            pool = self._get_pool()
            conn = None
            try:
                conn = pool.getconn()
                self._ensure_schema(conn)
                res = fn(conn)
                conn.commit()
                pool.putconn(conn)
                return res
            except (psycopg2.OperationalError, psycopg2.InterfaceError) as e:
                last_err = e
                if conn is not None:
                    try:
                        pool.putconn(conn, close=True)
                    except Exception:
                        pass
                self._reset_pool()
            except Exception:
                if conn is not None:
                    try:
                        conn.rollback()
                        pool.putconn(conn)
                    except Exception:
                        pass
                raise
        raise last_err

    def _fetch_one_by_id(self, collection: str, doc_id: str) -> dict | None:
        def _q(conn):
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT doc FROM kizora_docs WHERE collection = %s AND doc_id = %s LIMIT 1",
                    (collection, doc_id),
                )
                row = cur.fetchone()
                return row[0] if row else None
        return self._run_sql(_q)

    def _fetch_rows(self, collection: str, contains: dict = None) -> list[dict]:
        def _q(conn):
            with conn.cursor() as cur:
                if contains:
                    cur.execute(
                        "SELECT doc FROM kizora_docs WHERE collection = %s AND doc @> %s::jsonb",
                        (collection, json.dumps(contains)),
                    )
                else:
                    cur.execute(
                        "SELECT doc FROM kizora_docs WHERE collection = %s",
                        (collection,),
                    )
                return [r[0] for r in cur.fetchall()]
        return self._run_sql(_q)

    def _upsert_row(self, collection: str, doc_id: str, doc: dict):
        payload = json.dumps(doc)
        def _q(conn):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO kizora_docs (collection, doc_id, doc)
                    VALUES (%s, %s, %s::jsonb)
                    ON CONFLICT (collection, doc_id) DO UPDATE SET doc = EXCLUDED.doc
                    """,
                    (collection, doc_id, payload),
                )
        self._run_sql(_q)

    def _push_array_if_room(self, collection: str, doc_id: str, field: str, value: str, limit: int) -> bool:
        def _q(conn):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE kizora_docs
                    SET doc = jsonb_set(
                        doc,
                        ARRAY[%s]::text[],
                        COALESCE(doc -> %s, '[]'::jsonb) || to_jsonb(%s::text),
                        true
                    )
                    WHERE collection = %s
                      AND doc_id = %s
                      AND jsonb_array_length(COALESCE(doc -> %s, '[]'::jsonb)) < %s
                      AND NOT (COALESCE(doc -> %s, '[]'::jsonb) @> jsonb_build_array(%s::text))
                    RETURNING doc_id
                    """,
                    (field, field, value, collection, doc_id, field, limit, field, value),
                )
                return cur.fetchone() is not None
        return bool(self._run_sql(_q))

    def _claim_feature_gap(self, collection: str, owner_uid: int, capability: str, reason_code: str, now: str) -> bool:
        doc_id = f"{int(owner_uid)}:{capability}"
        payload = json.dumps({
            "_id": doc_id,
            "owner_uid": int(owner_uid),
            "capability": capability,
            "reason_code": reason_code,
            "status": "open",
            "delivery_state": "pending",
            "created_at": now,
            "updated_at": now,
        })

        def _q(conn):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO kizora_docs (collection, doc_id, doc)
                    VALUES (%s, %s, %s::jsonb)
                    ON CONFLICT (collection, doc_id) DO UPDATE
                    SET doc = kizora_docs.doc || EXCLUDED.doc
                    WHERE kizora_docs.doc->>'status' IS DISTINCT FROM 'open'
                    RETURNING doc_id
                    """,
                    (collection, doc_id, payload),
                )
                return cur.fetchone() is not None
        return bool(self._run_sql(_q))

    def _delete_ids(self, collection: str, ids: list[str]) -> int:
        def _q(conn):
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM kizora_docs WHERE collection = %s AND doc_id = ANY(%s)",
                    (collection, ids),
                )
                return cur.rowcount or 0
        return self._run_sql(_q)

    def __getattr__(self, name: str) -> PgCollection:
        return PgCollection(self, name)


class AsyncPgCollection:
    def __init__(self, col: PgCollection):
        self._col = col

    async def find_one(self, query: dict = None, projection: dict = None):
        import asyncio
        return await asyncio.to_thread(self._col.find_one, query, projection)

    async def count_documents(self, query: dict = None):
        import asyncio
        return await asyncio.to_thread(self._col.count_documents, query)

    async def insert_many(self, docs: list[dict]):
        import asyncio
        return await asyncio.to_thread(self._col.insert_many, docs)

    async def insert_one(self, doc: dict):
        import asyncio
        return await asyncio.to_thread(self._col.insert_one, doc)

    async def update_one(self, query: dict, update: dict, upsert: bool = False):
        import asyncio
        return await asyncio.to_thread(self._col.update_one, query, update, upsert)

    def find(self, query: dict = None, projection: dict = None):
        col = self._col
        class _AsyncCursor:
            async def to_list(self, length=None):
                import asyncio
                res = await asyncio.to_thread(col.find, query, projection)
                return list(res)[:length] if length else list(res)
        return _AsyncCursor()


class AsyncPgDatabase:
    def __init__(self, sync_db: PgDatabase):
        self._sync_db = sync_db

    def __getattr__(self, name: str) -> AsyncPgCollection:
        return AsyncPgCollection(getattr(self._sync_db, name))
