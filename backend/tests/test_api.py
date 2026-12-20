"""Comprehensive tests for the Telegram Member Manager FastAPI backend."""

import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from telethon.errors import (
    ChatAdminRequiredError,
    FloodWaitError,
    SessionPasswordNeededError,
    UserAlreadyParticipantError,
    UserPrivacyRestrictedError,
)
from telethon.tl.functions.channels import GetParticipantsRequest
from telethon.tl.types import (
    Channel,
    Chat,
    User,
    UserStatusLastMonth,
    UserStatusOnline,
    UserStatusRecently,
)

from app.database import Database
from app.main import create_app
from app.telegram_service import TelegramService, _normalize_target


class FakeClient:
    """In-memory fake Telethon client for testing."""

    def __init__(self, _session_path: str, _api_id: int, _api_hash: str) -> None:
        self._connected = False
        self._authorized = False
        self.require_2fa = False
        self.connect = AsyncMock(side_effect=self._do_connect)
        self.disconnect = AsyncMock(side_effect=self._do_disconnect)
        self.is_connected = lambda: self._connected
        self.is_user_authorized = AsyncMock(side_effect=lambda: self._authorized)
        self.send_code_request = AsyncMock(
            return_value=SimpleNamespace(phone_code_hash="hash_123")
        )
        self.sign_in = AsyncMock(side_effect=self._do_sign_in)
        self.get_me = AsyncMock(
            return_value=SimpleNamespace(
                id=999,
                first_name="Demo",
                last_name="User",
                username="demouser",
            )
        )
        self.get_dialogs = AsyncMock(
            return_value=[
                SimpleNamespace(
                    id=-100123,
                    name="Demo Supergroup",
                    entity=Channel(
                        id=123,
                        title="Demo Supergroup",
                        photo=None,
                        date=None,
                        broadcast=False,
                        username="demo_supergroup",
                    ),
                ),
                SimpleNamespace(
                    id=456,
                    name="Basic Group",
                    entity=Chat(
                        id=456,
                        title="Basic Group",
                        photo=None,
                        participants_count=12,
                        date=None,
                        version=1,
                    ),
                ),
            ]
        )
        self.get_entity = AsyncMock(side_effect=self._do_get_entity)
        self.get_input_entity = AsyncMock(return_value=SimpleNamespace(user_id=101))
        self.invite_calls = 0
        self.invite_side_effects = []
        self.call_handler = None

    async def _do_connect(self):
        self._connected = True

    async def _do_disconnect(self):
        self._connected = False

    async def _do_sign_in(self, **kwargs):
        if self.require_2fa and "password" not in kwargs:
            raise SessionPasswordNeededError(request=None)
        self._authorized = True
        return await self.get_me()

    async def _do_get_entity(self, target):
        return Channel(
            id=55555,
            title=str(target),
            photo=None,
            date=None,
            broadcast=False,
        )

    async def iter_participants(self, _entity, limit=200):
        users = [
            User(id=101, access_hash=111, first_name="Alice", last_name="A", username="alice_a", bot=False, deleted=False),
            User(id=102, access_hash=222, first_name="Bob", last_name="B", username="bob_b", bot=False, deleted=False),
            User(id=103, access_hash=333, first_name="NoUser", username=None, bot=False, deleted=False),
            User(id=104, access_hash=444, first_name="HelperBot", username="helper_bot", bot=True, deleted=False),
            User(id=105, access_hash=555, first_name=None, username=None, bot=False, deleted=True),
        ]
        for u in users[:limit]:
            yield u

    async def __call__(self, _request):
        if self.call_handler is not None:
            return await self.call_handler(_request)
        self.invite_calls += 1
        if self.invite_side_effects:
            effect = self.invite_side_effects.pop(0)
            if isinstance(effect, Exception):
                raise effect
        return True


def _wait_for_invite_finish(client: TestClient, timeout: float = 5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = client.get("/api/invite/status").json()
        if not status["running"]:
            return status
        time.sleep(0.05)
    raise AssertionError("Invite job did not finish within timeout")


@pytest.fixture()
def client_and_db(tmp_path):
    db = Database(tmp_path / "test.db")
    fake = FakeClient("session", 12345, "abcdef123456")
    service = TelegramService(db, client_factory=lambda s, i, h: fake)
    app = create_app(db=db, telegram_service=service)
    with TestClient(app) as client:
        yield client, db, fake


def test_normalize_target_formats():
    assert _normalize_target("  @mygroup ") == "@mygroup"
    assert _normalize_target("https://t.me/my_channel") == "@my_channel"
    assert _normalize_target("t.me/another_group") == "@another_group"
    assert _normalize_target("https://t.me/s/public_chan") == "@public_chan"
    assert _normalize_target("https://t.me/my_channel/42") == "@my_channel"
    assert _normalize_target("https://t.me/+AbCdEf123") == "https://t.me/+AbCdEf123"
    assert _normalize_target("t.me/joinchat/XYZ_99") == "https://t.me/joinchat/XYZ_99"
    assert _normalize_target("-100123456789") == -100123456789


def test_health_endpoint(client_and_db):
    client, _db, _fake = client_and_db
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["stats"]["authorized_accounts"] == 0


def test_send_code_rejects_missing_country_code(client_and_db):
    client, _db, _fake = client_and_db
    resp = client.post(
        "/api/accounts/send-code",
        json={"phone": "0962564497", "api_id": 123456, "api_hash": "0123456789abcdef"},
    )
    assert resp.status_code == 400
    assert "+855" in resp.json()["detail"]


def test_auth_2fa_dialogs_and_delete(client_and_db):
    client, _db, fake = client_and_db
    fake.require_2fa = True

    resp = client.post(
        "/api/accounts/send-code",
        json={"phone": "+85512345678", "api_id": 123456, "api_hash": "0123456789abcdef"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "code_sent"

    # First verify without password requests 2FA
    resp = client.post(
        "/api/accounts/verify-code",
        json={"phone": "+85512345678", "code": "12345"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "password_required"

    # Verify with 2FA password succeeds
    resp = client.post(
        "/api/accounts/verify-code",
        json={"phone": "+85512345678", "code": "12345", "password": "secret"},
    )
    assert resp.status_code == 200
    account = resp.json()["account"]
    account_id = account["id"]
    assert "api_hash" not in account
    assert account["api_hash_masked"].startswith("0123")

    # Dialogs endpoint
    dialogs_resp = client.get(f"/api/dialogs?account_id={account_id}")
    assert dialogs_resp.status_code == 200
    dialogs = dialogs_resp.json()["dialogs"]
    assert len(dialogs) == 2
    assert dialogs[0]["type"] == "supergroup"
    assert dialogs[1]["type"] == "group"

    # Delete disconnects client cleanly
    del_resp = client.delete(f"/api/accounts/{account_id}")
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True
    assert client.delete(f"/api/accounts/{account_id}").status_code == 404


def test_scrape_filter_export_and_clear(client_and_db):
    client, _db, fake = client_and_db

    client.post(
        "/api/accounts/send-code",
        json={"phone": "+85512345678", "api_id": 123456, "api_hash": "0123456789abcdef"},
    )
    account_id = client.post(
        "/api/accounts/verify-code",
        json={"phone": "+85512345678", "code": "12345"},
    ).json()["account"]["id"]

    # Scrape requiring username filters out bots, deleted, and NoUser
    fake._authorized = True
    resp = client.post(
        "/api/scrape",
        json={
            "account_id": account_id,
            "source_group": "https://t.me/test_source_group",
            "limit": 50,
            "skip_bots": True,
            "skip_deleted": True,
            "require_username": True,
        },
    )
    assert resp.status_code == 200
    assert resp.json()["scraped_count"] == 2

    csv_resp = client.get("/api/members/export")
    assert csv_resp.status_code == 200
    assert "alice_a" in csv_resp.text

    del_resp = client.delete("/api/members")
    assert del_resp.status_code == 200
    assert del_resp.json()["removed"] == 2


def test_invite_job_error_handling_and_floodwait(client_and_db):
    client, db, fake = client_and_db

    client.post(
        "/api/accounts/send-code",
        json={"phone": "+85512345678", "api_id": 123456, "api_hash": "0123456789abcdef"},
    )
    account_id = client.post(
        "/api/accounts/verify-code",
        json={"phone": "+85512345678", "code": "12345"},
    ).json()["account"]["id"]

    db.save_members(
        [
            {"telegram_user_id": 1, "access_hash": 11, "username": "u1", "source_group": "g1"},
            {"telegram_user_id": 2, "access_hash": 22, "username": "u2", "source_group": "g1"},
            {"telegram_user_id": 3, "access_hash": 33, "username": "u3", "source_group": "g1"},
            {"telegram_user_id": 4, "access_hash": 44, "username": "u4", "source_group": "g1"},
        ]
    )

    flood_exc = FloodWaitError(request=None, capture=120)
    fake.invite_side_effects = [
        True,  # added
        UserAlreadyParticipantError(request=None),  # skipped
        UserPrivacyRestrictedError(request=None),  # skipped
        flood_exc,  # rate limited stop
    ]

    start_resp = client.post(
        "/api/invite/start",
        json={
            "account_id": account_id,
            "target_group": "@target_channel",
            "max_invites": 10,
            "delay_min": 2,
            "delay_max": 2,
        },
    )
    assert start_resp.status_code == 200

    # Wait briefly then trigger instant stop test or let it hit FloodWait
    # Here we test immediate stop works cleanly while waiting
    time.sleep(0.15)
    stop_resp = client.post("/api/invite/stop")
    assert stop_resp.status_code == 200
    assert stop_resp.json()["status"] in ("stopping", "idle")

    final = _wait_for_invite_finish(client)
    assert final["running"] is False
    assert final["processed"] >= 1

    jobs = client.get("/api/jobs").json()["jobs"]
    assert len(jobs) >= 1
    assert jobs[0]["job_type"] == "invite"
    assert jobs[0]["status"] in ("stopped", "rate_limited")


def _wait_for_scrape_finish(client: TestClient, timeout: float = 10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = client.get("/api/scrape/status").json()
        if not status["running"]:
            return status
        time.sleep(0.05)
    raise AssertionError("Scrape job did not finish within timeout")


def test_background_scrape_deep_dedup_and_retry(tmp_path):
    """Verify fast GetParticipantsRequest, deep shard dedup, active_only filter, and transient error retry."""
    db = Database(tmp_path / "scrape_retry.db")
    fake = FakeClient("session", 12345, "abcdef123456")
    fake.supports_fast_participants = True

    calls = {"count": 0}
    user_online = User(
        id=201, access_hash=1, first_name="ActiveOne", username="active1",
        bot=False, deleted=False, status=UserStatusOnline(expires=None),
    )
    user_recent = User(
        id=202, access_hash=2, first_name="RecentTwo", username="recent2",
        bot=False, deleted=False, status=UserStatusRecently(),
    )
    user_old = User(
        id=203, access_hash=3, first_name="OldThree", username="old3",
        bot=False, deleted=False, status=UserStatusLastMonth(),
    )

    async def smart_call(request):
        if isinstance(request, GetParticipantsRequest):
            calls["count"] += 1
            if calls["count"] == 1:
                raise ConnectionError("Simulated mid-way disconnect")
            # Initial recent shard returns user_online + user_old
            if request.filter.__class__.__name__ == "ChannelParticipantsRecent":
                return SimpleNamespace(users=[user_online, user_old])
            # Search shards return duplicate user_online + new user_recent
            return SimpleNamespace(users=[user_online, user_recent])
        return True

    fake.call_handler = smart_call
    service = TelegramService(db, client_factory=lambda s, i, h: fake)
    app = create_app(db=db, telegram_service=service)

    with TestClient(app) as client:
        client.post(
            "/api/accounts/send-code",
            json={"phone": "+85512345678", "api_id": 123456, "api_hash": "0123456789abcdef"},
        )
        account_id = client.post(
            "/api/accounts/verify-code",
            json={"phone": "+85512345678", "code": "12345"},
        ).json()["account"]["id"]
        fake._authorized = True

        start = client.post(
            "/api/scrape/start",
            json={
                "account_id": account_id,
                "source_group": "@deep_group",
                "limit": 10,
                "mode": "deep",
                "active_only": True,
                "max_retries": 3,
            },
        )
        assert start.status_code == 200
        assert start.json()["running"] is True

        final = _wait_for_scrape_finish(client, timeout=10.0)
        assert final["final_status"] == "completed"
        assert final["saved"] == 2  # user_online & user_recent (user_old filtered out)
        assert final["duplicates"] >= 1
        assert final["retries"] >= 1
        assert db.count_members() == 2


def test_scrape_partial_save_on_midway_error(tmp_path):
    """Verify already-fetched members stay saved if an error occurs mid-way."""
    db = Database(tmp_path / "scrape_partial.db")
    fake = FakeClient("session", 12345, "abcdef123456")
    fake.supports_fast_participants = True

    batch_one = [
        User(id=i, access_hash=i, first_name=f"U{i}", username=f"u{i}", bot=False, deleted=False)
        for i in range(1, 201)
    ]

    async def failing_second_batch(request):
        if isinstance(request, GetParticipantsRequest):
            if request.offset == 0:
                return SimpleNamespace(users=batch_one)
            raise ChatAdminRequiredError(request=None)
        return True

    fake.call_handler = failing_second_batch
    service = TelegramService(db, client_factory=lambda s, i, h: fake)
    app = create_app(db=db, telegram_service=service)

    with TestClient(app) as client:
        client.post(
            "/api/accounts/send-code",
            json={"phone": "+85512345678", "api_id": 123456, "api_hash": "0123456789abcdef"},
        )
        account_id = client.post(
            "/api/accounts/verify-code",
            json={"phone": "+85512345678", "code": "12345"},
        ).json()["account"]["id"]
        fake._authorized = True

        resp = client.post(
            "/api/scrape",
            json={
                "account_id": account_id,
                "source_group": "@big_group",
                "limit": 500,
                "mode": "fast",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["final_status"] == "partial"
        assert data["saved_count"] == 200
        assert db.count_members() == 200


def test_resolve_moved_session_path_auto_heals_db(tmp_path, monkeypatch):
    """Verify a stale session_name from a renamed/moved project folder resolves to SESSIONS_DIR."""
    from pathlib import Path
    import app.telegram_service as tg_mod

    sessions_dir = tmp_path / "sessions"
    sessions_dir.mkdir()
    real_session_file = sessions_dir / "session_855962564497.session"
    real_session_file.write_bytes(b"")

    monkeypatch.setattr(tg_mod, "SESSIONS_DIR", sessions_dir)

    db = Database(tmp_path / "moved.db")
    acc = db.upsert_account(
        phone="+855962564497",
        api_id=12345,
        api_hash="abcdef1234567890",
        session_name=r"C:\nonexistent\OLD FOLDER\backend\data\sessions\session_855962564497",
        display_name="Test",
        is_authorized=True,
    )

    seen_paths = []
    fake = FakeClient("session", 12345, "abcdef1234567890")
    fake._authorized = True

    def factory(session_path, api_id, api_hash):
        seen_paths.append(session_path)
        return fake

    service = TelegramService(db, client_factory=factory)
    app = create_app(db=db, telegram_service=service)

    with TestClient(app) as client:
        resp = client.get(f"/api/dialogs?account_id={acc['id']}")
        assert resp.status_code == 200

    expected = str(sessions_dir / "session_855962564497")
    assert seen_paths == [expected]
    assert db.get_account_raw(acc["id"])["session_name"] == expected


def test_scrape_hidden_members_falls_back_to_message_history(tmp_path):
    """Verify ChatAdminRequiredError falls back to scanning message senders and saves active members."""
    db = Database(tmp_path / "fallback.db")
    fake = FakeClient("session", 12345, "abcdef123456")
    fake.supports_fast_participants = True

    sender_a = User(id=301, access_hash=1, first_name="MsgA", username="msga", bot=False, deleted=False)
    sender_b = User(id=302, access_hash=2, first_name="MsgB", username="msgb", bot=False, deleted=False)

    async def block_participants(request):
        if isinstance(request, GetParticipantsRequest):
            raise ChatAdminRequiredError(request=None)
        return True

    async def fake_iter_messages(_entity, limit=100):
        for s in (sender_a, sender_b, sender_a):
            yield SimpleNamespace(sender=s)

    fake.call_handler = block_participants
    fake.iter_messages = fake_iter_messages

    service = TelegramService(db, client_factory=lambda s, i, h: fake)
    app = create_app(db=db, telegram_service=service)

    with TestClient(app) as client:
        client.post(
            "/api/accounts/send-code",
            json={"phone": "+85512345678", "api_id": 123456, "api_hash": "0123456789abcdef"},
        )
        account_id = client.post(
            "/api/accounts/verify-code",
            json={"phone": "+85512345678", "code": "12345"},
        ).json()["account"]["id"]
        fake._authorized = True

        resp = client.post(
            "/api/scrape",
            json={
                "account_id": account_id,
                "source_group": "@hidden_group",
                "limit": 100,
                "mode": "deep",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["final_status"] == "completed"
        assert data["saved_count"] == 2
        assert data["duplicates"] == 1
        assert db.count_members() == 2


def test_export_members_excel_full_and_ids_only(client_and_db):
    import io
    import zipfile

    client, db, _fake = client_and_db
    db.save_members(
        [
            {
                "telegram_user_id": 6407352392,
                "access_hash": 111,
                "username": "roem_kh",
                "first_name": "រឿម",
                "last_name": "KH",
                "source_group": "TestGroup",
            }
        ]
    )

    resp = client.get("/api/members/export-excel?source_group=TestGroup")
    assert resp.status_code == 200
    assert (
        resp.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "telegram_members.xlsx" in resp.headers["content-disposition"]

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        assert "xl/worksheets/sheet1.xml" in zf.namelist()
        sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert "6407352392" in sheet_xml
        assert "@roem_kh" in sheet_xml
        assert "រឿម" in sheet_xml

    ids_resp = client.get("/api/members/export-excel?ids_only=true&source_group=TestGroup")
    assert ids_resp.status_code == 200
    assert "telegram_user_ids.xlsx" in ids_resp.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(ids_resp.content)) as zf:
        sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert "User ID" in sheet_xml
        assert "6407352392" in sheet_xml
        assert "Scraped At" not in sheet_xml


def test_import_members_from_excel_and_paste(client_and_db):
    import base64
    from app.excel_export import build_xlsx_bytes

    client, db, _fake = client_and_db
    # Seed an existing member with access_hash so import preserves it
    db.save_members(
        [
            {
                "telegram_user_id": 6407352392,
                "access_hash": 999888,
                "username": "roem_kh",
                "first_name": "Roem",
                "source_group": "OldGroup",
            }
        ]
    )

    xlsx_bytes = build_xlsx_bytes(
        headers=["User ID", "Username"],
        rows=[
            ["6407352392", "@roem_kh"],
            ["8153101586", "@roy_test"],
            ["6407352392", "@roem_kh"],  # duplicate
            ["not_an_id", ""],  # invalid
        ],
        sheet_name="User IDs",
    )
    encoded = base64.b64encode(xlsx_bytes).decode("ascii")

    resp = client.post(
        "/api/members/import",
        json={"filename": "my_ids.xlsx", "content_base64": encoded},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["source_group"] == "Imported: my_ids"
    assert data["imported_count"] == 2
    assert data["duplicates"] == 1
    assert data["invalid_count"] == 1
    assert data["matched_existing"] == 1

    imported_rows = db.list_members(source_group="Imported: my_ids")
    roem_row = next(m for m in imported_rows if m["telegram_user_id"] == 6407352392)
    assert roem_row["access_hash"] == 999888

    # Paste raw IDs import
    paste_resp = client.post(
        "/api/members/import",
        json={"raw_ids": "12345678, 87654321\n12345678"},
    )
    assert paste_resp.status_code == 200
    assert paste_resp.json()["imported_count"] == 2
    assert paste_resp.json()["duplicates"] == 1
