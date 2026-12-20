import { useState } from "react";
import { ArrowRightLeft, Download, FolderSearch, Square, Terminal } from "lucide-react";
import { api } from "../api";

export default function ScrapeView({
  accounts,
  scrapeStatus,
  onScrapeStatusUpdate,
  onRefresh,
  onInviteStarted,
  t,
}) {
  const authorizedAccounts = accounts.filter((a) => a.is_authorized);
  const [accountId, setAccountId] = useState(authorizedAccounts[0]?.id || "");
  const [sourceGroup, setSourceGroup] = useState("");
  const [targetGroup, setTargetGroup] = useState("");
  const [limit, setLimit] = useState(500);
  const [mode, setMode] = useState("deep");
  const [maxRetries, setMaxRetries] = useState(5);
  const [skipBots, setSkipBots] = useState(true);
  const [skipDeleted, setSkipDeleted] = useState(true);
  const [requireUsername, setRequireUsername] = useState(false);
  const [activeOnly, setActiveOnly] = useState(false);
  const [autoFloodWait, setAutoFloodWait] = useState(true);

  const [dialogs, setDialogs] = useState([]);
  const [loadingDialogs, setLoadingDialogs] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [transferring, setTransferring] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [error, setError] = useState("");

  const isRunning = Boolean(scrapeStatus?.running);
  const busy = isRunning || submitting || transferring;

  const progress = (() => {
    if (!scrapeStatus) return 0;
    if (scrapeStatus.target_limit > 0) {
      return Math.min(
        100,
        Math.round((scrapeStatus.saved / scrapeStatus.target_limit) * 100)
      );
    }
    if (scrapeStatus.shards_total > 0) {
      return Math.min(
        100,
        Math.round((scrapeStatus.shards_done / scrapeStatus.shards_total) * 100)
      );
    }
    return 0;
  })();

  function buildPayload() {
    const id = accountId || authorizedAccounts[0]?.id;
    return {
      account_id: Number(id),
      source_group: sourceGroup.trim(),
      limit: Math.max(0, Number(limit) || 0),
      mode,
      skip_bots: skipBots,
      skip_deleted: skipDeleted,
      require_username: requireUsername,
      active_only: activeOnly,
      auto_flood_wait: autoFloodWait,
      max_flood_wait: 120,
      max_retries: Math.min(15, Math.max(1, Number(maxRetries) || 5)),
    };
  }

  async function handleLoadDialogs() {
    const id = accountId || authorizedAccounts[0]?.id;
    if (!id) {
      setError(t("scrape.errorNoAccount"));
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

  async function handleScrape(e) {
    e.preventDefault();
    const id = accountId || authorizedAccounts[0]?.id;
    if (!id) {
      setError(t("scrape.errorNoAccount"));
      return;
    }
    setError("");
    setSubmitting(true);
    try {
      const status = await api.startScrape(buildPayload());
      if (onScrapeStatusUpdate) {
        onScrapeStatusUpdate(status);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleStop() {
    if (!isRunning || stopping) return;
    setError("");
    setStopping(true);
    try {
      await api.stopScrape();
    } catch (err) {
      setError(err.message);
    } finally {
      setStopping(false);
    }
  }

  async function waitForScrapeCompletion() {
    while (true) {
      await new Promise((resolve) => setTimeout(resolve, 900));
      const status = await api.getScrapeStatus({ silent: true });
      if (onScrapeStatusUpdate) {
        onScrapeStatusUpdate(status);
      }
      if (!status.running) {
        return status;
      }
    }
  }

  async function handleScrapeAndTransfer() {
    const id = accountId || authorizedAccounts[0]?.id;
    if (!id) {
      setError(t("scrape.errorNoAccount"));
      return;
    }
    if (!sourceGroup.trim()) {
      setError(t("scrape.sourceGroupLabel"));
      return;
    }
    if (!targetGroup.trim()) {
      setError(t("scrape.errorNoTarget"));
      return;
    }
    if (sourceGroup.trim().toLowerCase() === targetGroup.trim().toLowerCase()) {
      setError(t("scrape.errorSameGroup"));
      return;
    }

    setError("");
    setTransferring(true);
    try {
      const initialStatus = await api.startScrape(buildPayload());
      if (onScrapeStatusUpdate) {
        onScrapeStatusUpdate(initialStatus);
      }
      const finalStatus = await waitForScrapeCompletion();
      if (finalStatus.final_status === "stopped" || finalStatus.final_status === "failed") {
        await onRefresh();
        return;
      }
      const inviteLimit = Math.min(
        Math.max(Number(limit) || finalStatus.saved || 50, 1),
        1000
      );
      const inviteStatus = await api.startInvite({
        account_id: Number(id),
        target_group: targetGroup.trim(),
        source_group: finalStatus.source_label || finalStatus.source_group,
        max_invites: inviteLimit,
        delay_min: 15,
        delay_max: 30,
        skip_already_added: true,
      });
      await onRefresh();
      if (onInviteStarted) {
        onInviteStarted(inviteStatus);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setTransferring(false);
    }
  }

  const previewMembers = scrapeStatus?.preview || [];
  const showFinishedBanner =
    scrapeStatus &&
    !scrapeStatus.running &&
    scrapeStatus.final_status &&
    scrapeStatus.final_status !== "idle" &&
    scrapeStatus.final_status !== "failed";

  return (
    <div>
      <div className="card">
        <div className="card-header">
          <div className="card-title">
            <Download size={18} />
            {t("scrape.title")}
          </div>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleLoadDialogs}
            disabled={loadingDialogs || authorizedAccounts.length === 0}
          >
            <FolderSearch size={15} />
            {loadingDialogs ? t("scrape.loadingGroups") : t("scrape.loadGroups")}
          </button>
        </div>

        {error && <div className="alert alert-error">{error}</div>}
        {showFinishedBanner && (
          <div className="alert alert-success">
            {t("scrape.resultPrefix")} <strong>{scrapeStatus.saved}</strong>{" "}
            {t("scrape.resultMid1")} <strong>{scrapeStatus.source_label || scrapeStatus.source_group}</strong>{" "}
            {t("scrape.resultMid2")} <strong>{scrapeStatus.saved}</strong>{" "}
            {t("scrape.resultSuffix")} ({t(`status.${scrapeStatus.final_status}`)},{" "}
            {scrapeStatus.rate_per_sec}/s)
          </div>
        )}

        <form onSubmit={handleScrape}>
          <div className="form-grid">
            <div className="field">
              <label>{t("scrape.accountLabel")}</label>
              <select
                className="select"
                value={accountId || authorizedAccounts[0]?.id || ""}
                onChange={(e) => setAccountId(e.target.value)}
                disabled={isRunning}
                required
              >
                {authorizedAccounts.length === 0 ? (
                  <option value="">{t("scrape.noAuthorizedAccounts")}</option>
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
              <label>{t("scrape.maxMembersLabel")}</label>
              <input
                className="input"
                type="number"
                min={0}
                max={50000}
                value={limit}
                onChange={(e) => setLimit(e.target.value)}
                disabled={isRunning}
              />
            </div>
          </div>

          <div className="form-grid">
            <div className="field">
              <label>{t("scrape.modeLabel")}</label>
              <select
                className="select"
                value={mode}
                onChange={(e) => setMode(e.target.value)}
                disabled={isRunning}
              >
                <option value="deep">{t("scrape.modeDeep")}</option>
                <option value="fast">{t("scrape.modeFast")}</option>
                <option value="recent">{t("scrape.modeRecent")}</option>
              </select>
            </div>

            <div className="field">
              <label>{t("scrape.maxRetriesLabel")}</label>
              <input
                className="input"
                type="number"
                min={1}
                max={15}
                value={maxRetries}
                onChange={(e) => setMaxRetries(e.target.value)}
                disabled={isRunning}
              />
            </div>
          </div>

          <div className="form-grid">
            <div className="field">
              <label>{t("scrape.sourceGroupLabel")}</label>
              <input
                className="input"
                placeholder={t("scrape.sourceGroupPlaceholder")}
                value={sourceGroup}
                onChange={(e) => setSourceGroup(e.target.value)}
                disabled={isRunning}
                required
              />
            </div>

            <div className="field">
              <label>{t("scrape.targetGroupLabel")}</label>
              <input
                className="input"
                placeholder={t("scrape.targetGroupPlaceholder")}
                value={targetGroup}
                onChange={(e) => setTargetGroup(e.target.value)}
                disabled={isRunning}
              />
            </div>
          </div>

          {dialogs.length > 0 && (
            <div className="form-grid">
              <div className="field">
                <label>{t("scrape.quickPickLabel")}</label>
                <select
                  className="select"
                  value=""
                  disabled={isRunning}
                  onChange={(e) => {
                    if (e.target.value) setSourceGroup(e.target.value);
                  }}
                >
                  <option value="">{t("scrape.quickPickPlaceholder")}</option>
                  {dialogs.map((d) => (
                    <option key={`src-${d.id}`} value={d.username ? `@${d.username}` : String(d.id)}>
                      {d.title} ({t(`dialogType.${d.type}`)}) {d.username ? `@${d.username}` : ""}
                    </option>
                  ))}
                </select>
              </div>

              <div className="field">
                <label>{t("scrape.quickPickTargetLabel")}</label>
                <select
                  className="select"
                  value=""
                  disabled={isRunning}
                  onChange={(e) => {
                    if (e.target.value) setTargetGroup(e.target.value);
                  }}
                >
                  <option value="">{t("scrape.quickPickTargetPlaceholder")}</option>
                  {dialogs.map((d) => (
                    <option key={`tgt-${d.id}`} value={d.username ? `@${d.username}` : String(d.id)}>
                      {d.title} ({t(`dialogType.${d.type}`)}) {d.username ? `@${d.username}` : ""}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}

          <div className="checkbox-row">
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={skipBots}
                onChange={(e) => setSkipBots(e.target.checked)}
                disabled={isRunning}
              />
              {t("scrape.skipBots")}
            </label>
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={skipDeleted}
                onChange={(e) => setSkipDeleted(e.target.checked)}
                disabled={isRunning}
              />
              {t("scrape.skipDeleted")}
            </label>
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={requireUsername}
                onChange={(e) => setRequireUsername(e.target.checked)}
                disabled={isRunning}
              />
              {t("scrape.requireUsername")}
            </label>
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={activeOnly}
                onChange={(e) => setActiveOnly(e.target.checked)}
                disabled={isRunning}
              />
              {t("scrape.activeOnly")}
            </label>
            <label className="checkbox-label">
              <input
                type="checkbox"
                checked={autoFloodWait}
                onChange={(e) => setAutoFloodWait(e.target.checked)}
                disabled={isRunning}
              />
              {t("scrape.autoFloodWait")}
            </label>
          </div>

          <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
            <button
              type="submit"
              className="btn btn-primary"
              disabled={busy || authorizedAccounts.length === 0}
            >
              <Download size={15} />
              {isRunning ? t("scrape.scraping") : t("scrape.startScraping")}
            </button>

            <button
              type="button"
              className="btn btn-danger"
              onClick={handleStop}
              disabled={!isRunning || stopping}
            >
              <Square size={15} />
              {stopping ? t("scrape.stopping") : t("scrape.stopScraping")}
            </button>

            <button
              type="button"
              className="btn btn-secondary"
              onClick={handleScrapeAndTransfer}
              disabled={busy || authorizedAccounts.length === 0 || !targetGroup.trim()}
            >
              <ArrowRightLeft size={15} />
              {transferring ? t("scrape.transferring") : t("scrape.scrapeAndTransfer")}
            </button>
          </div>
        </form>
      </div>

      <div className="card">
        <div className="card-header">
          <div className="card-title">
            <Terminal size={18} />
            {t("scrape.liveTitle")}
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            {isRunning && (
              <button
                type="button"
                className="btn btn-danger"
                onClick={handleStop}
                disabled={stopping}
                style={{ padding: "6px 12px", fontSize: 12 }}
              >
                <Square size={13} />
                {stopping ? t("scrape.stopping") : t("scrape.stopScraping")}
              </button>
            )}
            <span
              className={`badge ${
                isRunning
                  ? "badge-scraped"
                  : scrapeStatus?.final_status === "failed"
                  ? "badge-failed"
                  : scrapeStatus?.final_status === "partial" ||
                    scrapeStatus?.final_status === "stopped"
                  ? "badge-stopped"
                  : "badge-completed"
              }`}
            >
              {isRunning
                ? t("status.active")
                : t(`status.${scrapeStatus?.final_status || "idle"}`)}
            </span>
          </div>
        </div>

        <div style={{ fontSize: 13, color: "var(--text-secondary)" }}>
          {scrapeStatus?.status_text || t("status.idle")}
        </div>

        <div className="progress-bar">
          <div className="progress-fill" style={{ width: `${progress}%` }} />
        </div>

        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            fontSize: 12,
            marginBottom: 14,
            flexWrap: "wrap",
            gap: 8,
          }}
        >
          <span style={{ color: "var(--success)" }}>
            {t("scrape.savedLabel")}: <strong>{scrapeStatus?.saved || 0}</strong>
            {scrapeStatus?.target_limit > 0 ? ` / ${scrapeStatus.target_limit}` : ""}
          </span>
          <span>
            {t("scrape.duplicatesLabel")}: <strong>{scrapeStatus?.duplicates || 0}</strong>
          </span>
          <span style={{ color: "var(--warning)" }}>
            {t("scrape.retriesLabel")}: <strong>{scrapeStatus?.retries || 0}</strong>
          </span>
          <span>
            {t("scrape.speedLabel")}: <strong>{scrapeStatus?.rate_per_sec || 0}/s</strong> (
            {scrapeStatus?.elapsed_sec || 0}s)
          </span>
        </div>

        <div className="log-console">
          {scrapeStatus?.logs?.length ? (
            scrapeStatus.logs.map((entry, i) => (
              <div key={i} className="log-line">
                <span className="log-time">[{entry.time}]</span>
                <span className={`log-${entry.level}`}>{entry.message}</span>
              </div>
            ))
          ) : (
            <div style={{ color: "var(--text-muted)" }}>{t("scrape.emptyLogs")}</div>
          )}
        </div>
      </div>

      {previewMembers.length > 0 && (
        <div className="card">
          <div className="card-header">
            <div className="card-title">
              {t("scrape.previewTitle", { count: previewMembers.length })}
            </div>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t("scrape.colUserId")}</th>
                  <th>{t("scrape.colName")}</th>
                  <th>{t("scrape.colUsername")}</th>
                  <th>{t("scrape.colSourceGroup")}</th>
                </tr>
              </thead>
              <tbody>
                {previewMembers.slice(0, 50).map((m) => (
                  <tr key={m.telegram_user_id}>
                    <td>{m.telegram_user_id}</td>
                    <td>{[m.first_name, m.last_name].filter(Boolean).join(" ") || "-"}</td>
                    <td>{m.username ? `@${m.username}` : "-"}</td>
                    <td>{m.source_group}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
