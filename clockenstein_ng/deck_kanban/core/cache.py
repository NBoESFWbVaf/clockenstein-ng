"""Lightweight SQLite WAL cache for instant UI startup and offline resilience."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from pathlib import Path
from typing import Any, Iterator


class LocalCache:
    """Stores board snapshots, HTTP Last-Modified tokens, and offline mutations."""

    def __init__(self, db_path: Path) -> None:
        self._conn = sqlite3.connect(str(db_path), isolation_level=None)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA synchronous=NORMAL;")
        self._conn.execute("PRAGMA temp_store=MEMORY;")
        self._conn.execute("PRAGMA busy_timeout=5000;")
        self._init_schema()

    @contextlib.contextmanager
    def _transaction(self) -> Iterator[None]:
        """Run an explicit atomic SQLite transaction while using isolation_level=None."""
        if self._conn.in_transaction:
            yield
            return
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            yield
        except Exception:
            if self._conn.in_transaction:
                self._conn.execute("ROLLBACK")
            raise
        else:
            if self._conn.in_transaction:
                self._conn.execute("COMMIT")

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sync_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS boards_cache (
                board_id INTEGER PRIMARY KEY,
                payload_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS stacks_cache (
                board_id INTEGER PRIMARY KEY,
                payload_json TEXT NOT NULL,
                last_modified TEXT
            );
            CREATE TABLE IF NOT EXISTS pending_ops (
                op_id INTEGER PRIMARY KEY AUTOINCREMENT,
                op_type TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS stack_wip_limits (
                stack_id INTEGER PRIMARY KEY,
                wip_limit INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS card_start_dates (
                card_id INTEGER PRIMARY KEY,
                startdate TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS board_grouped_stacks (
                board_id INTEGER NOT NULL,
                stack_id INTEGER NOT NULL,
                position INTEGER NOT NULL,
                PRIMARY KEY (board_id, stack_id)
            );
            CREATE TABLE IF NOT EXISTS card_clarify_flags (
                card_id INTEGER PRIMARY KEY
            );
            """
        )

    def get_meta(self, key: str) -> str | None:
        row = self._conn.execute(
            "SELECT value FROM sync_meta WHERE key = ?",
            (key,),
        ).fetchone()
        return row[0] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self._transaction():
            self._conn.execute(
                "INSERT OR REPLACE INTO sync_meta (key, value) VALUES (?, ?)",
                (key, value),
            )

    def get_board_order(self) -> list[int]:
        """Return the user's persisted manual board ordering."""
        raw = self.get_meta("board_order")
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
            return [int(x) for x in parsed] if isinstance(parsed, list) else []
        except (ValueError, TypeError):
            return []

    def save_board_order(self, board_ids: list[int]) -> None:
        """Persist custom manual board ordering across sessions."""
        self.set_meta("board_order", json.dumps([int(bid) for bid in board_ids]))

    def get_stack_wip_limits(self) -> dict[int, int]:
        """Return mapping of stack_id -> configured WIP limit."""
        rows = self._conn.execute(
            "SELECT stack_id, wip_limit FROM stack_wip_limits"
        ).fetchall()
        return {int(r[0]): int(r[1]) for r in rows if int(r[1]) > 0}

    def set_stack_wip_limit(self, stack_id: int, wip_limit: int | None) -> None:
        """Store or clear a per-stack WIP limit (0 or None clears the limit)."""
        with self._transaction():
            if wip_limit is None or int(wip_limit) <= 0:
                self._conn.execute(
                    "DELETE FROM stack_wip_limits WHERE stack_id = ?",
                    (int(stack_id),),
                )
            else:
                self._conn.execute(
                    "INSERT OR REPLACE INTO stack_wip_limits (stack_id, wip_limit) VALUES (?, ?)",
                    (int(stack_id), int(wip_limit)),
                )

    def get_clarify_card_ids(self) -> set[int]:
        """Return the set of card IDs explicitly placed in the WIP 'Zu klären' section."""
        rows = self._conn.execute("SELECT card_id FROM card_clarify_flags").fetchall()
        return {int(r[0]) for r in rows}

    def set_card_clarify(self, card_id: int, clarify: bool) -> None:
        """Persist or clear a card's placement in the column's 'Zu klären' section."""
        with self._transaction():
            if clarify:
                self._conn.execute(
                    "INSERT OR REPLACE INTO card_clarify_flags (card_id) VALUES (?)",
                    (int(card_id),),
                )
            else:
                self._conn.execute(
                    "DELETE FROM card_clarify_flags WHERE card_id = ?",
                    (int(card_id),),
                )

    def get_card_start_dates(self) -> dict[int, str]:
        """Return mapping of card_id -> ISO-8601 start date/time string."""
        rows = self._conn.execute(
            "SELECT card_id, startdate FROM card_start_dates"
        ).fetchall()
        return {int(r[0]): str(r[1]) for r in rows if r[1]}

    def set_card_start_date(self, card_id: int, startdate: str | None) -> None:
        """Persist or clear a card's start date/time locally in SQLite WAL."""
        cleaned = (startdate or "").strip()
        with self._transaction():
            if not cleaned:
                self._conn.execute(
                    "DELETE FROM card_start_dates WHERE card_id = ?",
                    (int(card_id),),
                )
            else:
                self._conn.execute(
                    "INSERT OR REPLACE INTO card_start_dates (card_id, startdate) VALUES (?, ?)",
                    (int(card_id), cleaned),
                )

    def get_grouped_stack_ids(self, board_id: int) -> list[int]:
        """Return ordered stack IDs parked in the right collapsible grouping column for a board."""
        rows = self._conn.execute(
            "SELECT stack_id FROM board_grouped_stacks WHERE board_id = ? ORDER BY position ASC, stack_id ASC",
            (int(board_id),),
        ).fetchall()
        return [int(r[0]) for r in rows]

    def set_grouped_stack_ids(self, board_id: int, stack_ids: list[int]) -> None:
        """Persist the ordered list of parked stack IDs for a board atomically in SQLite WAL."""
        seen: set[int] = set()
        deduped: list[int] = []
        for raw_sid in stack_ids:
            sid = int(raw_sid)
            if sid not in seen:
                seen.add(sid)
                deduped.append(sid)
        with self._transaction():
            self._conn.execute(
                "DELETE FROM board_grouped_stacks WHERE board_id = ?",
                (int(board_id),),
            )
            if deduped:
                self._conn.executemany(
                    "INSERT INTO board_grouped_stacks (board_id, stack_id, position) VALUES (?, ?, ?)",
                    [(int(board_id), sid, pos) for pos, sid in enumerate(deduped)],
                )

    def save_boards(self, boards: list[dict[str, Any]], timestamp: str) -> None:
        """Persist active boards atomically and prune boards removed on the server."""
        rows_to_upsert: list[tuple[int, str, str]] = []
        active_ids: set[int] = set()
        for board in boards:
            if isinstance(board, dict) and "id" in board:
                bid = int(board["id"])
                active_ids.add(bid)
                rows_to_upsert.append((bid, json.dumps(board), timestamp))

        with self._transaction():
            if rows_to_upsert:
                self._conn.executemany(
                    "INSERT OR REPLACE INTO boards_cache (board_id, payload_json, updated_at) VALUES (?, ?, ?)",
                    rows_to_upsert,
                )
            for table in ("boards_cache", "stacks_cache", "board_grouped_stacks"):
                existing_rows = self._conn.execute(
                    f"SELECT DISTINCT board_id FROM {table}"
                ).fetchall()
                stale_ids = [(int(r[0]),) for r in existing_rows if int(r[0]) not in active_ids]
                if stale_ids:
                    self._conn.executemany(
                        f"DELETE FROM {table} WHERE board_id = ?",
                        stale_ids,
                    )

    def load_boards(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT payload_json FROM boards_cache ORDER BY board_id ASC"
        ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def save_stacks(
        self,
        board_id: int,
        stacks: list[dict[str, Any]],
        last_modified: str | None,
    ) -> None:
        with self._transaction():
            self._conn.execute(
                "INSERT OR REPLACE INTO stacks_cache (board_id, payload_json, last_modified) VALUES (?, ?, ?)",
                (int(board_id), json.dumps(stacks), last_modified),
            )

    def load_stacks(self, board_id: int) -> tuple[list[dict[str, Any]], str | None]:
        row = self._conn.execute(
            "SELECT payload_json, last_modified FROM stacks_cache WHERE board_id = ?",
            (int(board_id),),
        ).fetchone()
        if not row:
            return [], None
        return json.loads(row[0]), row[1]

    def load_all_stacks(self) -> dict[int, list[dict[str, Any]]]:
        """Load all cached board stack snapshots for instant cross-board card search."""
        rows = self._conn.execute(
            "SELECT board_id, payload_json FROM stacks_cache"
        ).fetchall()
        result: dict[int, list[dict[str, Any]]] = {}
        for board_id, payload_json in rows:
            try:
                parsed = json.loads(payload_json)
                if isinstance(parsed, list):
                    result[int(board_id)] = parsed
            except (ValueError, TypeError):
                continue
        return result

    def enqueue_operation(self, op_type: str, payload: dict[str, Any]) -> None:
        with self._transaction():
            self._conn.execute(
                "INSERT INTO pending_ops (op_type, payload_json) VALUES (?, ?)",
                (op_type, json.dumps(payload)),
            )

    def pop_pending_operations(self) -> list[tuple[int, str, dict[str, Any]]]:
        rows = self._conn.execute(
            "SELECT op_id, op_type, payload_json FROM pending_ops ORDER BY op_id ASC"
        ).fetchall()
        return [(int(r[0]), str(r[1]), json.loads(r[2])) for r in rows]

    def delete_pending_operation(self, op_id: int) -> None:
        with self._transaction():
            self._conn.execute("DELETE FROM pending_ops WHERE op_id = ?", (int(op_id),))

    def close(self) -> None:
        self._conn.close()
