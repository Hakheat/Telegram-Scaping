# TeleFlow — Telegram Member Manager

Full-stack Telegram Group & Channel member management tool built with **React (JavaScript + Vite)** and **Python (FastAPI + Telethon)**.

## Features

- **Accounts & Authentication**: Connect Telegram accounts using your `api_id`, `api_hash` (from `my.telegram.org`), phone OTP, and optional 2FA password.
- **Scrape Group Members**: Extract members from public or joined Telegram groups with filters (skip bots, skip deleted accounts, require `@username`, configurable limit).
- **Auto-Add to Group or Channel**: Automatically invite scraped members into a target Group or Channel with configurable delay intervals, batch limits, stop controls, live progress, and automatic rate-limit (`FloodWaitError` / `PeerFloodError`) protection.
- **Member Directory & CSV Export**: Search, filter by source group or status, export to CSV, and manage scraped records.
- **Activity Logs**: Audit history of scrape and invite runs.

## Project Structure

- `backend/` — FastAPI + Telethon + SQLite API
- `frontend/` — React (JavaScript) + Vite dashboard with Header and Sidebar

## Running Locally

### 1. Start the Python Backend

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Start the React Frontend

```powershell
cd frontend
npm run dev
```

Open `http://localhost:5173` in your browser.
