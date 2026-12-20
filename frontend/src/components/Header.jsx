import { Menu, Radio, RefreshCw, UserCheck } from "lucide-react";

export default function Header({
  activeTab,
  accounts,
  inviteRunning,
  scrapeRunning,
  onRefresh,
  onOpenMenu,
  lang,
  onChangeLang,
  t,
}) {
  const pageKey = activeTab || "dashboard";
  const title = t(`header.pages.${pageKey}.title`);
  const subtitle = t(`header.pages.${pageKey}.subtitle`);
  const authorizedCount = accounts.filter((a) => a.is_authorized).length;

  return (
    <header className="header">
      <div className="header-left-wrap">
        <button
          type="button"
          className="menu-btn"
          onClick={onOpenMenu}
          aria-label="Open navigation menu"
        >
          <Menu size={20} />
        </button>
        <div className="header-left">
          <h1>{title}</h1>
          <p>{subtitle}</p>
        </div>
      </div>

      <div className="header-right">
        <div className="lang-switcher" role="group" aria-label="Language switcher">
          <button
            type="button"
            className={`lang-btn ${lang === "en" ? "active" : ""}`}
            onClick={() => onChangeLang("en")}
          >
            EN
          </button>
          <button
            type="button"
            className={`lang-btn ${lang === "km" ? "active" : ""}`}
            onClick={() => onChangeLang("km")}
          >
            ខ្មែរ
          </button>
        </div>

        {scrapeRunning && (
          <span className="pill running hide-xs">
            <Radio size={14} />
            {t("scrape.scraping")}
          </span>
        )}
        {inviteRunning && (
          <span className="pill running hide-xs">
            <Radio size={14} />
            {t("header.autoAddRunning")}
          </span>
        )}
        <span className={`pill hide-sm ${authorizedCount > 0 ? "success" : ""}`}>
          <UserCheck size={14} />
          {authorizedCount === 1
            ? t("header.connectedAccount", { count: authorizedCount })
            : t("header.connectedAccounts", { count: authorizedCount })}
        </span>
        <button
          type="button"
          className="btn btn-secondary refresh-btn"
          onClick={onRefresh}
          title={t("header.refreshTitle")}
          aria-label={t("header.refresh")}
        >
          <RefreshCw size={14} />
          <span className="refresh-label">{t("header.refresh")}</span>
        </button>
      </div>
    </header>
  );
}
