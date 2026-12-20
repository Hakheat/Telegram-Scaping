import { Activity } from "lucide-react";

export default function LogsView({ jobs, t }) {
  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title">
          <Activity size={18} />
          {t("logs.title", { count: jobs.length })}
        </div>
      </div>

      {jobs.length === 0 ? (
        <div className="empty-state">{t("logs.empty")}</div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t("logs.colId")}</th>
                <th>{t("logs.colType")}</th>
                <th>{t("logs.colAccount")}</th>
                <th>{t("logs.colSourceTarget")}</th>
                <th>{t("logs.colTotal")}</th>
                <th>{t("logs.colSuccess")}</th>
                <th>{t("logs.colFailed")}</th>
                <th>{t("logs.colStatus")}</th>
                <th>{t("logs.colDetails")}</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((job) => (
                <tr key={job.id}>
                  <td>#{job.id}</td>
                  <td style={{ fontWeight: 600 }}>
                    {t(`jobType.${job.job_type}`)}
                  </td>
                  <td>{job.account_phone || "-"}</td>
                  <td>{job.source_or_target || "-"}</td>
                  <td>{job.total_count}</td>
                  <td style={{ color: "var(--success)" }}>{job.success_count}</td>
                  <td style={{ color: "var(--danger)" }}>{job.failed_count}</td>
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
  );
}
