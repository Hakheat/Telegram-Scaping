"""SQLite database layer for accounts, scraped members, and job logs."""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import DB_PATH


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """Lightweight SQLite persistence manager."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.db_path, timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=15000;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    phone TEXT NOT NULL UNIQUE,
                    api_id INTEGER NOT NULL,
                    api_hash TEXT NOT NULL,
                    session_name TEXT NOT NULL,
                    display_name TEXT,
                    username TEXT,
                    is_authorized INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS scraped_members (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    telegram_user_id INTEGER NOT NULL,
                    access_hash INTEGER,
                    username TEXT,
                    first_name TEXT,
                    last_name TEXT,
                    phone TEXT,
                    source_group TEXT NOT NULL,
                    is_bot INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'scraped',
                    scraped_at TEXT NOT NULL,
                    UNIQUE(telegram_user_id, source_group)
                );

                CREATE INDEX IF NOT EXISTS idx_members_group_status
                    ON scraped_members(source_group, status);

                CREATE TABLE IF NOT EXISTS job_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_type TEXT NOT NULL,
                    account_phone TEXT,
                    source_or_target TEXT,
                    total_count INTEGER NOT NULL DEFAULT 0,
                    success_count INTEGER NOT NULL DEFAULT 0,
                    failed_count INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    details TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_jobs_created_at
                    ON job_history(created_at);
                """
            )

    # --- Accounts ---

    def upsert_account(
        self,
        phone: str,
        api_id: int,
        api_hash: str,
        session_name: str,
        display_name: Optional[str] = None,
        username: Optional[str] = None,
        is_authorized: bool = False,
    ) -> Dict[str, Any]:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO accounts (
                    phone, api_id, api_hash, session_name,
                    display_name, username, is_authorized, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(phone) DO UPDATE SET
                    api_id = excluded.api_id,
                    api_hash = excluded.api_hash,
                    session_name = excluded.session_name,
                    display_name = COALESCE(excluded.display_name, accounts.display_name),
                    username = COALESCE(excluded.username, accounts.username),
                    is_authorized = excluded.is_authorized
                """,
                (
                    phone,
                    api_id,
                    api_hash,
                    session_name,
                    display_name,
                    username,
                    1 if is_authorized else 0,
                    _utc_now(),
                ),
            )
            row = conn.execute(
                "SELECT * FROM accounts WHERE phone = ?", (phone,)
            ).fetchone()
            return self._sanitize_account(dict(row))

    def list_accounts(self) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM accounts ORDER BY id DESC"
            ).fetchall()
            return [self._sanitize_account(dict(r)) for r in rows]

    def get_account_raw(self, account_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM accounts WHERE id = ?", (account_id,)
            ).fetchone()
            return dict(row) if row else None

    def delete_account(self, account_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
            return cur.rowcount > 0

    def update_session_name(self, account_id: int, session_name: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE accounts SET session_name = ? WHERE id = ?",
                (session_name, account_id),
            )

    @staticmethod
    def _sanitize_account(row: Dict[str, Any]) -> Dict[str, Any]:
        # Never expose raw api_hash to frontend responses
        api_hash = row.get("api_hash", "")
        masked = f"{api_hash[:4]}...{api_hash[-4:]}" if len(api_hash) >= 8 else "****"
        row["api_hash_masked"] = masked
        row.pop("api_hash", None)
        row["is_authorized"] = bool(row.get("is_authorized"))
        return row

    # --- Scraped Members ---

    def save_members(self, members: List[Dict[str, Any]]) -> int:
        if not members:
            return 0
        now = _utc_now()
        rows = [
            (
                m["telegram_user_id"],
                m.get("access_hash"),
                m.get("username"),
                m.get("first_name"),
                m.get("last_name"),
                m.get("phone"),
                m["source_group"],
                1 if m.get("is_bot") else 0,
                m.get("status", "scraped"),
                now,
            )
            for m in members
        ]
        sql = """
            INSERT INTO scraped_members (
                telegram_user_id, access_hash, username, first_name,
                last_name, phone, source_group, is_bot, status, scraped_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(telegram_user_id, source_group) DO UPDATE SET
                access_hash = COALESCE(excluded.access_hash, scraped_members.access_hash),
                username = COALESCE(excluded.username, scraped_members.username),
                first_name = COALESCE(excluded.first_name, scraped_members.first_name),
                last_name = COALESCE(excluded.last_name, scraped_members.last_name),
                phone = COALESCE(excluded.phone, scraped_members.phone)
        """
        with self.connect() as conn:
            conn.executemany(sql, rows)
        return len(rows)

    def count_members(self, source_group: Optional[str] = None) -> int:
        with self.connect() as conn:
            if source_group:
                return int(
                    conn.execute(
                        "SELECT COUNT(*) FROM scraped_members WHERE source_group = ?",
                        (source_group,),
                    ).fetchone()[0]
                )
            return int(
                conn.execute("SELECT COUNT(*) FROM scraped_members").fetchone()[0]
            )

    def list_members(
        self,
        source_group: Optional[str] = None,
        search: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 500,
    ) -> List[Dict[str, Any]]:
        query = "SELECT * FROM scraped_members WHERE 1=1"
        params: List[Any] = []
        if source_group:
            query += " AND source_group = ?"
            params.append(source_group)
        if status:
            query += " AND status = ?"
            params.append(status)
        if search:
            query += " AND (username LIKE ? OR first_name LIKE ? OR last_name LIKE ? OR CAST(telegram_user_id AS TEXT) LIKE ?)"
            like = f"%{search}%"
            params.extend([like, like, like, like])
        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)

        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            result = []
            for r in rows:
                item = dict(r)
                item["is_bot"] = bool(item["is_bot"])
                result.append(item)
            return result

    def get_members_by_ids(self, member_ids: List[int]) -> List[Dict[str, Any]]:
        if not member_ids:
            return []
        placeholders = ",".join("?" for _ in member_ids)
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM scraped_members WHERE id IN ({placeholders})",
                member_ids,
            ).fetchall()
            return [dict(r) for r in rows]

    def lookup_member_metadata(
        self, telegram_user_ids: List[int]
    ) -> Dict[int, Dict[str, Any]]:
        """Look up existing access_hash/username/names for Telegram user IDs already stored."""
        if not telegram_user_ids:
            return {}
        result: Dict[int, Dict[str, Any]] = {}
        chunk_size = 500
        with self.connect() as conn:
            for start in range(0, len(telegram_user_ids), chunk_size):
                chunk = telegram_user_ids[start : start + chunk_size]
                placeholders = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"""
                    SELECT telegram_user_id, access_hash, username, first_name, last_name, phone
                    FROM scraped_members
                    WHERE telegram_user_id IN ({placeholders})
                    ORDER BY access_hash IS NOT NULL DESC, id DESC
                    """,
                    chunk,
                ).fetchall()
                for r in rows:
                    uid = int(r["telegram_user_id"])
                    if uid not in result:
                        result[uid] = dict(r)
        return result

    def update_member_status(self, member_id: int, status: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE scraped_members SET status = ? WHERE id = ?",
                (status, member_id),
            )

    def clear_members(self, source_group: Optional[str] = None) -> int:
        with self.connect() as conn:
            if source_group:
                cur = conn.execute(
                    "DELETE FROM scraped_members WHERE source_group = ?",
                    (source_group,),
                )
            else:
                cur = conn.execute("DELETE FROM scraped_members")
            return cur.rowcount

    def list_source_groups(self) -> List[str]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT source_group FROM scraped_members ORDER BY source_group"
            ).fetchall()
            return [r["source_group"] for r in rows]

    # --- Job History ---

    def add_job(
        self,
        job_type: str,
        account_phone: Optional[str],
        source_or_target: Optional[str],
        total_count: int,
        success_count: int,
        failed_count: int,
        status: str,
        details: str = "",
    ) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO job_history (
                    job_type, account_phone, source_or_target,
                    total_count, success_count, failed_count,
                    status, details, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_type,
                    account_phone,
                    source_or_target,
                    total_count,
                    success_count,
                    failed_count,
                    status,
                    details,
                    _utc_now(),
                ),
            )
            return int(cur.lastrowid)

    def list_jobs(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM job_history ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def get_daily_invite_count(self, account_phone: str) -> int:
        """Return total successful invites by this account within the last 24 hours."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(success_count), 0)
                FROM job_history
                WHERE job_type = 'invite'
                  AND account_phone = ?
                  AND datetime(created_at) >= datetime('now', '-24 hours')
                """,
                (account_phone,),
            ).fetchone()
            return int(row[0] or 0)

    def get_last_rate_limit(self, account_phone: str) -> Optional[str]:
        """Return timestamp of the latest rate_limited invite job in the last 24 hours."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT created_at
                FROM job_history
                WHERE job_type = 'invite'
                  AND account_phone = ?
                  AND status = 'rate_limited'
                  AND datetime(created_at) >= datetime('now', '-24 hours')
                ORDER BY id DESC
                LIMIT 1
                """,
                (account_phone,),
            ).fetchone()
            return row[0] if row else None

    def get_oldest_daily_invite(self, account_phone: str) -> Optional[str]:
        """Return timestamp of the earliest successful invite job within the last 24 hours."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT created_at
                FROM job_history
                WHERE job_type = 'invite'
                  AND account_phone = ?
                  AND success_count > 0
                  AND datetime(created_at) >= datetime('now', '-24 hours')
                ORDER BY id ASC
                LIMIT 1
                """,
                (account_phone,),
            ).fetchone()
            return row[0] if row else None

    def get_stats(self) -> Dict[str, Any]:
        with self.connect() as conn:
            acc_count = conn.execute(
                "SELECT COUNT(*) FROM accounts WHERE is_authorized = 1"
            ).fetchone()[0]
            member_count = conn.execute(
                "SELECT COUNT(*) FROM scraped_members"
            ).fetchone()[0]
            added_count = conn.execute(
                "SELECT COUNT(*) FROM scraped_members WHERE status = 'added'"
            ).fetchone()[0]
            job_count = conn.execute(
                "SELECT COUNT(*) FROM job_history"
            ).fetchone()[0]
            return {
                "authorized_accounts": acc_count,
                "total_scraped_members": member_count,
                "total_added_members": added_count,
                "total_jobs": job_count,
            }
