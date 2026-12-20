import { useEffect, useState } from "react";
import { Download, FileSpreadsheet, Search, Trash2, Users } from "lucide-react";
import { api } from "../api";

export default function DirectoryView({ sourceGroups, onRefresh, t }) {
  const [members, setMembers] = useState([]);
  const [search, setSearch] = useState("");
  const [selectedGroup, setSelectedGroup] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function loadMembers() {
    setLoading(true);
    setError("");
    try {
      const res = await api.listMembers({
        source_group: selectedGroup || undefined,
        search: search || undefined,
        status: statusFilter || undefined,
      });
      setMembers(res.members || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadMembers();
  }, [selectedGroup, statusFilter]);

  async function handleClear() {
    setError("");
    try {
      await api.clearMembers(selectedGroup || undefined);
      await loadMembers();
      await onRefresh();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title">
          <Users size={18} />
          {t("directory.title", { count: members.length })}
        </div>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <a
            href={api.exportMembersExcelUrl({
              source_group: selectedGroup || undefined,
              search: search || undefined,
              status: statusFilter || undefined,
            })}
            className="btn btn-primary"
            style={{ textDecoration: "none" }}
          >
            <FileSpreadsheet size={14} />
            {t("directory.exportExcel")}
          </a>
          <a
            href={api.exportMembersExcelUrl({
              source_group: selectedGroup || undefined,
              search: search || undefined,
              status: statusFilter || undefined,
              ids_only: true,
            })}
            className="btn btn-secondary"
            style={{ textDecoration: "none" }}
          >
            <Download size={14} />
            {t("directory.exportUserIdsExcel")}
          </a>
          <a
            href={api.exportMembersUrl(selectedGroup || undefined)}
            className="btn btn-secondary"
            style={{ textDecoration: "none" }}
          >
            <Download size={14} />
            {t("directory.exportCsv")}
          </a>
          <button type="button" className="btn btn-danger" onClick={handleClear}>
            <Trash2 size={14} />
            {selectedGroup ? t("directory.clearGroup") : t("directory.clearAll")}
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="form-grid" style={{ marginBottom: 16 }}>
        <div className="field">
          <label>{t("directory.searchLabel")}</label>
          <div style={{ display: "flex", gap: 8 }}>
            <input
              className="input"
              placeholder={t("directory.searchPlaceholder")}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <button type="button" className="btn btn-secondary" onClick={loadMembers}>
              <Search size={14} />
            </button>
          </div>
        </div>

        <div className="field">
          <label>{t("directory.sourceGroupLabel")}</label>
          <select
            className="select"
            value={selectedGroup}
            onChange={(e) => setSelectedGroup(e.target.value)}
          >
            <option value="">{t("directory.allSourceGroups")}</option>
            {sourceGroups.map((sg) => (
              <option key={sg} value={sg}>
                {sg}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label>{t("directory.statusLabel")}</label>
          <select
            className="select"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">{t("directory.allStatuses")}</option>
            <option value="scraped">{t("status.scraped")}</option>
            <option value="added">{t("status.added")}</option>
            <option value="restricted">{t("status.restricted")}</option>
            <option value="already_in_group">{t("status.already_in_group")}</option>
          </select>
        </div>
      </div>

      {loading ? (
        <div className="empty-state">{t("directory.loading")}</div>
      ) : members.length === 0 ? (
        <div className="empty-state">{t("directory.empty")}</div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t("directory.colTelegramId")}</th>
                <th>{t("directory.colName")}</th>
                <th>{t("directory.colUsername")}</th>
                <th>{t("directory.colSourceGroup")}</th>
                <th>{t("directory.colStatus")}</th>
              </tr>
            </thead>
            <tbody>
              {members.map((m) => (
                <tr key={m.id}>
                  <td>{m.telegram_user_id}</td>
                  <td>{[m.first_name, m.last_name].filter(Boolean).join(" ") || "-"}</td>
                  <td>{m.username ? `@${m.username}` : "-"}</td>
                  <td>{m.source_group}</td>
                  <td>
                    <span className={`badge badge-${m.status}`}>
                      {t(`status.${m.status}`)}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
