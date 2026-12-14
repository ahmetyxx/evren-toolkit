"""Kucuk SQLite durum katmani: veri setleri, dosyalar, indirme gecmisi,
manuel inceleme kuyrugu ve NVIDIA API onbellegi/kullanim sayaci."""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (
  id TEXT PRIMARY KEY,
  kind TEXT NOT NULL,              -- image | text
  title TEXT NOT NULL,
  source TEXT,
  license TEXT,
  created_at REAL,
  meta TEXT
);
CREATE TABLE IF NOT EXISTS assets (
  dataset_id TEXT NOT NULL,
  path TEXT NOT NULL,
  sha256 TEXT,
  phash TEXT,
  width INTEGER, height INTEGER,
  bytes INTEGER,
  label TEXT,
  split TEXT,
  status TEXT,                     -- keep | reject | review
  reasons TEXT,
  meta TEXT,
  PRIMARY KEY (dataset_id, path)
);
CREATE INDEX IF NOT EXISTS idx_assets_sha ON assets(dataset_id, sha256);
CREATE INDEX IF NOT EXISTS idx_assets_phash ON assets(dataset_id, phash);
CREATE TABLE IF NOT EXISTS downloads (
  dataset_id TEXT NOT NULL,
  url TEXT NOT NULL,
  target TEXT NOT NULL,
  bytes_done INTEGER DEFAULT 0,
  bytes_total INTEGER,
  etag TEXT,
  status TEXT,
  updated_at REAL,
  PRIMARY KEY (dataset_id, url)
);
CREATE TABLE IF NOT EXISTS review (
  dataset_id TEXT NOT NULL,
  item_id TEXT NOT NULL,
  kind TEXT,
  reason TEXT,
  payload TEXT,
  status TEXT DEFAULT 'open',
  created_at REAL,
  PRIMARY KEY (dataset_id, item_id)
);
CREATE TABLE IF NOT EXISTS api_cache (
  key TEXT PRIMARY KEY,
  value TEXT,
  created_at REAL
);
CREATE TABLE IF NOT EXISTS api_usage (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at REAL,
  model TEXT,
  purpose TEXT,
  ok INTEGER,
  prompt_tokens INTEGER,
  completion_tokens INTEGER,
  note TEXT
);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dataset_id TEXT,
  stage TEXT,
  status TEXT,
  started_at REAL,
  finished_at REAL,
  detail TEXT
);
"""


class Store:
    def __init__(self, path: Path | None = None):
        self.path = str(path or settings.state_db)
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ---------- datasets ----------
    def upsert_dataset(self, dataset_id: str, kind: str, title: str, source: str = "",
                       license: str = "", meta: dict | None = None) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT INTO datasets(id,kind,title,source,license,created_at,meta) VALUES(?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET title=excluded.title, source=excluded.source, "
                "license=excluded.license, meta=excluded.meta",
                (dataset_id, kind, title, source, license, time.time(), json.dumps(meta or {})),
            )

    def get_dataset(self, dataset_id: str) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM datasets WHERE id=?", (dataset_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["meta"] = json.loads(d["meta"] or "{}")
        return d

    def list_datasets(self, kind: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM datasets", []
        if kind:
            sql += " WHERE kind=?"
            args.append(kind)
        with self._conn() as c:
            rows = [dict(r) for r in c.execute(sql + " ORDER BY created_at DESC", args)]
        for d in rows:
            d["meta"] = json.loads(d["meta"] or "{}")
        return rows

    # ---------- assets ----------
    def upsert_asset(self, dataset_id: str, path: str, **kw: Any) -> None:
        fields = ["sha256", "phash", "width", "height", "bytes", "label", "split", "status", "reasons", "meta"]
        vals = []
        for f in fields:
            v = kw.get(f)
            if f in ("reasons", "meta") and v is not None and not isinstance(v, str):
                v = json.dumps(v, ensure_ascii=False)
            vals.append(v)
        with self._conn() as c:
            c.execute(
                f"INSERT INTO assets(dataset_id,path,{','.join(fields)}) VALUES(?,?,{','.join('?' * len(fields))}) "
                f"ON CONFLICT(dataset_id,path) DO UPDATE SET "
                + ",".join(f"{f}=COALESCE(excluded.{f},assets.{f})" for f in fields),
                (dataset_id, path, *vals),
            )

    def assets(self, dataset_id: str, status: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM assets WHERE dataset_id=?", [dataset_id]
        if status:
            sql += " AND status=?"
            args.append(status)
        with self._conn() as c:
            return [dict(r) for r in c.execute(sql, args)]

    def asset_map(self, dataset_id: str) -> dict[str, dict]:
        return {a["path"]: a for a in self.assets(dataset_id)}

    def count_assets(self, dataset_id: str) -> dict[str, int]:
        with self._conn() as c:
            rows = c.execute(
                "SELECT status, COUNT(*) n FROM assets WHERE dataset_id=? GROUP BY status", (dataset_id,)
            ).fetchall()
        return {r["status"] or "unknown": r["n"] for r in rows}

    # ---------- downloads ----------
    def download_state(self, dataset_id: str, url: str) -> dict | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM downloads WHERE dataset_id=? AND url=?", (dataset_id, url)).fetchone()
        return dict(r) if r else None

    def set_download_state(self, dataset_id: str, url: str, target: str, **kw: Any) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT INTO downloads(dataset_id,url,target,bytes_done,bytes_total,etag,status,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(dataset_id,url) DO UPDATE SET "
                "bytes_done=excluded.bytes_done, bytes_total=COALESCE(excluded.bytes_total,downloads.bytes_total), "
                "etag=COALESCE(excluded.etag,downloads.etag), status=excluded.status, updated_at=excluded.updated_at",
                (dataset_id, url, target, kw.get("bytes_done", 0), kw.get("bytes_total"),
                 kw.get("etag"), kw.get("status", "pending"), time.time()),
            )

    # ---------- review ----------
    def add_review(self, dataset_id: str, item_id: str, kind: str, reason: str, payload: Any = None) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO review(dataset_id,item_id,kind,reason,payload,status,created_at) "
                "VALUES(?,?,?,?,?, 'open', ?)",
                (dataset_id, item_id, kind, reason, json.dumps(payload, ensure_ascii=False), time.time()),
            )

    def review_items(self, dataset_id: str, status: str = "open") -> list[dict]:
        with self._conn() as c:
            rows = [dict(r) for r in c.execute(
                "SELECT * FROM review WHERE dataset_id=? AND status=? ORDER BY created_at", (dataset_id, status))]
        for r in rows:
            r["payload"] = json.loads(r["payload"] or "null")
        return rows

    def set_review_status(self, dataset_id: str, item_id: str, status: str) -> None:
        with self._conn() as c:
            c.execute("UPDATE review SET status=? WHERE dataset_id=? AND item_id=?", (status, dataset_id, item_id))

    # ---------- api cache ----------
    def cache_get(self, key: str) -> Any | None:
        with self._conn() as c:
            r = c.execute("SELECT value FROM api_cache WHERE key=?", (key,)).fetchone()
        return json.loads(r["value"]) if r else None

    def cache_put(self, key: str, value: Any) -> None:
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO api_cache(key,value,created_at) VALUES(?,?,?)",
                      (key, json.dumps(value, ensure_ascii=False), time.time()))

    def log_api(self, model: str, purpose: str, ok: bool, usage: dict | None = None, note: str = "") -> None:
        u = usage or {}
        with self._conn() as c:
            c.execute(
                "INSERT INTO api_usage(created_at,model,purpose,ok,prompt_tokens,completion_tokens,note) "
                "VALUES(?,?,?,?,?,?,?)",
                (time.time(), model, purpose, int(ok), u.get("prompt_tokens"), u.get("completion_tokens"), note),
            )

    def api_stats(self, since_hours: int = 24) -> dict:
        cutoff = time.time() - since_hours * 3600
        with self._conn() as c:
            r = c.execute(
                "SELECT COUNT(*) calls, COALESCE(SUM(ok),0) ok, COALESCE(SUM(prompt_tokens),0) pt, "
                "COALESCE(SUM(completion_tokens),0) ct FROM api_usage WHERE created_at>=?", (cutoff,)
            ).fetchone()
        return dict(r)

    # ---------- runs ----------
    def start_run(self, dataset_id: str, stage: str) -> int:
        with self._conn() as c:
            cur = c.execute("INSERT INTO runs(dataset_id,stage,status,started_at) VALUES(?,?,'running',?)",
                            (dataset_id, stage, time.time()))
            return int(cur.lastrowid)

    def finish_run(self, run_id: int, status: str, detail: Any = None) -> None:
        with self._conn() as c:
            c.execute("UPDATE runs SET status=?, finished_at=?, detail=? WHERE id=?",
                      (status, time.time(), json.dumps(detail, ensure_ascii=False) if detail is not None else None, run_id))

    def last_runs(self, limit: int = 20) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))]
