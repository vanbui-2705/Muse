import { type FormEvent, useCallback, useEffect, useState } from "react";
import { MuseApiError, museApi } from "../../api/client";
import type { BudgetSettings, ProviderConfigStatus, ProviderKey } from "../../api/types";
import { ErrorBanner } from "../../components/Layout";

const PROVIDER_LABELS: Record<ProviderKey, string> = {
  meta: "Meta Model API (Muse Spark / Muse Image)",
  tts: "Text-to-Speech (TTS Provider)",
  youtube: "YouTube Data API v3 (OAuth Client Secret)",
};

export function SettingsPage() {
  const [providers, setProviders] = useState<ProviderConfigStatus[]>([]);
  const [budgets, setBudgets] = useState<BudgetSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<MuseApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [secretInputs, setSecretInputs] = useState<Record<ProviderKey, string>>({
    meta: "",
    tts: "",
    youtube: "",
  });
  const [busyProvider, setBusyProvider] = useState<ProviderKey | null>(null);

  const [projectMinor, setProjectMinor] = useState<number>(500);
  const [runMinor, setRunMinor] = useState<number>(150);
  const [currency, setCurrency] = useState<string>("USD");
  const [savingBudget, setSavingBudget] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [provRes, budRes] = await Promise.all([museApi.listProviders(), museApi.getBudgets()]);
      setProviders(provRes.providers);
      setBudgets(budRes);
      setProjectMinor(budRes.per_project_minor);
      setRunMinor(budRes.per_run_minor);
      setCurrency(budRes.currency);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleSaveSecret = async (provider: ProviderKey, e: FormEvent) => {
    e.preventDefault();
    const raw = secretInputs[provider].trim();
    if (!raw) return;
    setBusyProvider(provider);
    setError(null);
    setNotice(null);
    try {
      const updated = await museApi.saveProviderCredential(provider, raw);
      // Write-only: wipe input immediately from browser memory!
      setSecretInputs((prev) => ({ ...prev, [provider]: "" }));
      setProviders((prev) => prev.map((p) => (p.provider === provider ? updated : p)));
      setNotice(`Đã lưu khóa bí mật cho '${provider}' vào kho server-side (không hiển thị lại trên trình duyệt).`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusyProvider(null);
    }
  };

  const handleDeleteSecret = async (provider: ProviderKey) => {
    setBusyProvider(provider);
    setError(null);
    setNotice(null);
    try {
      const updated = await museApi.deleteProviderCredential(provider);
      setProviders((prev) => prev.map((p) => (p.provider === provider ? updated : p)));
      setNotice(`Đã xóa khóa bí mật của '${provider}' khỏi kho server-side.`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusyProvider(null);
    }
  };

  const handleVerifyProvider = async (provider: ProviderKey) => {
    setBusyProvider(provider);
    setError(null);
    setNotice(null);
    try {
      const updated = await museApi.verifyProvider(provider);
      setProviders((prev) => prev.map((p) => (p.provider === provider ? updated : p)));
      setNotice(`Kiểm tra kết nối '${provider}' thành công.`);
    } catch (err) {
      setError(err as MuseApiError);
      void loadData();
    } finally {
      setBusyProvider(null);
    }
  };

  const handleSaveBudget = async (e: FormEvent) => {
    e.preventDefault();
    setSavingBudget(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await museApi.saveBudgets({
        per_project_minor: Number(projectMinor),
        per_run_minor: Number(runMinor),
        currency: currency.trim().toUpperCase(),
        expected_version: budgets?.version,
      });
      setBudgets(updated);
      setNotice(`Đã cập nhật trần ngân sách (Phiên bản cấu hình #${updated.version}).`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setSavingBudget(false);
    }
  };

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-bold text-white">Cấu hình Provider &amp; Trần Ngân sách</h1>
        <p className="text-sm text-slate-400 mt-1">
          Mọi API key gửi xuống theo cơ chế một chiều (write-only) vào kho bí mật phía server; trình duyệt không giữ và
          không đọc ngược giá trị khóa.
        </p>
      </div>

      <ErrorBanner error={error} onRetry={loadData} />

      {notice ? (
        <div
          role="status"
          className="rounded-lg border border-emerald-700/80 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200"
        >
          {notice}
        </div>
      ) : null}

      {loading ? (
        <p role="status" className="text-slate-400 text-sm">
          Đang tải trạng thái cấu hình từ Muse Core...
        </p>
      ) : (
        <>
          <section aria-labelledby="providers-heading" className="space-y-4">
            <h2 id="providers-heading" className="text-lg font-semibold text-slate-100">
              1. Kết nối Provider Server-side
            </h2>
            <div className="grid gap-4 md:grid-cols-1">
              {providers.map((prov) => {
                const inputId = `secret-input-${prov.provider}`;
                const isBusy = busyProvider === prov.provider;
                return (
                  <div
                    key={prov.provider}
                    className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h3 className="font-medium text-white">{PROVIDER_LABELS[prov.provider]}</h3>
                        <p className="text-xs text-slate-400 mt-0.5">
                          Models: {prov.models.join(", ")} · Nguồn khóa:{" "}
                          <code className="text-slate-300">{prov.source}</code>
                        </p>
                      </div>
                      <div className="flex items-center gap-2 text-xs">
                        <span
                          className={`px-2.5 py-1 rounded-full font-medium ${
                            prov.configured
                              ? "bg-emerald-950 text-emerald-300 border border-emerald-700"
                              : "bg-slate-800 text-slate-300 border border-slate-700"
                          }`}
                        >
                          {prov.configured ? "Đã cấu hình" : "Chưa cấu hình"}
                        </span>
                        <span
                          className={`px-2.5 py-1 rounded-full ${
                            prov.verification_status === "ok"
                              ? "bg-indigo-950 text-indigo-200 border border-indigo-700"
                              : prov.verification_status === "failed"
                                ? "bg-rose-950 text-rose-200 border border-rose-700"
                                : "bg-slate-800 text-slate-400"
                          }`}
                        >
                          Xác minh: {prov.verification_status}
                        </span>
                      </div>
                    </div>

                    {!prov.writable ? (
                      <p className="text-xs text-amber-300 bg-amber-950/40 border border-amber-800/60 rounded px-3 py-2">
                        Khóa này đang được cấp từ biến môi trường của tiến trình server (chế độ chỉ đọc trên UI).
                      </p>
                    ) : (
                      <form onSubmit={(e) => void handleSaveSecret(prov.provider, e)} className="flex flex-wrap gap-2">
                        <label htmlFor={inputId} className="sr-only">
                          API Key cho {prov.provider}
                        </label>
                        <input
                          id={inputId}
                          type="password"
                          autoComplete="off"
                          placeholder={`Dán khóa bí mật mới cho ${prov.provider} (write-only)...`}
                          value={secretInputs[prov.provider]}
                          onChange={(e) =>
                            setSecretInputs((prev) => ({ ...prev, [prov.provider]: e.target.value }))
                          }
                          disabled={isBusy}
                          className="flex-1 min-w-[240px] rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                        />
                        <button
                          type="submit"
                          disabled={isBusy || !secretInputs[prov.provider].trim()}
                          className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-sm font-medium text-white"
                        >
                          Lưu Secret
                        </button>
                        {prov.configured ? (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleDeleteSecret(prov.provider)}
                            className="px-3 py-2 rounded-lg border border-rose-800 text-rose-300 hover:bg-rose-950 text-sm"
                          >
                            Xóa khóa
                          </button>
                        ) : null}
                      </form>
                    )}

                    <div className="flex items-center justify-between text-xs text-slate-400 pt-1">
                      <span>
                        Lần kiểm tra gần nhất:{" "}
                        {prov.last_verified_at ? new Date(prov.last_verified_at).toLocaleString("vi-VN") : "Chưa có"}
                      </span>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => void handleVerifyProvider(prov.provider)}
                        className="px-3 py-1.5 rounded border border-slate-700 hover:bg-slate-800 text-slate-200"
                      >
                        Kiểm tra kết nối
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          <section aria-labelledby="budgets-heading" className="rounded-xl border border-slate-800 bg-slate-900/60 p-5">
            <h2 id="budgets-heading" className="text-lg font-semibold text-slate-100 mb-3">
              2. Trần Ngân sách Tự động (Minor Units — ví dụ USD cents)
            </h2>
            <form onSubmit={(e) => void handleSaveBudget(e)} className="grid gap-4 sm:grid-cols-3 items-end">
              <div>
                <label htmlFor="budget-project" className="block text-xs font-medium text-slate-300 mb-1">
                  Trần mỗi Dự án Video (minor units)
                </label>
                <input
                  id="budget-project"
                  type="number"
                  min={0}
                  value={projectMinor}
                  onChange={(e) => setProjectMinor(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
              <div>
                <label htmlFor="budget-run" className="block text-xs font-medium text-slate-300 mb-1">
                  Trần mỗi Lần chạy Job (minor units)
                </label>
                <input
                  id="budget-run"
                  type="number"
                  min={0}
                  value={runMinor}
                  onChange={(e) => setRunMinor(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
              <div className="flex gap-2">
                <div className="w-24">
                  <label htmlFor="budget-currency" className="block text-xs font-medium text-slate-300 mb-1">
                    Tiền tệ
                  </label>
                  <input
                    id="budget-currency"
                    type="text"
                    maxLength={3}
                    value={currency}
                    onChange={(e) => setCurrency(e.target.value.toUpperCase())}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white uppercase"
                  />
                </div>
                <button
                  type="submit"
                  disabled={savingBudget}
                  className="flex-1 px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-sm font-medium text-white"
                >
                  Lưu Ngân sách
                </button>
              </div>
            </form>
          </section>
        </>
      )}
    </div>
  );
}
