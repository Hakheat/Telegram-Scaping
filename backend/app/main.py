"""FastAPI application for Telegram Member Manager."""

import base64
import csv
import io
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

logger = logging.getLogger(__name__)

from .config import CORS_ORIGINS
from .database import Database
from .excel_export import (
    build_xlsx_bytes,
    parse_ids_from_text,
    parse_ids_from_xlsx_bytes,
)
from .schemas import (
    ImportMembersRequest,
    InviteStartRequest,
    ScrapeRequest,
    SendCodeRequest,
    VerifyCodeRequest,
)
from .telegram_service import TelegramService


def create_app(
    db: Optional[Database] = None,
    telegram_service: Optional[TelegramService] = None,
) -> FastAPI:
    database = db or Database()
    tg_service = telegram_service or TelegramService(database)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        await tg_service.shutdown()

    app = FastAPI(
        title="TeleFlow — Telegram Member Manager API",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception):
        logger.exception("Unhandled backend error: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error. Check backend logs for details."},
        )

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "stats": database.get_stats()}

    # --- Accounts & Authentication ---

    @app.get("/api/accounts")
    async def list_accounts():
        return {"accounts": database.list_accounts()}

    @app.post("/api/accounts/send-code")
    async def send_code(payload: SendCodeRequest):
        try:
            return await tg_service.send_code(
                phone=payload.phone,
                api_id=payload.api_id,
                api_hash=payload.api_hash,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/accounts/verify-code")
    async def verify_code(payload: VerifyCodeRequest):
        try:
            return await tg_service.verify_code(
                phone=payload.phone,
                code=payload.code,
                password=payload.password,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/accounts/{account_id}")
    async def delete_account(account_id: int):
        await tg_service.disconnect_account(account_id)
        deleted = database.delete_account(account_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Account not found.")
        return {"deleted": True}

    # --- Dialogs (Groups & Channels) ---

    @app.get("/api/dialogs")
    async def list_dialogs(account_id: int = Query(..., gt=0)):
        try:
            dialogs = await tg_service.list_dialogs(account_id)
            return {"dialogs": dialogs}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    # --- Scrape Members ---

    @app.post("/api/scrape")
    async def scrape_members(payload: ScrapeRequest):
        try:
            return await tg_service.scrape_members(
                account_id=payload.account_id,
                source_group=payload.source_group,
                limit=payload.limit,
                mode=payload.mode,
                skip_bots=payload.skip_bots,
                skip_deleted=payload.skip_deleted,
                require_username=payload.require_username,
                active_only=payload.active_only,
                auto_flood_wait=payload.auto_flood_wait,
                max_flood_wait=payload.max_flood_wait,
                max_retries=payload.max_retries,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/scrape/start")
    async def start_scrape(payload: ScrapeRequest):
        try:
            return await tg_service.start_scrape_job(
                account_id=payload.account_id,
                source_group=payload.source_group,
                limit=payload.limit,
                mode=payload.mode,
                skip_bots=payload.skip_bots,
                skip_deleted=payload.skip_deleted,
                require_username=payload.require_username,
                active_only=payload.active_only,
                auto_flood_wait=payload.auto_flood_wait,
                max_flood_wait=payload.max_flood_wait,
                max_retries=payload.max_retries,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/scrape/stop")
    async def stop_scrape():
        return await tg_service.stop_scrape_job()

    @app.get("/api/scrape/status")
    async def scrape_status():
        return tg_service.get_scrape_status()

    # --- Scraped Members Directory ---

    @app.get("/api/members")
    async def list_members(
        source_group: Optional[str] = None,
        search: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = Query(default=500, ge=1, le=2000),
    ):
        members = database.list_members(
            source_group=source_group,
            search=search,
            status=status,
            limit=limit,
        )
        return {
            "members": members,
            "source_groups": database.list_source_groups(),
        }

    @app.get("/api/members/export")
    async def export_members_csv(source_group: Optional[str] = None):
        members = database.list_members(source_group=source_group, limit=50000)
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(
            [
                "id",
                "telegram_user_id",
                "username",
                "first_name",
                "last_name",
                "source_group",
                "status",
                "scraped_at",
            ]
        )
        for m in members:
            writer.writerow(
                [
                    m["id"],
                    m["telegram_user_id"],
                    m["username"] or "",
                    m["first_name"] or "",
                    m["last_name"] or "",
                    m["source_group"],
                    m["status"],
                    m["scraped_at"],
                ]
            )
        buffer.seek(0)
        return StreamingResponse(
            iter([buffer.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=scraped_members.csv"},
        )

    @app.get("/api/members/export-excel")
    async def export_members_excel(
        source_group: Optional[str] = None,
        search: Optional[str] = None,
        status: Optional[str] = None,
        ids_only: bool = Query(default=False),
    ):
        members = database.list_members(
            source_group=source_group,
            search=search,
            status=status,
            limit=50000,
        )
        if ids_only:
            headers = ["User ID", "Username", "Source Group"]
            rows = [
                [
                    str(m["telegram_user_id"]),
                    f"@{m['username']}" if m.get("username") else "",
                    m["source_group"],
                ]
                for m in members
            ]
            widths = [20, 24, 28]
            filename = "telegram_user_ids.xlsx"
            sheet_name = "User IDs"
        else:
            headers = [
                "User ID",
                "Username",
                "First Name",
                "Last Name",
                "Source Group",
                "Status",
                "Scraped At",
            ]
            rows = [
                [
                    str(m["telegram_user_id"]),
                    f"@{m['username']}" if m.get("username") else "",
                    m.get("first_name") or "",
                    m.get("last_name") or "",
                    m["source_group"],
                    m["status"],
                    m["scraped_at"],
                ]
                for m in members
            ]
            widths = [20, 22, 20, 20, 28, 16, 26]
            filename = "telegram_members.xlsx"
            sheet_name = "Members"

        xlsx_bytes = build_xlsx_bytes(
            headers=headers,
            rows=rows,
            sheet_name=sheet_name,
            col_widths=widths,
        )
        return StreamingResponse(
            iter([xlsx_bytes]),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.delete("/api/members")
    async def clear_members(source_group: Optional[str] = None):
        removed = database.clear_members(source_group=source_group)
        return {"removed": removed}

    @app.post("/api/members/import")
    async def import_members(payload: ImportMembersRequest):
        if not payload.content_base64 and not (payload.raw_ids and payload.raw_ids.strip()):
            raise HTTPException(
                status_code=400,
                detail="Please upload an Excel/CSV file or paste at least one Telegram User ID.",
            )

        try:
            if payload.content_base64:
                raw_b64 = payload.content_base64
                if "," in raw_b64 and raw_b64.startswith("data:"):
                    raw_b64 = raw_b64.split(",", 1)[1]
                file_bytes = base64.b64decode(raw_b64)
                if len(file_bytes) > 10 * 1024 * 1024:
                    raise ValueError("File is too large (max 10 MB).")
                ext = Path(payload.filename or "").suffix.lower()
                if ext == ".xlsx" or file_bytes[:2] == b"PK":
                    parsed, duplicates, invalid = parse_ids_from_xlsx_bytes(file_bytes)
                else:
                    text = file_bytes.decode("utf-8-sig", errors="replace")
                    parsed, duplicates, invalid = parse_ids_from_text(text)
                default_label = (
                    f"Imported: {Path(payload.filename).stem}"
                    if payload.filename
                    else "Imported Excel"
                )
            else:
                parsed, duplicates, invalid = parse_ids_from_text(payload.raw_ids or "")
                default_label = "Imported IDs"
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Could not read imported file: {exc}",
            ) from exc

        if not parsed:
            raise HTTPException(
                status_code=400,
                detail="No valid Telegram User IDs found. Ensure IDs are 5–15 digit numbers.",
            )

        source_label = (payload.source_group or default_label).strip()[:120]
        user_ids = [int(item["telegram_user_id"]) for item in parsed]
        existing_meta = database.lookup_member_metadata(user_ids)

        records = []
        matched_existing = 0
        for item in parsed:
            uid = int(item["telegram_user_id"])
            meta = existing_meta.get(uid, {})
            if meta.get("access_hash") is not None:
                matched_existing += 1
            records.append(
                {
                    "telegram_user_id": uid,
                    "access_hash": meta.get("access_hash"),
                    "username": item.get("username") or meta.get("username"),
                    "first_name": meta.get("first_name"),
                    "last_name": meta.get("last_name"),
                    "phone": meta.get("phone"),
                    "source_group": source_label,
                    "is_bot": False,
                    "status": "scraped",
                }
            )

        saved_count = database.save_members(records)
        return {
            "source_group": source_label,
            "imported_count": saved_count,
            "duplicates": duplicates,
            "invalid_count": invalid,
            "matched_existing": matched_existing,
            "source_groups": database.list_source_groups(),
        }

    # --- Auto-Add / Invite Members ---

    @app.post("/api/invite/start")
    async def start_invite(payload: InviteStartRequest):
        try:
            return await tg_service.start_invite_job(
                account_id=payload.account_id,
                target_group=payload.target_group,
                source_group=payload.source_group,
                member_ids=payload.member_ids,
                max_invites=payload.max_invites,
                daily_limit=payload.daily_limit,
                delay_min=payload.delay_min,
                delay_max=payload.delay_max,
                batch_rest_every=payload.batch_rest_every,
                skip_already_added=payload.skip_already_added,
                safe_mode=payload.safe_mode,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/api/invite/safety")
    async def invite_safety(account_id: int = Query(..., gt=0)):
        from datetime import datetime, timedelta, timezone

        account = database.get_account_raw(account_id)
        if not account:
            raise HTTPException(status_code=404, detail="Account not found.")
        daily_used = database.get_daily_invite_count(account["phone"])
        last_rate_limit = database.get_last_rate_limit(account["phone"])
        oldest_invite = database.get_oldest_daily_invite(account["phone"])

        now = datetime.now(timezone.utc)
        anchor_ts = last_rate_limit or (oldest_invite if daily_used >= 40 else None)
        cooldown_until = None
        cooldown_seconds = 0
        if anchor_ts:
            try:
                parsed = datetime.fromisoformat(anchor_ts)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                target = parsed + timedelta(hours=24)
                remaining = int((target - now).total_seconds())
                if remaining > 0:
                    cooldown_until = target.isoformat()
                    cooldown_seconds = remaining
            except ValueError:
                pass

        return {
            "account_id": account_id,
            "daily_used": daily_used,
            "recommended_daily_limit": 40,
            "last_rate_limit": last_rate_limit,
            "cooldown_until": cooldown_until,
            "cooldown_seconds": cooldown_seconds,
        }

    @app.post("/api/invite/stop")
    async def stop_invite():
        return await tg_service.stop_invite_job()

    @app.get("/api/invite/status")
    async def invite_status():
        return tg_service.get_invite_status()

    # --- Job History ---

    @app.get("/api/jobs")
    async def list_jobs(limit: int = Query(default=50, ge=1, le=200)):
        return {"jobs": database.list_jobs(limit=limit)}

    return app


app = create_app()
