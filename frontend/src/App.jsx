import { useCallback, useEffect, useMemo, useState } from "react";
import { api, subscribeApiLoading } from "./api";
import { createTranslator } from "./i18n";
import TopLoader from "./components/TopLoader";
import Sidebar from "./components/Sidebar";
import Header from "./components/Header";
import DashboardView from "./components/DashboardView";
import AccountsView from "./components/AccountsView";
import ScrapeView from "./components/ScrapeView";
import InviteView from "./components/InviteView";
import DirectoryView from "./components/DirectoryView";
import LogsView from "./components/LogsView";

const INITIAL_INVITE = {
  running: false,
  total: 0,
  processed: 0,
  success: 0,
  skipped: 0,
  failed: 0,
  status_text: "Idle",
  logs: [],
};

const INITIAL_SCRAPE = {
  running: false,
  source_label: "",
  mode: "deep",
  target_limit: 0,
  fetched: 0,
  saved: 0,
  duplicates: 0,
  skipped: 0,
  retries: 0,
  errors: 0,
  shards_done: 0,
  shards_total: 1,
  elapsed_sec: 0,
  rate_per_sec: 0,
  final_status: "idle",
  status_text: "Idle",
  logs: [],
  preview: [],
};

function getInitialLang() {
  try {
    const saved = localStorage.getItem("teleflow_lang");
    return saved === "km" ? "km" : "en";
  } catch {
    return "en";
  }
}

export default function App() {
  const [lang, setLang] = useState(getInitialLang);
  const [activeTab, setActiveTab] = useState("dashboard");
  const [backendOnline, setBackendOnline] = useState(false);
  const [stats, setStats] = useState({});
  const [accounts, setAccounts] = useState([]);
  const [sourceGroups, setSourceGroups] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [inviteStatus, setInviteStatus] = useState(INITIAL_INVITE);
  const [scrapeStatus, setScrapeStatus] = useState(INITIAL_SCRAPE);
  const [apiLoading, setApiLoading] = useState(false);
  const [navLoading, setNavLoading] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const t = useMemo(() => createTranslator(lang), [lang]);

  useEffect(() => {
    return subscribeApiLoading(setApiLoading);
  }, []);

  const handleSelectTab = useCallback((tab) => {
    setMobileMenuOpen(false);
    setActiveTab(tab);
    setNavLoading(true);
    setTimeout(() => setNavLoading(false), 260);
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem("teleflow_lang", lang);
    } catch {
      // Ignore storage errors
    }
    document.body.classList.toggle("lang-km", lang === "km");
    document.documentElement.lang = lang;
  }, [lang]);

  const refreshAll = useCallback(async () => {
    try {
      const [healthRes, accRes, memRes, jobsRes, inviteRes, scrapeRes] = await Promise.all([
        api.getHealth(),
        api.listAccounts(),
        api.listMembers({ limit: 1 }),
        api.listJobs(),
        api.getInviteStatus(),
        api.getScrapeStatus(),
      ]);
      setBackendOnline(true);
      setStats(healthRes.stats || {});
      setAccounts(accRes.accounts || []);
      setSourceGroups(memRes.source_groups || []);
      setJobs(jobsRes.jobs || []);
      setInviteStatus(inviteRes || INITIAL_INVITE);
      setScrapeStatus(scrapeRes || INITIAL_SCRAPE);
    } catch {
      setBackendOnline(false);
    }
  }, []);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  // Poll live invite status while a job is running
  useEffect(() => {
    if (!inviteStatus.running) return;
    const timer = setInterval(async () => {
      try {
        const status = await api.getInviteStatus({ silent: true });
        setInviteStatus(status);
        if (!status.running) {
          refreshAll();
        }
      } catch {
        // Ignore transient poll errors
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [inviteStatus.running, refreshAll]);

  // Poll live scrape status while a scrape job is running
  useEffect(() => {
    if (!scrapeStatus.running) return;
    const timer = setInterval(async () => {
      try {
        const status = await api.getScrapeStatus({ silent: true });
        setScrapeStatus(status);
        if (!status.running) {
          refreshAll();
        }
      } catch {
        // Ignore transient poll errors
      }
    }, 1000);
    return () => clearInterval(timer);
  }, [scrapeStatus.running, refreshAll]);

  return (
    <div className="app-shell">
      <TopLoader
        loading={apiLoading || navLoading}
        activeJob={Boolean(inviteStatus.running || scrapeStatus.running)}
      />

      <Sidebar
        activeTab={activeTab}
        onSelectTab={handleSelectTab}
        backendOnline={backendOnline}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
        t={t}
      />

      <div className="main-area">
        <Header
          activeTab={activeTab}
          accounts={accounts}
          inviteRunning={inviteStatus.running}
          scrapeRunning={scrapeStatus.running}
          onRefresh={refreshAll}
          onOpenMenu={() => setMobileMenuOpen(true)}
          lang={lang}
          onChangeLang={setLang}
          t={t}
        />

        <main className="content">
          {activeTab === "dashboard" && (
            <DashboardView
              stats={stats}
              jobs={jobs}
              inviteStatus={inviteStatus}
              onNavigate={handleSelectTab}
              t={t}
            />
          )}
          {activeTab === "accounts" && (
            <AccountsView accounts={accounts} onRefresh={refreshAll} t={t} />
          )}
          {activeTab === "scrape" && (
            <ScrapeView
              accounts={accounts}
              scrapeStatus={scrapeStatus}
              onScrapeStatusUpdate={setScrapeStatus}
              onRefresh={refreshAll}
              onInviteStarted={(status) => {
                setInviteStatus(status);
                setActiveTab("invite");
              }}
              t={t}
            />
          )}
          {activeTab === "invite" && (
            <InviteView
              accounts={accounts}
              sourceGroups={sourceGroups}
              inviteStatus={inviteStatus}
              onStatusUpdate={setInviteStatus}
              onRefresh={refreshAll}
              t={t}
            />
          )}
          {activeTab === "directory" && (
            <DirectoryView sourceGroups={sourceGroups} onRefresh={refreshAll} t={t} />
          )}
          {activeTab === "logs" && <LogsView jobs={jobs} t={t} />}
        </main>
      </div>
    </div>
  );
}
