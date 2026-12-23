import { useState } from "react";
import { ExternalLink, KeyRound, PlusCircle, Trash2 } from "lucide-react";
import { api } from "../api";

export default function AccountsView({ accounts, onRefresh, t }) {
  const [phone, setPhone] = useState("");
  const [apiId, setApiId] = useState("");
  const [apiHash, setApiHash] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [step, setStep] = useState("credentials"); // credentials | otp | password
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  async function handleSendCode(e) {
    e.preventDefault();
    setError("");
    setSuccess("");

    let formattedPhone = phone.trim().replace(/[^0-9+]/g, "");
    if (!formattedPhone.startsWith("+")) {
      if (formattedPhone.startsWith("0") && formattedPhone.length >= 9 && formattedPhone.length <= 10) {
        formattedPhone = `+855${formattedPhone.slice(1)}`;
        setPhone(formattedPhone);
      } else {
        setError(t("accounts.phoneError"));
        return;
      }
    }

    setLoading(true);
    try {
      const res = await api.sendCode({
        phone: formattedPhone,
        api_id: Number(apiId),
        api_hash: apiHash.trim(),
      });
      if (res.status === "already_authorized") {
        setSuccess(res.message);
        setStep("credentials");
        await onRefresh();
      } else {
        setSuccess(res.message);
        setStep("otp");
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleVerifyCode(e) {
    e.preventDefault();
    setError("");
    setSuccess("");
    setLoading(true);
    try {
      const res = await api.verifyCode({
        phone: phone.trim(),
        code: code.trim(),
        password: password || undefined,
      });
      if (res.status === "password_required") {
        setStep("password");
        setSuccess(t("accounts.passwordRequiredMsg"));
      } else {
        setSuccess(res.message);
        setStep("credentials");
        setCode("");
        setPassword("");
        await onRefresh();
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function handleDelete(id) {
    setError("");
    try {
      await api.deleteAccount(id);
      await onRefresh();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="grid-2">
      <div className="card">
        <div className="card-header">
          <div className="card-title">
            <PlusCircle size={18} />
            {t("accounts.connectTitle")}
          </div>
        </div>

        {error && <div className="alert alert-error">{error}</div>}
        {success && <div className="alert alert-success">{success}</div>}

        {step === "credentials" ? (
          <form onSubmit={handleSendCode}>
            <div className="info-callout">
              <div className="info-callout-title">{t("accounts.apiHelpTitle")}</div>
              <p className="info-callout-desc">{t("accounts.apiHelpDesc")}</p>
              <div className="info-callout-actions">
                <a
                  href="https://my.telegram.org/auth"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn btn-secondary btn-sm"
                >
                  <ExternalLink size={13} />
                  {t("accounts.telegramLoginLink")}
                </a>
                <a
                  href="https://my.telegram.org/apps"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="btn btn-outline-accent btn-sm"
                >
                  <ExternalLink size={13} />
                  {t("accounts.getApiKeysLink")}
                </a>
              </div>
            </div>

            <div className="field">
              <label>{t("accounts.phoneLabel")}</label>
              <input
                className="input"
                placeholder={t("accounts.phonePlaceholder")}
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                required
              />
              <span style={{ fontSize: 11, color: "var(--text-muted)" }}>
                {t("accounts.phoneHint")}
              </span>
            </div>
            <div className="field">
              <div className="field-label-row">
                <label>{t("accounts.apiIdLabel")}</label>
                <a
                  href="https://my.telegram.org/apps"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-link"
                >
                  {t("accounts.openMyTelegram")}
                  <ExternalLink size={11} />
                </a>
              </div>
              <input
                className="input"
                type="number"
                placeholder={t("accounts.apiIdPlaceholder")}
                value={apiId}
                onChange={(e) => setApiId(e.target.value)}
                required
              />
            </div>
            <div className="field">
              <div className="field-label-row">
                <label>{t("accounts.apiHashLabel")}</label>
                <a
                  href="https://my.telegram.org/apps"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-link"
                >
                  {t("accounts.getApiKeysLink")}
                  <ExternalLink size={11} />
                </a>
              </div>
              <input
                className="input"
                placeholder={t("accounts.apiHashPlaceholder")}
                value={apiHash}
                onChange={(e) => setApiHash(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? t("accounts.sendingCode") : t("accounts.sendCode")}
            </button>
          </form>
        ) : (
          <form onSubmit={handleVerifyCode}>
            <div className="field">
              <label>{t("accounts.phoneLabel")}</label>
              <input className="input" value={phone} disabled />
            </div>
            <div className="field">
              <label>{t("accounts.otpLabel")}</label>
              <input
                className="input"
                placeholder={t("accounts.otpPlaceholder")}
                value={code}
                onChange={(e) => setCode(e.target.value)}
                required
              />
            </div>
            {step === "password" && (
              <div className="field">
                <label>{t("accounts.passwordLabel")}</label>
                <input
                  className="input"
                  type="password"
                  placeholder={t("accounts.passwordPlaceholder")}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
              </div>
            )}
            <div style={{ display: "flex", gap: 10 }}>
              <button type="submit" className="btn btn-primary" disabled={loading}>
                <KeyRound size={15} />
                {loading ? t("accounts.verifying") : t("accounts.verifyConnect")}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => setStep("credentials")}
              >
                {t("accounts.back")}
              </button>
            </div>
          </form>
        )}
      </div>

      <div className="card">
        <div className="card-header">
          <div className="card-title">
            {t("accounts.connectedTitle", { count: accounts.length })}
          </div>
        </div>
        {accounts.length === 0 ? (
          <div className="empty-state">{t("accounts.noAccounts")}</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{t("accounts.colAccount")}</th>
                  <th>{t("accounts.colPhone")}</th>
                  <th>{t("accounts.colApiId")}</th>
                  <th>{t("accounts.colStatus")}</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {accounts.map((acc) => (
                  <tr key={acc.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>
                        {acc.display_name || t("accounts.defaultUser")}
                      </div>
                      <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                        {acc.username ? `@${acc.username}` : acc.api_hash_masked}
                      </div>
                    </td>
                    <td>{acc.phone}</td>
                    <td>{acc.api_id}</td>
                    <td>
                      <span className={`badge ${acc.is_authorized ? "badge-completed" : "badge-failed"}`}>
                        {acc.is_authorized ? t("status.authorized") : t("status.pending")}
                      </span>
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-danger"
                        style={{ padding: "6px 10px" }}
                        onClick={() => handleDelete(acc.id)}
                        title={t("accounts.removeTitle")}
                      >
                        <Trash2 size={14} />
                      </button>
                    </td>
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
