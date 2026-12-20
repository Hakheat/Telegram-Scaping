"""Telethon service for Telegram authentication, scraping, and auto-adding."""

import asyncio
import logging
import random
import re
import time
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

logger = logging.getLogger(__name__)

from telethon import TelegramClient
from telethon.errors import (
    ChannelPrivateError,
    ChatAdminRequiredError,
    ChatIdInvalidError,
    FloodWaitError,
    InviteHashExpiredError,
    InviteHashInvalidError,
    PeerFloodError,
    RpcCallFailError,
    RpcMcgetFailError,
    ServerError,
    SessionPasswordNeededError,
    TimedOutError,
    UserAlreadyParticipantError,
    UserChannelsTooMuchError,
    UserIdInvalidError,
    UserNotMutualContactError,
    UserPrivacyRestrictedError,
    UsernameInvalidError,
    UsernameNotOccupiedError,
)
from telethon.tl.functions.channels import (
    GetFullChannelRequest,
    GetParticipantsRequest,
    InviteToChannelRequest,
)
from telethon.tl.functions.messages import AddChatUserRequest
from telethon.tl.types import (
    Channel,
    ChannelParticipantsRecent,
    ChannelParticipantsSearch,
    Chat,
    InputPeerUser,
    User,
    UserStatusLastWeek,
    UserStatusOnline,
    UserStatusRecently,
)

from .config import SESSIONS_DIR
from .database import Database

TRANSIENT_ERRORS = (
    ConnectionError,
    TimeoutError,
    asyncio.TimeoutError,
    OSError,
    ServerError,
    TimedOutError,
    RpcMcgetFailError,
    RpcCallFailError,
)

DEEP_SEARCH_SHARDS: Tuple[str, ...] = tuple("abcdefghijklmnopqrstuvwxyz0123456789")
SCRAPE_CHUNK_SIZE = 200
ACTIVE_STATUS_TYPES = (UserStatusOnline, UserStatusRecently, UserStatusLastWeek)


def _sanitize_phone(phone: str) -> str:
    cleaned = re.sub(r"[^0-9+]", "", phone.strip())
    if not cleaned.startswith("+") or not re.fullmatch(r"\+\d{8,15}", cleaned):
        raise ValueError(
            "Phone number must include the country code starting with '+' "
            "(for Cambodia, replace the leading 0 with +855, e.g. +855962564497)."
        )
    return cleaned


def _session_file(phone: str) -> Path:
    safe = re.sub(r"[^0-9]", "", phone)
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    return SESSIONS_DIR / f"session_{safe}"


def _resolve_session_path(session_name: str, phone: str) -> str:
    """Resolve a Telethon session path safely even if the project folder was moved/renamed."""
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = Path(session_name) if session_name else _session_file(phone)
    # Check exact stored path first (Telethon appends .session)
    if Path(f"{raw_path}.session").exists() or raw_path.exists():
        return str(raw_path)

    # Check inside current SESSIONS_DIR using the filename (handles moved/renamed folders)
    candidate_by_name = SESSIONS_DIR / raw_path.name
    if Path(f"{candidate_by_name}.session").exists() or candidate_by_name.exists():
        return str(candidate_by_name)

    # Fallback to canonical phone-based path inside current SESSIONS_DIR
    return str(_session_file(phone))


def _normalize_target(target: str) -> Any:
    """Normalize a Telegram username, t.me URL, invite link, or numeric chat ID."""
    cleaned = target.strip().rstrip("/")
    if re.fullmatch(r"-?\d+", cleaned):
        return int(cleaned)
    # Keep invite links intact (t.me/+hash or t.me/joinchat/hash)
    if re.match(r"^(?:https?://)?t\.me/(?:\+|joinchat/)[A-Za-z0-9_-]+$", cleaned, re.IGNORECASE):
        return cleaned if cleaned.startswith("http") else f"https://{cleaned}"
    # Handle t.me/s/username, t.me/username, t.me/username/123
    match = re.match(
        r"^(?:https?://)?t\.me/(?:s/)?([A-Za-z0-9_]+)(?:/\d+)?$",
        cleaned,
        re.IGNORECASE,
    )
    if match:
        return f"@{match.group(1)}"
    return cleaned


def _format_telegram_error(exc: Exception) -> str:
    """Return a clear, user-friendly message for common Telethon errors."""
    if isinstance(exc, ChannelPrivateError):
        return "Cannot access this private group/channel (join it first or check permissions)."
    if isinstance(exc, ChatAdminRequiredError):
        return "Admin permissions are required for this action in the target group/channel."
    if isinstance(exc, (UsernameInvalidError, UsernameNotOccupiedError)):
        return "Group/channel username is invalid or does not exist."
    if isinstance(exc, ChatIdInvalidError):
        return "Invalid chat ID provided."
    if isinstance(exc, (InviteHashExpiredError, InviteHashInvalidError)):
        return "The Telegram invite link is invalid or has expired."
    if isinstance(exc, FloodWaitError):
        wait_sec = int(getattr(exc, "seconds", 60))
        return f"Telegram rate limit (FloodWait): please wait {wait_sec}s."
    return str(exc) or type(exc).__name__


def _is_user_active(user: Any) -> bool:
    return isinstance(getattr(user, "status", None), ACTIVE_STATUS_TYPES)


def _now_time() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


class TelegramService:
    """Manages Telethon clients, scraping, and background invite jobs."""

    def __init__(
        self,
        db: Database,
        client_factory: Optional[Callable[[str, int, str], Any]] = None,
    ) -> None:
        self.db = db
        self._client_factory = client_factory or self._default_client_factory
        self._pending_auth: Dict[str, Dict[str, Any]] = {}
        self._active_clients: Dict[int, Any] = {}
        self._account_locks: Dict[int, asyncio.Lock] = {}
        self._job_lock = asyncio.Lock()
        self._scrape_lock = asyncio.Lock()
        self._invite_task: Optional[asyncio.Task] = None
        self._scrape_task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()
        self._scrape_stop_event = asyncio.Event()
        self._invite_state: Dict[str, Any] = self._initial_invite_state()
        self._scrape_state: Dict[str, Any] = self._initial_scrape_state()

    def _get_account_lock(self, account_id: int) -> asyncio.Lock:
        lock = self._account_locks.get(account_id)
        if lock is None:
            lock = asyncio.Lock()
            self._account_locks[account_id] = lock
        return lock

    @staticmethod
    def _default_client_factory(session_path: str, api_id: int, api_hash: str) -> TelegramClient:
        return TelegramClient(session_path, api_id, api_hash)

    @staticmethod
    def _initial_invite_state() -> Dict[str, Any]:
        return {
            "running": False,
            "account_id": None,
            "target_group": None,
            "total": 0,
            "processed": 0,
            "success": 0,
            "skipped": 0,
            "failed": 0,
            "status_text": "Idle",
            "logs": [],
        }

    @staticmethod
    def _initial_scrape_state() -> Dict[str, Any]:
        return {
            "running": False,
            "account_id": None,
            "source_group": None,
            "source_label": None,
            "mode": "deep",
            "target_limit": 0,
            "fetched": 0,
            "saved": 0,
            "duplicates": 0,
            "skipped": 0,
            "retries": 0,
            "errors": 0,
            "current_shard": "",
            "shards_done": 0,
            "shards_total": 1,
            "elapsed_sec": 0.0,
            "rate_per_sec": 0.0,
            "final_status": "idle",
            "status_text": "Idle",
            "logs": [],
            "preview": [],
        }

    def _append_log(self, level: str, message: str) -> None:
        logs: List[Dict[str, str]] = self._invite_state["logs"]
        logs.append({"time": _now_time(), "level": level, "message": message})
        if len(logs) > 200:
            del logs[: len(logs) - 200]

    def _append_scrape_log(self, level: str, message: str) -> None:
        logs: List[Dict[str, str]] = self._scrape_state["logs"]
        logs.append({"time": _now_time(), "level": level, "message": message})
        if len(logs) > 200:
            del logs[: len(logs) - 200]

    async def _safe_disconnect(self, client: Any) -> None:
        if not client:
            return
        try:
            await client.disconnect()
        except Exception as exc:
            logger.debug("Ignored error during client disconnect: %s", exc)

    async def disconnect_account(self, account_id: int) -> None:
        client = self._active_clients.pop(account_id, None)
        self._account_locks.pop(account_id, None)
        if client:
            await self._safe_disconnect(client)

    async def shutdown(self) -> None:
        self._stop_event.set()
        self._scrape_stop_event.set()
        for task in (self._invite_task, self._scrape_task):
            if task and not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
        for pending in list(self._pending_auth.values()):
            await self._safe_disconnect(pending.get("client"))
        self._pending_auth.clear()
        for client in list(self._active_clients.values()):
            await self._safe_disconnect(client)
        self._active_clients.clear()
        self._account_locks.clear()

    async def send_code(self, phone: str, api_id: int, api_hash: str) -> Dict[str, Any]:
        clean_phone = _sanitize_phone(phone)
        session_path = str(_session_file(clean_phone))

        # Disconnect any previous pending client for this phone
        if clean_phone in self._pending_auth:
            old_client = self._pending_auth[clean_phone].get("client")
            await self._safe_disconnect(old_client)

        client = self._client_factory(session_path, api_id, api_hash)
        await client.connect()

        if await client.is_user_authorized():
            me = await client.get_me()
            display_name = " ".join(filter(None, [me.first_name, me.last_name])) or clean_phone
            account = self.db.upsert_account(
                phone=clean_phone,
                api_id=api_id,
                api_hash=api_hash,
                session_name=session_path,
                display_name=display_name,
                username=getattr(me, "username", None),
                is_authorized=True,
            )
            await client.disconnect()
            return {
                "status": "already_authorized",
                "message": "Account is already authorized.",
                "account": account,
            }

        sent = await client.send_code_request(clean_phone)
        self._pending_auth[clean_phone] = {
            "client": client,
            "api_id": api_id,
            "api_hash": api_hash,
            "session_name": session_path,
            "phone_code_hash": sent.phone_code_hash,
        }
        return {
            "status": "code_sent",
            "phone": clean_phone,
            "message": f"Verification code sent to {clean_phone}.",
        }

    async def verify_code(
        self, phone: str, code: str, password: Optional[str] = None
    ) -> Dict[str, Any]:
        clean_phone = _sanitize_phone(phone)
        pending = self._pending_auth.get(clean_phone)
        if not pending:
            raise ValueError("No pending login session for this phone. Request a new code first.")

        client = pending["client"]
        try:
            await client.sign_in(
                phone=clean_phone,
                code=code.strip(),
                phone_code_hash=pending["phone_code_hash"],
            )
        except SessionPasswordNeededError:
            if not password:
                return {
                    "status": "password_required",
                    "message": "Two-step verification (2FA) password is required.",
                }
            await client.sign_in(password=password)

        me = await client.get_me()
        display_name = " ".join(filter(None, [me.first_name, me.last_name])) or clean_phone
        account = self.db.upsert_account(
            phone=clean_phone,
            api_id=pending["api_id"],
            api_hash=pending["api_hash"],
            session_name=pending["session_name"],
            display_name=display_name,
            username=getattr(me, "username", None),
            is_authorized=True,
        )
        await client.disconnect()
        self._pending_auth.pop(clean_phone, None)
        return {
            "status": "authorized",
            "message": "Account connected successfully.",
            "account": account,
        }

    async def _get_authorized_client(self, account_id: int) -> Any:
        account = self.db.get_account_raw(account_id)
        if not account:
            raise ValueError("Account not found.")
        if not account["is_authorized"]:
            raise ValueError("Account is not authorized yet.")

        client = self._active_clients.get(account_id)
        if client is None:
            resolved_session = _resolve_session_path(
                account.get("session_name", ""), account.get("phone", "")
            )
            if resolved_session != account.get("session_name"):
                logger.info(
                    "Auto-repaired moved session path for account %s -> %s",
                    account_id,
                    resolved_session,
                )
                self.db.update_session_name(account_id, resolved_session)
            client = self._client_factory(
                resolved_session, account["api_id"], account["api_hash"]
            )
            self._active_clients[account_id] = client

        if not client.is_connected():
            await client.connect()

        if not await client.is_user_authorized():
            raise ValueError("Telegram session expired. Please re-authenticate this account.")
        return client

    async def _resolve_entity(self, client: Any, target: str) -> Any:
        return await client.get_entity(_normalize_target(target))

    async def list_dialogs(self, account_id: int) -> List[Dict[str, Any]]:
        async with self._get_account_lock(account_id):
            client = await self._get_authorized_client(account_id)
            dialogs = await client.get_dialogs(limit=150)
        results: List[Dict[str, Any]] = []
        for d in dialogs:
            entity = d.entity
            if isinstance(entity, Channel):
                kind = "channel" if getattr(entity, "broadcast", False) else "supergroup"
                results.append(
                    {
                        "id": d.id,
                        "title": d.name or "Untitled",
                        "username": getattr(entity, "username", None),
                        "type": kind,
                        "participants_count": getattr(entity, "participants_count", None),
                    }
                )
            elif isinstance(entity, Chat):
                results.append(
                    {
                        "id": d.id,
                        "title": d.name or "Untitled Group",
                        "username": None,
                        "type": "group",
                        "participants_count": getattr(entity, "participants_count", None),
                    }
                )
        return results

    async def _ensure_connected(self, client: Any) -> None:
        if not client.is_connected():
            await client.connect()

    async def _call_with_retry(
        self,
        client: Any,
        coro_factory: Callable[[], Any],
        max_retries: int,
        auto_flood_wait: bool,
        max_flood_wait: int,
        stop_event: asyncio.Event,
        on_log: Callable[[str, str], None],
        on_retry: Callable[[], None],
        label: str,
    ) -> Any:
        """Execute a Telethon RPC call with FloodWait auto-wait and transient error retry."""
        attempt = 0
        while True:
            if stop_event.is_set():
                raise asyncio.CancelledError("Stopped by user")
            try:
                await self._ensure_connected(client)
                return await coro_factory()
            except FloodWaitError as exc:
                wait_sec = int(getattr(exc, "seconds", 30)) + 1
                if not auto_flood_wait or wait_sec > max_flood_wait:
                    raise
                on_retry()
                on_log(
                    "warning",
                    f"Rate limit (FloodWait) during {label}: waiting {wait_sec}s then resuming automatically...",
                )
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=wait_sec)
                    raise asyncio.CancelledError("Stopped during FloodWait")
                except asyncio.TimeoutError:
                    continue
            except TRANSIENT_ERRORS as exc:
                attempt += 1
                if attempt > max_retries:
                    raise
                on_retry()
                backoff = min(2 ** attempt, 20)
                on_log(
                    "warning",
                    f"Transient error ({type(exc).__name__}) during {label}. Reconnecting in {backoff}s (retry {attempt}/{max_retries})...",
                )
                with suppress(Exception):
                    await self._safe_disconnect(client)
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=backoff)
                    raise asyncio.CancelledError("Stopped during retry backoff")
                except asyncio.TimeoutError:
                    with suppress(Exception):
                        await client.connect()

    @staticmethod
    def _filter_and_serialize_user(
        user: Any,
        source_label: str,
        skip_bots: bool,
        skip_deleted: bool,
        require_username: bool,
        active_only: bool,
    ) -> Optional[Dict[str, Any]]:
        if not isinstance(user, User):
            return None
        if skip_bots and getattr(user, "bot", False):
            return None
        if skip_deleted and getattr(user, "deleted", False):
            return None
        username = getattr(user, "username", None)
        if require_username and not username:
            return None
        if active_only and not _is_user_active(user):
            return None
        return {
            "telegram_user_id": user.id,
            "access_hash": getattr(user, "access_hash", None),
            "username": username,
            "first_name": getattr(user, "first_name", None),
            "last_name": getattr(user, "last_name", None),
            "phone": getattr(user, "phone", None),
            "source_group": str(source_label),
            "is_bot": bool(getattr(user, "bot", False)),
            "status": "scraped",
        }

    def get_scrape_status(self) -> Dict[str, Any]:
        return {
            **self._scrape_state,
            "logs": list(self._scrape_state["logs"]),
            "preview": list(self._scrape_state["preview"]),
        }

    async def stop_scrape_job(self) -> Dict[str, Any]:
        if not self._scrape_state["running"]:
            return {"status": "idle", "message": "No active scrape job is running."}
        self._scrape_stop_event.set()
        self._append_scrape_log(
            "warning",
            "Stop requested. Saving current progress and stopping safely...",
        )
        return {"status": "stopping", "message": "Stop signal sent to active scrape job."}

    async def start_scrape_job(
        self,
        account_id: int,
        source_group: str,
        limit: int = 500,
        mode: str = "deep",
        skip_bots: bool = True,
        skip_deleted: bool = True,
        require_username: bool = False,
        active_only: bool = False,
        auto_flood_wait: bool = True,
        max_flood_wait: int = 120,
        max_retries: int = 5,
    ) -> Dict[str, Any]:
        async with self._scrape_lock:
            if self._scrape_state["running"]:
                raise ValueError("A scrape job is already running. Stop it before starting a new one.")

            account = self.db.get_account_raw(account_id)
            if not account:
                raise ValueError("Account not found.")
            if not account["is_authorized"]:
                raise ValueError("Account is not authorized yet.")

            self._scrape_stop_event.clear()
            shards_total = 1 + len(DEEP_SEARCH_SHARDS) if mode == "deep" else 1
            self._scrape_state = {
                "running": True,
                "account_id": account_id,
                "source_group": source_group,
                "source_label": source_group,
                "mode": mode,
                "target_limit": limit,
                "fetched": 0,
                "saved": 0,
                "duplicates": 0,
                "skipped": 0,
                "retries": 0,
                "errors": 0,
                "current_shard": "initial",
                "shards_done": 0,
                "shards_total": shards_total,
                "elapsed_sec": 0.0,
                "rate_per_sec": 0.0,
                "final_status": "running",
                "status_text": "Connecting to Telegram...",
                "logs": [],
                "preview": [],
            }
            limit_text = "ALL" if limit == 0 else str(limit)
            self._append_scrape_log(
                "info",
                f"Starting {mode.upper()} scrape from {source_group} (limit: {limit_text}, auto-retry: {max_retries})",
            )

            self._scrape_task = asyncio.create_task(
                self._run_scrape_job(
                    account=account,
                    source_group=source_group,
                    limit=limit,
                    mode=mode,
                    skip_bots=skip_bots,
                    skip_deleted=skip_deleted,
                    require_username=require_username,
                    active_only=active_only,
                    auto_flood_wait=auto_flood_wait,
                    max_flood_wait=max_flood_wait,
                    max_retries=max_retries,
                )
            )
            return self.get_scrape_status()

    async def _run_scrape_job(
        self,
        account: Dict[str, Any],
        source_group: str,
        limit: int,
        mode: str,
        skip_bots: bool,
        skip_deleted: bool,
        require_username: bool,
        active_only: bool,
        auto_flood_wait: bool,
        max_flood_wait: int,
        max_retries: int,
    ) -> None:
        final_status = "completed"
        started_at = time.monotonic()
        try:
            res = await self._scrape_core(
                account=account,
                source_group=source_group,
                limit=limit,
                mode=mode,
                skip_bots=skip_bots,
                skip_deleted=skip_deleted,
                require_username=require_username,
                active_only=active_only,
                auto_flood_wait=auto_flood_wait,
                max_flood_wait=max_flood_wait,
                max_retries=max_retries,
                stop_event=self._scrape_stop_event,
                track_state=True,
                return_members=False,
            )
            final_status = res["final_status"]
        except asyncio.CancelledError:
            final_status = "stopped"
            self._append_scrape_log(
                "warning",
                f"Scrape stopped by user. {self._scrape_state['saved']} members safely saved.",
            )
        except Exception as exc:
            final_status = "failed"
            self._scrape_state["errors"] += 1
            msg = _format_telegram_error(exc)
            self._append_scrape_log("error", f"Scrape aborted: {msg}")
        finally:
            elapsed = max(time.monotonic() - started_at, 0.001)
            saved = self._scrape_state["saved"]
            self._scrape_state["running"] = False
            self._scrape_state["elapsed_sec"] = round(elapsed, 2)
            self._scrape_state["rate_per_sec"] = round(saved / elapsed, 1)
            self._scrape_state["final_status"] = final_status
            self._scrape_state["status_text"] = f"Finished ({final_status}) — {saved} saved"

    async def scrape_members(
        self,
        account_id: int,
        source_group: str,
        limit: int = 500,
        mode: str = "deep",
        skip_bots: bool = True,
        skip_deleted: bool = True,
        require_username: bool = False,
        active_only: bool = False,
        auto_flood_wait: bool = True,
        max_flood_wait: int = 120,
        max_retries: int = 5,
    ) -> Dict[str, Any]:
        account = self.db.get_account_raw(account_id)
        if not account:
            raise ValueError("Account not found.")
        return await self._scrape_core(
            account=account,
            source_group=source_group,
            limit=limit,
            mode=mode,
            skip_bots=skip_bots,
            skip_deleted=skip_deleted,
            require_username=require_username,
            active_only=active_only,
            auto_flood_wait=auto_flood_wait,
            max_flood_wait=max_flood_wait,
            max_retries=max_retries,
            stop_event=asyncio.Event(),
            track_state=False,
            return_members=True,
        )

    async def _scrape_core(
        self,
        account: Dict[str, Any],
        source_group: str,
        limit: int,
        mode: str,
        skip_bots: bool,
        skip_deleted: bool,
        require_username: bool,
        active_only: bool,
        auto_flood_wait: bool,
        max_flood_wait: int,
        max_retries: int,
        stop_event: asyncio.Event,
        track_state: bool,
        return_members: bool,
    ) -> Dict[str, Any]:
        started_at = time.monotonic()
        seen_ids: Set[int] = set()
        extracted_preview: List[Dict[str, Any]] = []
        all_members: List[Dict[str, Any]] = []
        stats = {
            "fetched": 0,
            "saved": 0,
            "duplicates": 0,
            "skipped": 0,
            "retries": 0,
            "errors": 0,
        }
        final_status = "completed"
        source_label = source_group

        def log(level: str, msg: str) -> None:
            if track_state:
                self._append_scrape_log(level, msg)
            else:
                logger.info("[%s] %s", level, msg)

        def bump_retry() -> None:
            stats["retries"] += 1
            if track_state:
                self._scrape_state["retries"] = stats["retries"]

        def sync_metrics(status_text: Optional[str] = None, shard: Optional[str] = None) -> None:
            if not track_state:
                return
            elapsed = max(time.monotonic() - started_at, 0.001)
            self._scrape_state["fetched"] = stats["fetched"]
            self._scrape_state["saved"] = stats["saved"]
            self._scrape_state["duplicates"] = stats["duplicates"]
            self._scrape_state["skipped"] = stats["skipped"]
            self._scrape_state["retries"] = stats["retries"]
            self._scrape_state["errors"] = stats["errors"]
            self._scrape_state["elapsed_sec"] = round(elapsed, 2)
            self._scrape_state["rate_per_sec"] = round(stats["saved"] / elapsed, 1)
            if status_text is not None:
                self._scrape_state["status_text"] = status_text
            if shard is not None:
                self._scrape_state["current_shard"] = shard

        def flush_batch(batch: List[Dict[str, Any]]) -> None:
            if not batch:
                return
            saved_now = self.db.save_members(batch)
            stats["saved"] += saved_now
            if return_members:
                all_members.extend(batch)
            if track_state and len(self._scrape_state["preview"]) < 50:
                remaining = 50 - len(self._scrape_state["preview"])
                self._scrape_state["preview"].extend(batch[:remaining])
            elif len(extracted_preview) < 50:
                remaining = 50 - len(extracted_preview)
                extracted_preview.extend(batch[:remaining])
            batch.clear()
            sync_metrics()

        def handle_user(user: Any, batch: List[Dict[str, Any]]) -> bool:
            """Process one user. Returns True if target limit has been reached."""
            if not isinstance(user, User):
                return False
            stats["fetched"] += 1
            if user.id in seen_ids:
                stats["duplicates"] += 1
                return False
            record = self._filter_and_serialize_user(
                user=user,
                source_label=source_label,
                skip_bots=skip_bots,
                skip_deleted=skip_deleted,
                require_username=require_username,
                active_only=active_only,
            )
            if record is None:
                stats["skipped"] += 1
                return False
            seen_ids.add(user.id)
            batch.append(record)
            if track_state:
                label = (
                    f"@{record['username']}"
                    if record.get("username")
                    else f"{record.get('first_name') or 'User'} ({record['telegram_user_id']})"
                )
                log("success", f"Scraped {label} from {source_label}")
            if len(batch) >= SCRAPE_CHUNK_SIZE:
                flush_batch(batch)
            if limit > 0 and len(seen_ids) >= limit:
                return True
            return False

        async with self._get_account_lock(account["id"]):
            client = await self._get_authorized_client(account["id"])
            try:
                entity = await self._call_with_retry(
                    client=client,
                    coro_factory=lambda: self._resolve_entity(client, source_group),
                    max_retries=max_retries,
                    auto_flood_wait=auto_flood_wait,
                    max_flood_wait=max_flood_wait,
                    stop_event=stop_event,
                    on_log=log,
                    on_retry=bump_retry,
                    label="resolve target group",
                )
            except Exception as exc:
                raise ValueError(_format_telegram_error(exc)) from exc

            source_label = str(
                getattr(entity, "username", None)
                or getattr(entity, "title", None)
                or source_group
            )
            if track_state:
                self._scrape_state["source_label"] = source_label
            log("info", f"Connected to {source_label}. Starting member extraction...")

            use_fast_channel_rpc = isinstance(entity, Channel) and (
                isinstance(client, TelegramClient)
                or bool(getattr(client, "supports_fast_participants", False))
            )
            batch: List[Dict[str, Any]] = []

            if use_fast_channel_rpc:
                # Build shard plan: recent/initial pass, then optional a-z/0-9 deep shards
                shards: List[Tuple[str, Any]] = [("recent", ChannelParticipantsRecent())]
                if mode == "deep":
                    for ch in DEEP_SEARCH_SHARDS:
                        shards.append((f"search:{ch}", ChannelParticipantsSearch(ch)))

                if track_state:
                    self._scrape_state["shards_total"] = len(shards)

                stop_all_shards = False
                for shard_idx, (shard_name, participant_filter) in enumerate(shards):
                    if stop_event.is_set():
                        final_status = "stopped"
                        break
                    if limit > 0 and len(seen_ids) >= limit:
                        break

                    sync_metrics(
                        status_text=f"Scraping {source_label} [{shard_name}] — {stats['saved']} saved",
                        shard=shard_name,
                    )
                    offset = 0
                    while not stop_event.is_set():
                        if limit > 0 and len(seen_ids) >= limit:
                            break
                        try:
                            participants = await self._call_with_retry(
                                client=client,
                                coro_factory=lambda _f=participant_filter, _o=offset: client(
                                    GetParticipantsRequest(
                                        channel=entity,
                                        filter=_f,
                                        offset=_o,
                                        limit=SCRAPE_CHUNK_SIZE,
                                        hash=0,
                                    )
                                ),
                                max_retries=max_retries,
                                auto_flood_wait=auto_flood_wait,
                                max_flood_wait=max_flood_wait,
                                stop_event=stop_event,
                                on_log=log,
                                on_retry=bump_retry,
                                label=f"{shard_name} offset {offset}",
                            )
                        except asyncio.CancelledError:
                            final_status = "stopped"
                            break
                        except ChatAdminRequiredError as exc:
                            # Already saved members remain safe in SQLite
                            flush_batch(batch)
                            if stats["saved"] > 0:
                                stats["errors"] += 1
                                log(
                                    "warning",
                                    f"{_format_telegram_error(exc)} Keeping {stats['saved']} already-saved members.",
                                )
                                final_status = "partial"
                                break

                            log(
                                "warning",
                                "Member list is restricted (broadcast channel or hidden members). Trying linked discussion group & message history fallback...",
                            )

                            # Fallback 1: Broadcast channel linked discussion group (full paginated + deep shards)
                            fallback_entity = entity
                            if getattr(entity, "broadcast", False):
                                try:
                                    full = await client(GetFullChannelRequest(entity))
                                    linked_id = getattr(
                                        getattr(full, "full_chat", None),
                                        "linked_chat_id",
                                        None,
                                    )
                                    if linked_id:
                                        linked = await client.get_entity(linked_id)
                                        linked_name = (
                                            getattr(linked, "username", None)
                                            or getattr(linked, "title", None)
                                            or str(linked_id)
                                        )
                                        log(
                                            "info",
                                            f"Found linked discussion group '{linked_name}'. Extracting members from it...",
                                        )
                                        fallback_entity = linked
                                        linked_shards: List[Tuple[str, Any]] = [
                                            ("linked:recent", ChannelParticipantsRecent())
                                        ]
                                        if mode == "deep":
                                            for ch in DEEP_SEARCH_SHARDS:
                                                linked_shards.append(
                                                    (f"linked:{ch}", ChannelParticipantsSearch(ch))
                                                )
                                        linked_blocked = False
                                        for l_name, l_filter in linked_shards:
                                            if stop_event.is_set() or (limit > 0 and len(seen_ids) >= limit):
                                                break
                                            l_offset = 0
                                            while not stop_event.is_set():
                                                if limit > 0 and len(seen_ids) >= limit:
                                                    break
                                                try:
                                                    linked_res = await self._call_with_retry(
                                                        client=client,
                                                        coro_factory=lambda _f=l_filter, _o=l_offset: client(
                                                            GetParticipantsRequest(
                                                                channel=linked,
                                                                filter=_f,
                                                                offset=_o,
                                                                limit=SCRAPE_CHUNK_SIZE,
                                                                hash=0,
                                                            )
                                                        ),
                                                        max_retries=max_retries,
                                                        auto_flood_wait=auto_flood_wait,
                                                        max_flood_wait=max_flood_wait,
                                                        stop_event=stop_event,
                                                        on_log=log,
                                                        on_retry=bump_retry,
                                                        label=f"{l_name} offset {l_offset}",
                                                    )
                                                except ChatAdminRequiredError:
                                                    linked_blocked = True
                                                    log(
                                                        "warning",
                                                        f"Linked group '{linked_name}' also hides its member list. Switching to message history scan...",
                                                    )
                                                    break
                                                except Exception as l_exc:
                                                    log(
                                                        "warning",
                                                        f"Linked shard '{l_name}' error: {_format_telegram_error(l_exc)}",
                                                    )
                                                    break
                                                l_users = getattr(linked_res, "users", None) or []
                                                if not l_users:
                                                    break
                                                reached = False
                                                for u in l_users:
                                                    if handle_user(u, batch):
                                                        reached = True
                                                        break
                                                flush_batch(batch)
                                                l_offset += len(l_users)
                                                sync_metrics(
                                                    status_text=f"Scraping linked group '{linked_name}' [{l_name}] — {stats['saved']} saved",
                                                    shard=l_name,
                                                )
                                                if reached or len(l_users) < SCRAPE_CHUNK_SIZE:
                                                    break
                                            if linked_blocked:
                                                break
                                except Exception as fb_exc:
                                    logger.debug("Linked discussion group lookup failed: %s", fb_exc)

                            # Fallback 2: Extract active members from message history (deep scan until target limit reached)
                            if (limit == 0 or len(seen_ids) < limit) and not stop_event.is_set():
                                msg_limit = 50000
                                sync_metrics(
                                    status_text=f"Scanning messages in {source_label} (fallback) — {stats['saved']} saved",
                                    shard="messages",
                                )
                                log(
                                    "info",
                                    f"Scanning message history (up to {msg_limit} messages) until target limit is reached...",
                                )
                                try:
                                    scanned = 0
                                    async for msg in client.iter_messages(fallback_entity, limit=msg_limit):
                                        if stop_event.is_set():
                                            final_status = "stopped"
                                            break
                                        scanned += 1
                                        sender = getattr(msg, "sender", None)
                                        if isinstance(sender, User):
                                            if handle_user(sender, batch):
                                                break
                                        if track_state and scanned % 250 == 0:
                                            flush_batch(batch)
                                            sync_metrics(
                                                status_text=f"Scanning messages ({scanned} scanned) — {stats['saved']} saved"
                                            )
                                        if track_state and scanned % 1000 == 0:
                                            log(
                                                "info",
                                                f"Scanned {scanned} messages — {stats['saved']} unique active members saved so far...",
                                            )
                                    flush_batch(batch)
                                except Exception as msg_exc:
                                    logger.debug("Message history fallback failed: %s", msg_exc)

                            if stats["saved"] > 0:
                                log(
                                    "success",
                                    f"Fallback succeeded: extracted {stats['saved']} active members!",
                                )
                                final_status = "completed" if final_status != "stopped" else "stopped"
                                stop_all_shards = True
                                break

                            stats["errors"] += 1
                            raise ValueError(
                                "Telegram blocked member list access (Admin permissions required). "
                                "This group/channel either hides members or is a broadcast channel with no public discussion group/messages."
                            ) from exc
                        except Exception as exc:
                            stats["errors"] += 1
                            flush_batch(batch)
                            if shard_idx > 0 and mode == "deep":
                                log(
                                    "warning",
                                    f"Shard '{shard_name}' failed ({_format_telegram_error(exc)}). Skipping to next shard...",
                                )
                                break
                            if stats["saved"] > 0:
                                log(
                                    "warning",
                                    f"Stopped shard '{shard_name}' after error ({_format_telegram_error(exc)}). {stats['saved']} members already saved.",
                                )
                                final_status = "partial"
                                break
                            raise ValueError(_format_telegram_error(exc)) from exc

                        users = getattr(participants, "users", None) or []
                        if not users:
                            break

                        reached_limit = False
                        for user in users:
                            if handle_user(user, batch):
                                reached_limit = True
                                break

                        flush_batch(batch)
                        offset += len(users)
                        sync_metrics(
                            status_text=f"Scraping {source_label} [{shard_name}] — {stats['saved']} saved",
                        )

                        if reached_limit or len(users) < SCRAPE_CHUNK_SIZE:
                            break

                    if track_state:
                        self._scrape_state["shards_done"] = shard_idx + 1
                    if final_status == "partial" or stop_all_shards:
                        break
            else:
                # Basic Chat or custom/mock client: stream via iter_participants with incremental flush & retry
                sync_metrics(
                    status_text=f"Scraping {source_label} — {stats['saved']} saved",
                    shard="stream",
                )
                iter_limit = None if limit == 0 else limit
                try:
                    async for user in client.iter_participants(entity, limit=iter_limit):
                        if stop_event.is_set():
                            final_status = "stopped"
                            break
                        if handle_user(user, batch):
                            break
                        if track_state and stats["fetched"] % 50 == 0:
                            sync_metrics(
                                status_text=f"Scraping {source_label} — {stats['saved']} saved"
                            )
                except asyncio.CancelledError:
                    final_status = "stopped"
                except Exception as exc:
                    stats["errors"] += 1
                    flush_batch(batch)
                    if stats["saved"] > 0:
                        log(
                            "warning",
                            f"Interrupted after saving {stats['saved']} members: {_format_telegram_error(exc)}",
                        )
                        final_status = "partial"
                    else:
                        raise ValueError(_format_telegram_error(exc)) from exc
                if track_state:
                    self._scrape_state["shards_done"] = self._scrape_state["shards_total"]

            flush_batch(batch)

        elapsed = max(time.monotonic() - started_at, 0.001)
        rate = round(stats["saved"] / elapsed, 1)
        log(
            "success" if final_status == "completed" else "warning",
            f"Finished ({final_status}): {stats['saved']} saved, {stats['duplicates']} duplicates, "
            f"{stats['skipped']} filtered out, {stats['retries']} retries in {elapsed:.1f}s ({rate} members/s).",
        )

        self.db.add_job(
            job_type="scrape",
            account_phone=account["phone"],
            source_or_target=source_label,
            total_count=stats["fetched"],
            success_count=stats["saved"],
            failed_count=stats["errors"],
            status=final_status,
            details=(
                f"Mode: {mode} | Saved: {stats['saved']} | "
                f"Dup: {stats['duplicates']} | Retries: {stats['retries']} | {elapsed:.1f}s"
            ),
        )

        return {
            "source_group": source_label,
            "scraped_count": len(seen_ids),
            "saved_count": stats["saved"],
            "duplicates": stats["duplicates"],
            "skipped": stats["skipped"],
            "retries": stats["retries"],
            "errors": stats["errors"],
            "elapsed_sec": round(elapsed, 2),
            "rate_per_sec": rate,
            "final_status": final_status,
            "members": all_members if return_members else extracted_preview,
        }

    def get_invite_status(self) -> Dict[str, Any]:
        return {
            **self._invite_state,
            "logs": list(self._invite_state["logs"]),
        }

    async def stop_invite_job(self) -> Dict[str, Any]:
        if not self._invite_state["running"]:
            return {"status": "idle", "message": "No active invite job is running."}
        self._stop_event.set()
        self._append_log("warning", "Stop requested by user. Stopping immediately...")
        return {"status": "stopping", "message": "Stop signal sent to active invite job."}

    async def start_invite_job(
        self,
        account_id: int,
        target_group: str,
        source_group: Optional[str] = None,
        member_ids: Optional[List[int]] = None,
        max_invites: int = 20,
        daily_limit: int = 40,
        delay_min: float = 25.0,
        delay_max: float = 45.0,
        batch_rest_every: int = 10,
        skip_already_added: bool = True,
        safe_mode: bool = True,
    ) -> Dict[str, Any]:
        async with self._job_lock:
            if self._invite_state["running"]:
                raise ValueError("An auto-add job is already running. Stop it before starting a new one.")

            account = self.db.get_account_raw(account_id)
            if not account:
                raise ValueError("Account not found.")

            daily_used = self.db.get_daily_invite_count(account["phone"])
            last_rate_limit = self.db.get_last_rate_limit(account["phone"])
            if safe_mode and daily_used >= daily_limit:
                raise ValueError(
                    f"Safe Mode Protection: this account already added {daily_used}/{daily_limit} "
                    "members in the last 24 hours. Please rest this account to avoid Telegram Spam/Restriction, "
                    "or switch to another account."
                )

            effective_max = (
                min(max_invites, max(1, daily_limit - daily_used))
                if safe_mode
                else max_invites
            )

            if member_ids:
                candidates = self.db.get_members_by_ids(member_ids)
            else:
                candidates = self.db.list_members(
                    source_group=source_group,
                    status="scraped" if skip_already_added else None,
                    limit=effective_max,
                )

            if skip_already_added:
                candidates = [m for m in candidates if m.get("status") != "added"]

            candidates = candidates[:effective_max]
            if not candidates:
                raise ValueError("No eligible scraped members found to add.")

            if delay_max < delay_min:
                delay_max = delay_min

            self._stop_event.clear()
            self._invite_state = {
                "running": True,
                "account_id": account_id,
                "target_group": target_group,
                "total": len(candidates),
                "processed": 0,
                "success": 0,
                "skipped": 0,
                "failed": 0,
                "status_text": "Starting...",
                "logs": [],
            }
            self._append_log(
                "info",
                f"Starting auto-add job: {len(candidates)} members -> {target_group} "
                f"(delay {delay_min:.0f}-{delay_max:.0f}s | 24h used: {daily_used}/{daily_limit})",
            )
            if last_rate_limit:
                self._append_log(
                    "warning",
                    "Note: this account hit a rate limit within the last 24h. If Telegram blocks invites, rest until tomorrow.",
                )

            self._invite_task = asyncio.create_task(
                self._run_invite_loop(
                    account=account,
                    target_group=target_group,
                    candidates=candidates,
                    delay_min=delay_min,
                    delay_max=delay_max,
                    batch_rest_every=batch_rest_every if safe_mode else 0,
                )
            )
            return self.get_invite_status()

    async def _run_invite_loop(
        self,
        account: Dict[str, Any],
        target_group: str,
        candidates: List[Dict[str, Any]],
        delay_min: float,
        delay_max: float,
        batch_rest_every: int = 10,
    ) -> None:
        final_status = "completed"
        try:
            client = await self._get_authorized_client(account["id"])
            target_entity = await self._resolve_entity(client, target_group)
            target_label = getattr(target_entity, "title", None) or target_group
            self._invite_state["status_text"] = f"Adding members to {target_label}"

            for idx, member in enumerate(candidates):
                if self._stop_event.is_set():
                    final_status = "stopped"
                    self._append_log("warning", "Job stopped by user.")
                    break

                label = (
                    f"@{member['username']}"
                    if member.get("username")
                    else f"{member.get('first_name') or 'User'} ({member['telegram_user_id']})"
                )

                try:
                    async with self._get_account_lock(account["id"]):
                        user_entity = await self._resolve_member_peer(client, member)
                        if isinstance(target_entity, Channel):
                            await client(InviteToChannelRequest(target_entity, [user_entity]))
                        elif isinstance(target_entity, Chat):
                            await client(
                                AddChatUserRequest(
                                    chat_id=target_entity.id,
                                    user_id=user_entity,
                                    fwd_limit=50,
                                )
                            )
                        else:
                            await client(InviteToChannelRequest(target_entity, [user_entity]))

                    self._invite_state["success"] += 1
                    self.db.update_member_status(member["id"], "added")
                    self._append_log("success", f"Added {label} to {target_label}")

                except UserAlreadyParticipantError:
                    self._invite_state["skipped"] += 1
                    self.db.update_member_status(member["id"], "already_in_group")
                    self._append_log("info", f"Skipped {label}: already in target group/channel")

                except (
                    UserPrivacyRestrictedError,
                    UserNotMutualContactError,
                    UserChannelsTooMuchError,
                    UserIdInvalidError,
                ) as exc:
                    self._invite_state["skipped"] += 1
                    self.db.update_member_status(member["id"], "restricted")
                    self._append_log("warning", f"Skipped {label}: {type(exc).__name__}")

                except FloodWaitError as exc:
                    wait_sec = int(getattr(exc, "seconds", 60))
                    self._invite_state["failed"] += 1
                    final_status = "rate_limited"
                    self._append_log(
                        "error",
                        f"Telegram FloodWaitError ({wait_sec}s required). Stopping safely to protect account.",
                    )
                    break

                except PeerFloodError:
                    self._invite_state["failed"] += 1
                    final_status = "rate_limited"
                    self._append_log(
                        "error",
                        "Telegram PeerFloodError: account temporarily restricted from inviting. Stopping safely.",
                    )
                    break

                except ChatAdminRequiredError:
                    self._invite_state["failed"] += 1
                    final_status = "failed"
                    self._append_log(
                        "error",
                        "ChatAdminRequiredError: connected account must be an admin with invite permissions.",
                    )
                    break

                except TRANSIENT_ERRORS as exc:
                    self._invite_state["failed"] += 1
                    self._append_log(
                        "warning",
                        f"Network error for {label} ({type(exc).__name__}). Reconnecting before continuing...",
                    )
                    with suppress(Exception):
                        await self._safe_disconnect(client)
                        await client.connect()

                except Exception as exc:
                    self._invite_state["failed"] += 1
                    self._append_log("error", f"Failed for {label}: {_format_telegram_error(exc)}")

                finally:
                    self._invite_state["processed"] += 1

                # Interruptible wait between invites (with extra cooling break every N added members)
                if idx < len(candidates) - 1 and not self._stop_event.is_set():
                    added_so_far = self._invite_state["success"]
                    if (
                        batch_rest_every > 0
                        and added_so_far > 0
                        and added_so_far % batch_rest_every == 0
                        and self._invite_state["processed"] == added_so_far + self._invite_state["skipped"] + self._invite_state["failed"]
                    ):
                        delay = random.uniform(60.0, 120.0)
                        self._invite_state["status_text"] = (
                            f"Safe Mode cooling break ({delay:.0f}s) after {added_so_far} invites..."
                        )
                        self._append_log(
                            "info",
                            f"Safe Mode: cooling break for {delay:.0f}s to protect account from Telegram limits...",
                        )
                    else:
                        delay = random.uniform(delay_min, delay_max)
                        self._invite_state["status_text"] = f"Waiting {delay:.1f}s before next invite..."
                    try:
                        await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
                        final_status = "stopped"
                        self._append_log("warning", "Job stopped by user.")
                        break
                    except asyncio.TimeoutError:
                        pass

        except asyncio.CancelledError:
            final_status = "stopped"
            self._append_log("warning", "Invite task cancelled.")
        except Exception as exc:
            final_status = "failed"
            self._append_log("error", f"Job aborted: {exc}")
        finally:
            self._invite_state["running"] = False
            self._invite_state["status_text"] = f"Finished ({final_status})"
            self.db.add_job(
                job_type="invite",
                account_phone=account["phone"],
                source_or_target=target_group,
                total_count=self._invite_state["total"],
                success_count=self._invite_state["success"],
                failed_count=self._invite_state["failed"],
                status=final_status,
                details=(
                    f"Success: {self._invite_state['success']}, "
                    f"Skipped: {self._invite_state['skipped']}, "
                    f"Failed: {self._invite_state['failed']}"
                ),
            )

    @staticmethod
    async def _resolve_member_peer(client: Any, member: Dict[str, Any]) -> Any:
        if member.get("access_hash") is not None:
            return InputPeerUser(
                user_id=int(member["telegram_user_id"]),
                access_hash=int(member["access_hash"]),
            )
        if member.get("username"):
            return await client.get_input_entity(member["username"])
        return await client.get_input_entity(int(member["telegram_user_id"]))
