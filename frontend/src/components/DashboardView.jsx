import { Activity, CheckCircle2, ShieldCheck, Users } from "lucide-react";

export default function DashboardView({ stats, jobs, inviteStatus, onNavigate, t }) {
  return (
    <div>
      <div className="stats-grid">
        <div className="stat-card">
          <div>
            <div className="stat-label">{t("dashboard.stats.connectedAccounts")}</div>
            <div className="stat-value">{stats.authorized_accounts || 0}</div>
          </div>
          <div className="stat-icon">
            <ShieldCheck size={20} />
          </div>
        </div>

        <div className="stat-card">
          <div>
            <div className="stat-label">{t("dashboard.stats.scrapedMembers")}</div>
            <div className="stat-value">{stats.total_scraped_members || 0}</div>
          </div>
          <div className="stat-icon">
            <Users size={20} />
          </div>
        </div>

        <div className="stat-card">
          <div>
            <div className="stat-label">{t("dashboard.stats.successfullyAdded")}</div>
            <div className="stat-value">{stats.total_added_members || 0}</div>
          </div>
          <div className="stat-icon">
            <CheckCircle2 size={20} />
          </div>
        </div>

        <div className="stat-card">
          <div>
            <div className="stat-label">{t("dashboard.stats.totalJobs")}</div>
            <div className="stat-value">{stats.total_jobs || 0}</div>
          </div>
          <div className="stat-icon">
            <Activity size={20} />
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <div className="card-title">{t("dashboard.quickStartTitle")}</div>
          </div>
          <ol style={{ paddingLeft: 18, color: "var(--text-secondary)", fontSize: 13, display: "grid", gap: 10 }}>
            <li>
              <strong>{t("dashboard.step1Title")}</strong> {t("dashboard.step1Desc")}
            </li>
            <li>
              <strong>{t("dashboard.step2Title")}</strong> {t("dashboard.step2Desc")}
            </li>
            <li>
              <strong>{t("dashboard.step3Title")}</strong> {t("dashboard.step3Desc")}
            </li>
          </ol>
          <div style={{ display: "flex", gap: 10, marginTop: 18, flexWrap: "wrap" }}>
            <button type="button" className="btn btn-primary" onClick={() => onNavigate("accounts")}>
              {t("dashboard.btnManageAccounts")}
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => onNavigate("scrape")}>
              {t("dashboard.btnScrapeGroup")}
            </button>
            <button type="button" className="btn btn-secondary" onClick={() => onNavigate("invite")}>
              {t("dashboard.btnAutoAdd")}
            </button>
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div className="card-title">{t("dashboard.liveStatusTitle")}</div>
            <span className={`badge ${inviteStatus.running ? "badge-scraped" : "badge-completed"}`}>
              {inviteStatus.running ? t("status.running") : t("status.idle")}
            </span>
          </div>
          <p style={{ fontSize: 13, color: "var(--text-secondary)", marginBottom: 12 }}>
            {inviteStatus.running ? inviteStatus.status_text : t("dashboard.noActiveJob")}
          </p>
          <div style={{ display: "flex", gap: 18, fontSize: 13, flexWrap: "wrap" }}>
            <span>
              {t("dashboard.processed")}: <strong>{inviteStatus.processed || 0}/{inviteStatus.total || 0}</strong>
            </span>
            <span style={{ color: "var(--success)" }}>
              {t("dashboard.added")}: <strong>{inviteStatus.success || 0}</strong>
            </span>
            <span style={{ color: "var(--warning)" }}>
              {t("dashboard.skipped")}: <strong>{inviteStatus.skipped || 0}</strong>
            </span>
            <span style={{ color: "var(--danger)" }}>
              {t("dashboard.failed")}: <strong>{inviteStatus.failed || 0}</strong>
            </span>
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <div className="card-title">{t("dashboard.recentActivityTitle")}</div>
        </div>
        {jobs.length === 0 ? (
          <div className="empty-state">{t("dashboard.noJobsYet")}</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t("dashboard.colType")}</th>
                  <th>{t("dashboard.colAccount")}</th>
                  <th>{t("dashboard.colTarget")}</th>
                  <th>{t("dashboard.colSuccessTotal")}</th>
                  <th>{t("dashboard.colStatus")}</th>
                  <th>{t("dashboard.colDetails")}</th>
                </tr>
              </thead>
              <tbody>
                {jobs.slice(0, 6).map((job) => (
                  <tr key={job.id}>
                    <td style={{ fontWeight: 600 }}>
                      {t(`jobType.${job.job_type}`)}
                    </td>
                    <td>{job.account_phone || "-"}</td>
                    <td>{job.source_or_target || "-"}</td>
                    <td>{job.success_count} / {job.total_count}</td>
                    <td>
                      <span className={`badge badge-${job.status}`}>
                        {t(`status.${job.status}`)}
                      </span>
                    </td>
                    <td style={{ color: "var(--text-secondary)" }}>{job.details}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
