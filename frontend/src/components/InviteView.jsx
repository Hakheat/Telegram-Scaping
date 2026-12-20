import { useEffect, useRef, useState } from "react";
import { Clock, FileUp, FolderSearch, Play, ShieldCheck, Square, Terminal, UserPlus } from "lucide-react";

function formatCountdown(totalSeconds, isKm) {
  const s = Math.max(0, Math.floor(totalSeconds));
  const hrs = Math.floor(s / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const secs = s % 60;
  const pad = (n) => String(n).padStart(2, "0");
  if (isKm) {
    return `${pad(hrs)}ម៉ោង ${pad(mins)}នាទី ${pad(secs)}វិនាទី`;
  }
  return `${pad(hrs)}h ${pad(mins)}m ${pad(secs)}s`;
}
import { api } from "../api";

export default function InviteView({
  accounts,
  sourceGroups,
  inviteStatus,
  onStatusUpdate,
  onRefresh,
  t,
}) {
  const authorizedAccounts = accounts.filter((a) => a.is_authorized);
  const [accountId, setAccountId] = useState(authorizedAccounts[0]?.id || "");
  const [targetGroup, setTargetGroup] = useState("");
  const [sourceGroup, setSourceGroup] = useState("");
  const [maxInvites, setMaxInvites] = useState(20);
  const [dailyLimit, setDailyLimit] = useState(40);
  const [delayMin, setDelayMin] = useState(25);
  const [delayMax, setDelayMax] = useState(45);
  const [skipAlreadyAdded, setSkipAlreadyAdded] = useState(true);
  const [safeMode, setSafeMode] = useState(true);
  const [safety, setSafety] = useState(null);
  const [countdownSec, setCountdownSec] = useState(0);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [dialogs, setDialogs] = useState([]);
  const [loadingDialogs, setLoadingDialogs] = useState(false);
  const [rawIds, setRawIds] = useState("");
  const [importing, setImporting] = useState(false);
  const [importNotice, setImportNotice] = useState("");
  const fileInputRef = useRef(null);

  async function handleFileImport(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setError("");
    setImportNotice("");
    setImporting(true);
    try {
      const contentBase64 = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error("Could not read file."));
        reader.readAsDataURL(file);
      });
      const res = await api.importMembers({
        filename: file.name,
        content_base64: contentBase64,
      });
      setSourceGroup(res.source_group);
      setImportNotice(
        t("invite.importSuccess", {
          count: res.imported_count,
          group: res.source_group,
          dup: res.duplicates,
          matched: res.matched_existing,
        })
      );
      if (onRefresh) await onRefresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setImporting(false);
    }
  }

  async function handlePasteImport() {
    if (!rawIds.trim()) return;
    setError("");
    setImportNotice("");
    setImporting(true);
    try {
      const res = await api.importMembers({
        raw_ids: rawIds,
      });
      setRawIds("");
      setSourceGroup(res.source_group);
      setImportNotice(
        t("invite.importSuccess", {
          count: res.imported_count,
          group: res.source_group,
          dup: res.duplicates,
          matched: res.matched_existing,
        })
      );
      if (onRefresh) await onRefresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setImporting(false);
    }
  }

  const selectedAccountId = accountId || authorizedAccounts[0]?.id || "";

  useEffect(() => {
    if (!selectedAccountId) {
      setSafety(null);
      setCountdownSec(0);
      return;
    }
    let active = true;
    api
      .getInviteSafety(selectedAccountId)
      .then((res) => {
        if (active) {
          setSafety(res);
          setCountdownSec(Math.max(0, Number(res?.cooldown_seconds || 0)));
        }
      })
      .catch(() => {
        if (active) {
          setSafety(null);
          setCountdownSec(0);
        }
      });
    return () => {
      active = false;
    };
  }, [selectedAccountId, inviteStatus.running]);

  useEffect(() => {
    if (countdownSec <= 0) return;
    const timer = setInterval(() => {
      setCountdownSec((prev) => {
        if (prev <= 1) {
          clearInterval(timer);
          if (selectedAccountId) {
            api
              .getInviteSafety(selectedAccountId)
              .then((res) => {
                setSafety(res);
                setCountdownSec(Math.max(0, Number(res?.cooldown_seconds || 0)));
              })
              .catch(() => {});
          }
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => clearInterval(timer);
  }, [countdownSec > 0, selectedAccountId]);

  async function handleLoadDialogs() {
    const id = accountId || authorizedAccounts[0]?.id;
    if (!id) {
      setError(t("invite.errorNoAccount"));
      return;
    }
    setError("");
    setLoadingDialogs(true);
    try {
      const res = await api.listDialogs(id);
      setDialogs(res.dialogs || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingDialogs(false);
    }
  }

  const progress =
    inviteStatus.total > 0
      ? Math.round((inviteStatus.processed / inviteStatus.total) * 100)
      : 0;

  async function handleStart(e) {
    e.preventDefault();
    const id = accountId || authorizedAccounts[0]?.id;
    if (!id) {
      setError(t("invite.errorNoAccount"));
      return;
    }
    setError("");
    setSubmitting(true);
    try {
      const status = await api.startInvite({
        account_id: Number(id),
        target_group: targetGroup.trim(),
        source_group: sourceGroup || null,
        max_invites: Number(maxInvites),
        daily_limit: Number(dailyLimit),
        delay_min: Number(delayMin),
        delay_max: Number(delayMax),
        batch_rest_every: 10,
        skip_already_added: skipAlreadyAdded,
        safe_mode: safeMode,
      });
      onStatusUpdate(status);
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleStop() {
    setError("");
    try {
      await api.stopInvite();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="grid-2">
      <div className="card">
        <div className="card-header">
          <div className="card-title">
            <UserPlus size={18} />
            {t("invite.title")}
          </div>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleLoadDialogs}
            disabled={loadingDialogs || inviteStatus.running || authorizedAccounts.length === 0}
          >
            <FolderSearch size={15} />
            {loadingDialogs ? t("scrape.loadingGroups") : t("scrape.loadGroups")}
          </button>
        </div>

        {error && <div className="alert alert-error">{error}</div>}
        {safety && (
          <div
            className={`alert ${
              safety.last_rate_limit || safety.daily_used >= Number(dailyLimit)
                ? "alert-error"
                : "alert-success"
            }`}
            style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}
          >
            <ShieldCheck size={16} />
            <span>
              {t("invite.safetyUsed")}:{" "}
              <strong>
                {safety.daily_used} / {dailyLimit}
              </strong>
            </span>
            {safety.last_rate_limit && (
              <span style={{ opacity: 0.9 }}>— {t("invite.safetyCooldownWarn")}</span>
            )}
            {countdownSec > 0 && (
              <span
                style={{
                  marginLeft: "auto",
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 6,
                  padding: "3px 10px",
                  borderRadius: 999,
                  background: "rgba(0,0,0,0.28)",
                  border: "1px solid rgba(255,255,255,0.12)",
                  fontFamily: "Consolas, Monaco, monospace",
                  fontWeight: 700,
                  fontSize: 13,
                }}
              >
                <Clock size={14} />
                {t("invite.safetyCountdownLabel")}:{" "}
                {formatCountdown(countdownSec, t("invite.safetyCountdownLabel") !== "Ready in")}
              </span>
            )}
          </div>
        )}

        <form onSubmit={handleStart}>
          <div className="field">
            <label>{t("invite.accountLabel")}</label>
            <select
              className="select"
              value={accountId || authorizedAccounts[0]?.id || ""}
              onChange={(e) => setAccountId(e.target.value)}
              disabled={inviteStatus.running}
              required
            >
              {authorizedAccounts.length === 0 ? (
                <option value="">{t("invite.noAuthorizedAccounts")}</option>
              ) : (
                authorizedAccounts.map((acc) => (
                  <option key={acc.id} value={acc.id}>
                    {acc.display_name} ({acc.phone})
                  </option>
                ))
              )}
            </select>
          </div>

          <div className="field">
            <label>{t("invite.targetLabel")}</label>
            <input
              className="input"
              placeholder={t("invite.targetPlaceholder")}
              value={targetGroup}
              onChange={(e) => setTargetGroup(e.target.value)}
              disabled={inviteStatus.running}
              required
            />
          </div>

          {dialogs.length > 0 && (
            <div className="field">
              <label>{t("scrape.quickPickTargetLabel")}</label>
              <select
                className="select"
                value=""
                disabled={inviteStatus.running}
                onChange={(e) => {
                  if (e.target.value) setTargetGroup(e.target.value);
                }}
              >
                <option value="">{t("scrape.quickPickTargetPlaceholder")}</option>
                {dialogs.map((d) => (
                  <option
                    key={`inv-tgt-${d.id}`}
                    value={d.username ? `@${d.username}` : String(d.id)}
                  >
                    {d.title} ({t(`dialogType.${d.type}`)}) {d.username ? `@${d.username}` : ""}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="field">
            <label>{t("invite.sourceFilterLabel")}</label>
            <select
              className="select"
              value={sourceGroup}
              onChange={(e) => setSourceGroup(e.target.value)}
              disabled={inviteStatus.running}
            >
              <option value="">{t("invite.allScrapedMembers")}</option>
              {sourceGroups.map((sg) => (
                <option key={sg} value={sg}>
                  {sg}
                </option>
              ))}
            </select>
          </div>

          <div
            className="field"
            style={{
              padding: 12,
              borderRadius: 8,
              border: "1px dashed var(--border)",
              background: "var(--bg-surface)",
              marginBottom: 14,
            }}
          >
            <label style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 8 }}>
              <FileUp size={14} />
              {t("invite.importTitle")}
            </label>
            {importNotice && (
              <div className="alert alert-success" style={{ marginBottom: 10 }}>
                {importNotice}
              </div>
            )}
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 8 }}>
              <input
                ref={fileInputRef}
                type="file"
                accept=".xlsx,.csv,.txt"
                onChange={handleFileImport}
                disabled={inviteStatus.running || importing}
                style={{ display: "none" }}
              />
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => fileInputRef.current?.click()}
                disabled={inviteStatus.running || importing}
              >
                <FileUp size={14} />
                {importing ? t("invite.importing") : t("invite.importExcelBtn")}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={handlePasteImport}
                disabled={inviteStatus.running || importing || !rawIds.trim()}
              >
                {t("invite.importPasteBtn")}
              </button>
            </div>
            <textarea
              className="input"
              rows={2}
              placeholder={t("invite.importPastePlaceholder")}
              value={rawIds}
              onChange={(e) => setRawIds(e.target.value)}
              disabled={inviteStatus.running || importing}
              style={{ resize: "vertical", fontFamily: "Consolas, Monaco, monospace", fontSize: 12 }}
            />
          </div>

          <div className="form-grid">
            <div className="field">
              <label>{t("invite.maxInvitesLabel")}</label>
              <input
                className="input"
                type="number"
                min={1}
                max={1000}
                value={maxInvites}
                onChange={(e) => setMaxInvites(e.target.value)}
                disabled={inviteStatus.running}
              />
            </div>
            <div className="field">
              <label>{t("invite.dailyLimitLabel")}</label>
              <input
                className="input"
                type="number"
                min={1}
                max={200}
                value={dailyLimit}
                onChange={(e) => setDailyLimit(e.target.value)}
                disabled={inviteStatus.running}
              />
            </div>
            <div className="field">
              <label>{t("invite.minDelayLabel")}</label>
              <input
                className="input"
                type="number"
                min={2}
                max={300}
                value={delayMin}
                onChange={(e) => setDelayMin(e.target.value)}
                disabled={inviteStatus.running}
              />
            </div>
            <div className="field">
              <label>{t("invite.maxDelayLabel")}</label>
              <input
                className="input"
                type="number"
                min={2}
                max={600}
                value={delayMax}
                onChange={(e) => setDelayMax(e.target.value)}
                disabled={inviteStatus.running}
              />
            </div>
          </div>

          <div className="checkbox-row">
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={skipAlreadyAdded}
                onChange={(e) => setSkipAlreadyAdded(e.target.checked)}
                disabled={inviteStatus.running}
              />
              {t("invite.skipAlreadyAdded")}
            </label>
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={safeMode}
                onChange={(e) => setSafeMode(e.target.checked)}
                disabled={inviteStatus.running}
              />
              {t("invite.safeModeLabel")}
            </label>
          </div>

          <div style={{ display: "flex", gap: 10 }}>
            <button
              type="submit"
              className="btn btn-primary"
              disabled={inviteStatus.running || submitting || authorizedAccounts.length === 0}
            >
              <Play size={15} />
              {inviteStatus.running ? t("invite.running") : t("invite.startAutoAdd")}
            </button>
            {inviteStatus.running && (
              <button type="button" className="btn btn-danger" onClick={handleStop}>
                <Square size={15} />
                {t("invite.stopJob")}
              </button>
            )}
          </div>
        </form>
      </div>

      <div className="card">
        <div className="card-header">
          <div className="card-title">
            <Terminal size={18} />
            {t("invite.liveTitle")}
          </div>
          <span className={`badge ${inviteStatus.running ? "badge-scraped" : "badge-completed"}`}>
            {inviteStatus.running ? t("status.active") : t("status.idle")}
          </span>
        </div>

        <div style={{ fontSize: 13, color: "var(--text-secondary)" }}>
          {inviteStatus.running ? inviteStatus.status_text : t("status.idle")}
        </div>

        <div className="progress-bar">
          <div className="progress-fill" style={{ width: `${progress}%` }} />
        </div>

        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginBottom: 14, flexWrap: "wrap", gap: 8 }}>
          <span>
            {t("invite.progressLabel")}: <strong>{inviteStatus.processed}/{inviteStatus.total}</strong> ({progress}%)
          </span>
          <span style={{ color: "var(--success)" }}>
            {t("invite.addedLabel")}: <strong>{inviteStatus.success}</strong>
          </span>
          <span style={{ color: "var(--warning)" }}>
            {t("invite.skippedLabel")}: <strong>{inviteStatus.skipped}</strong>
          </span>
          <span style={{ color: "var(--danger)" }}>
            {t("invite.failedLabel")}: <strong>{inviteStatus.failed}</strong>
          </span>
        </div>

        <div className="log-console">
          {inviteStatus.logs?.length ? (
            inviteStatus.logs.map((entry, i) => (
              <div key={i} className="log-line">
                <span className="log-time">[{entry.time}]</span>
                <span className={`log-${entry.level}`}>{entry.message}</span>
              </div>
            ))
          ) : (
            <div style={{ color: "var(--text-muted)" }}>
              {t("invite.emptyLogs")}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
