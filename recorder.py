#!/usr/bin/env python3
"""Space Race stream recorder: persists every company stream packet to SQLite.

The server keeps only a 32-tick window (~80 s real time), so this should run
continuously. It resumes from the last stored seq after restarts, logs any
evicted gaps, handles server epoch resets, and backs off on errors.

Usage:
    source .env && python3 recorder.py [--db stream.db] [--poll 2.0]

Env: SPACERACE_API_URL, SPACERACE_TOKEN (or SPACERACE_API_TOKEN).

Handy queries:
    sqlite3 stream.db "SELECT seq,tick,kind FROM packets ORDER BY seq DESC LIMIT 20"
    sqlite3 stream.db "SELECT tick, json_extract(data,'$.summary') FROM packets WHERE kind='action_receipt'"
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import signal
import sqlite3
import sys
import time
import urllib.error
import urllib.request

SCHEMA = """
CREATE TABLE IF NOT EXISTS packets (
    epoch      TEXT    NOT NULL DEFAULT '',
    seq        INTEGER NOT NULL,
    tick       INTEGER,
    kind       TEXT,
    data       TEXT,
    received_at REAL,
    PRIMARY KEY (epoch, seq)
);
CREATE INDEX IF NOT EXISTS idx_packets_kind_tick ON packets(kind, tick);
CREATE TABLE IF NOT EXISTS gaps (
    epoch TEXT, from_seq INTEGER, to_seq INTEGER, before_tick INTEGER, noted_at REAL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, file=sys.stderr, flush=True)


class Recorder:
    def __init__(self, base_url: str, token: str, db_path: str, poll_s: float):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.poll_s = poll_s
        self.db = sqlite3.connect(db_path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.epoch = self._meta("epoch") or ""
        row = self.db.execute(
            "SELECT MAX(seq) FROM packets WHERE epoch = ?", (self.epoch,)
        ).fetchone()
        self.cursor = int(row[0]) if row and row[0] is not None else 0
        self.stop = False

    def _meta(self, key: str):
        row = self.db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def _set_meta(self, key: str, value: str) -> None:
        self.db.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )

    def fetch(self, after_seq: int) -> dict:
        url = f"{self.base_url}/v1/company/stream?after_seq={after_seq}&limit=1000"
        req = urllib.request.Request(
            url,
            headers={"Authorization": f"Bearer {self.token}", "Accept-Encoding": "gzip"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
        return json.loads(body)

    def handle(self, batch: dict) -> int:
        epoch = str(batch.get("stream_epoch") or "")
        latest = int(batch.get("latest_seq") or 0)
        if (epoch and self.epoch and epoch != self.epoch) or latest < self.cursor:
            log(f"[epoch-reset] epoch {self.epoch!r}->{epoch!r}, latest_seq={latest} < cursor={self.cursor}; cursor -> 0")
            self.epoch, self.cursor = epoch, 0
            self._set_meta("epoch", epoch)
            self.db.commit()
            return -1
        if epoch and not self.epoch:
            self.epoch = epoch
            self._set_meta("epoch", epoch)

        evicted = batch.get("buffer_evicted_before_seq")
        if self.cursor > 0 and evicted is not None and self.cursor + 1 < int(evicted):
            log(f"[gap] lost seq {self.cursor + 1}..{int(evicted) - 1} (evicted before tick {batch.get('buffer_evicted_before_tick')})")
            self.db.execute(
                "INSERT INTO gaps VALUES (?, ?, ?, ?, ?)",
                (self.epoch, self.cursor + 1, int(evicted) - 1, batch.get("buffer_evicted_before_tick"), time.time()),
            )

        now = time.time()
        packets = batch.get("packets") or []
        for p in packets:
            seq = int(p["seq"])
            if self.cursor > 0 and seq > self.cursor + 1 and (evicted is None or seq > int(evicted)):
                log(f"[gap] missing seq {self.cursor + 1}..{seq - 1}")
                self.db.execute(
                    "INSERT INTO gaps VALUES (?, ?, ?, ?, ?)",
                    (self.epoch, self.cursor + 1, seq - 1, None, now),
                )
            self.db.execute(
                "INSERT OR IGNORE INTO packets(epoch, seq, tick, kind, data, received_at) VALUES (?, ?, ?, ?, ?, ?)",
                (self.epoch, seq, p.get("tick"), p.get("kind"), json.dumps(p.get("data"), separators=(",", ":")), now),
            )
            if p.get("kind") != "telemetry_pulse":
                data = p.get("data") or {}
                summary = data.get("summary") if isinstance(data, dict) else None
                log(f"seq={seq} tick={p.get('tick')} {p.get('kind')}" + (f": {summary}" if summary else ""))
            self.cursor = max(self.cursor, seq)
        self._set_meta("last_tick", str(batch.get("current_tick")))
        self.db.commit()
        return 1 if batch.get("has_more") else 0

    def run(self) -> None:
        log(f"recording {self.base_url} -> cursor after_seq={self.cursor}")
        backoff = 0.5
        total_before = self.db.execute("SELECT COUNT(*) FROM packets").fetchone()[0]
        last_report = time.time()
        while not self.stop:
            try:
                state = self.handle(self.fetch(self.cursor))
                backoff = 0.5
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    log(f"[fatal] HTTP {e.code}: token rejected")
                    sys.exit(2)
                log(f"[retry] HTTP {e.code}; sleeping {backoff:.1f}s")
                time.sleep(backoff)
                backoff = min(5.0, backoff * 2)
                continue
            except Exception as e:  # network resets, timeouts, bad JSON
                log(f"[retry] {type(e).__name__}: {e}; sleeping {backoff:.1f}s")
                time.sleep(backoff)
                backoff = min(5.0, backoff * 2)
                continue
            if time.time() - last_report > 300:
                total = self.db.execute("SELECT COUNT(*) FROM packets").fetchone()[0]
                log(f"[status] cursor={self.cursor} packets stored={total} (+{total - total_before} this run)")
                last_report = time.time()
            if state == 0:
                time.sleep(self.poll_s)
        log("stopped")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "stream.db"))
    ap.add_argument("--poll", type=float, default=2.0, help="seconds between polls when caught up")
    args = ap.parse_args()
    base = os.getenv("SPACERACE_API_URL")
    token = os.getenv("SPACERACE_TOKEN") or os.getenv("SPACERACE_API_TOKEN")
    if not base or not token:
        sys.exit("Set SPACERACE_API_URL and SPACERACE_TOKEN (e.g. `source .env`).")
    rec = Recorder(base, token, args.db, args.poll)
    signal.signal(signal.SIGTERM, lambda *_: setattr(rec, "stop", True))
    try:
        rec.run()
    except KeyboardInterrupt:
        log("stopped")


if __name__ == "__main__":
    main()
