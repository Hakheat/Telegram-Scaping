const API_BASE = "/api";

let activeRequests = 0;
const loadingListeners = new Set();

function notifyLoading() {
  const isLoading = activeRequests > 0;
  loadingListeners.forEach((fn) => fn(isLoading));
}

export function subscribeApiLoading(listener) {
  loadingListeners.add(listener);
  listener(activeRequests > 0);
  return () => loadingListeners.delete(listener);
}

async function request(path, options = {}) {
  const { silent = false, ...fetchOptions } = options;
  if (!silent) {
    activeRequests += 1;
    notifyLoading();
  }
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      headers: {
        "Content-Type": "application/json",
        ...(fetchOptions.headers || {}),
      },
      ...fetchOptions,
    });

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `Request failed (${res.status})`);
    }
    return data;
  } finally {
    if (!silent) {
      activeRequests = Math.max(0, activeRequests - 1);
      notifyLoading();
    }
  }
}

export const api = {
  getHealth: () => request("/health"),
  listAccounts: () => request("/accounts"),
  sendCode: (payload) =>
    request("/accounts/send-code", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  verifyCode: (payload) =>
    request("/accounts/verify-code", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  deleteAccount: (id) =>
    request(`/accounts/${id}`, {
      method: "DELETE",
    }),
  listDialogs: (accountId) => request(`/dialogs?account_id=${accountId}`),
  scrapeMembers: (payload) =>
    request("/scrape", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  startScrape: (payload) =>
    request("/scrape/start", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  stopScrape: () =>
    request("/scrape/stop", {
      method: "POST",
    }),
  getScrapeStatus: (options) => request("/scrape/status", options),
  listMembers: (params = {}) => {
    const qs = new URLSearchParams();
    if (params.source_group) qs.set("source_group", params.source_group);
    if (params.search) qs.set("search", params.search);
    if (params.status) qs.set("status", params.status);
    if (params.limit) qs.set("limit", String(params.limit));
    const query = qs.toString();
    return request(`/members${query ? `?${query}` : ""}`);
  },
  importMembers: (payload) =>
    request("/members/import", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  clearMembers: (sourceGroup) =>
    request(
      `/members${sourceGroup ? `?source_group=${encodeURIComponent(sourceGroup)}` : ""}`,
      { method: "DELETE" }
    ),
  exportMembersUrl: (sourceGroup) =>
    `${API_BASE}/members/export${sourceGroup ? `?source_group=${encodeURIComponent(sourceGroup)}` : ""}`,
  exportMembersExcelUrl: (params = {}) => {
    const qs = new URLSearchParams();
    if (params.source_group) qs.set("source_group", params.source_group);
    if (params.search) qs.set("search", params.search);
    if (params.status) qs.set("status", params.status);
    if (params.ids_only) qs.set("ids_only", "true");
    const query = qs.toString();
    return `${API_BASE}/members/export-excel${query ? `?${query}` : ""}`;
  },
  startInvite: (payload) =>
    request("/invite/start", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  stopInvite: () =>
    request("/invite/stop", {
      method: "POST",
    }),
  getInviteStatus: (options) => request("/invite/status", options),
  getInviteSafety: (accountId) => request(`/invite/safety?account_id=${accountId}`, { silent: true }),
  listJobs: () => request("/jobs"),
};
