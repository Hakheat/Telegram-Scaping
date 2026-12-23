import {
  Activity,
  Download,
  ExternalLink,
  LayoutDashboard,
  Send,
  ShieldCheck,
  UserPlus,
  Users,
  X,
} from "lucide-react";

const NAV_ITEMS = [
  { id: "dashboard", labelKey: "nav.dashboard", icon: LayoutDashboard },
  { id: "accounts", labelKey: "nav.accounts", icon: ShieldCheck },
  { id: "scrape", labelKey: "nav.scrape", icon: Download },
  { id: "invite", labelKey: "nav.invite", icon: UserPlus },
  { id: "directory", labelKey: "nav.directory", icon: Users },
  { id: "logs", labelKey: "nav.logs", icon: Activity },
];

export default function Sidebar({
  activeTab,
  onSelectTab,
  backendOnline,
  mobileOpen,
  onCloseMobile,
  t,
}) {
  return (
    <>
      {mobileOpen && (
        <div
          className="sidebar-backdrop"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}
      <aside className={`sidebar ${mobileOpen ? "open" : ""}`}>
        <div className="brand">
          <div className="brand-icon">
            <Send size={18} />
          </div>
          <div className="brand-text">
            <div className="brand-title">{t("brand.name")}</div>
            <div className="brand-sub">{t("brand.sub")}</div>
          </div>
          <button
            type="button"
            className="sidebar-close-btn"
            onClick={onCloseMobile}
            aria-label="Close navigation menu"
          >
            <X size={18} />
          </button>
        </div>

        <nav className="nav-list">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                className={`nav-item ${activeTab === item.id ? "active" : ""}`}
                onClick={() => onSelectTab(item.id)}
              >
                <Icon size={18} />
                <span>{t(item.labelKey)}</span>
              </button>
            );
          })}
        </nav>

        <a
          href="https://my.telegram.org/apps"
          target="_blank"
          rel="noopener noreferrer"
          className="nav-item nav-item-external"
        >
          <ExternalLink size={16} />
          <span>{t("sidebar.getApiLink")}</span>
        </a>

        <div className="sidebar-footer">
          <span className={`status-dot ${backendOnline ? "online" : "offline"}`} />
          <span className="sidebar-footer-text">
            {backendOnline ? t("sidebar.backendOnline") : t("sidebar.backendOffline")}
          </span>
        </div>
      </aside>
    </>
  );
}
