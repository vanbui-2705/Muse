import { type FormEvent, useCallback, useEffect, useState } from "react";
import { MuseApiError, museApi } from "../../api/client";
import type { BudgetSettings, ProviderConfigStatus, ProviderKey, RuntimeBackendsSettings } from "../../api/types";
import { ErrorBanner } from "../../components/Layout";

const PROVIDER_LABELS: Record<ProviderKey, string> = {
  meta: "LLM & Image Primary API (Meta / OpenAI / Gemini)",
  tts: "Text-to-Speech (Google Cloud / OpenAI / SAPI)",
  youtube: "YouTube Data & Analytics API (OAuth Client Secret)",
  notify: "Operator Alerts (Webhook URL / Telegram Bot Token)",
  pexels: "Pexels Stock Video & Photo API (0 USD Royalty-Free B-Roll)",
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
    notify: "",
    pexels: "",
  });
  const [busyProvider, setBusyProvider] = useState<ProviderKey | null>(null);

  const [projectMinor, setProjectMinor] = useState<number>(500);
  const [runMinor, setRunMinor] = useState<number>(150);
  const [currency, setCurrency] = useState<string>("USD");
  const [savingBudget, setSavingBudget] = useState(false);

  const [runtimeCfg, setRuntimeCfg] = useState<RuntimeBackendsSettings>({
    llm_backend: "fake",
    llm_model: "",
    image_backend: "fake",
    tts_backend: "fake",
    tts_voice_name: "vi-VN-Neural2-D",
    youtube_backend: "fake",
    youtube_client_id: "",
    oauth_redirect_uri: "http://127.0.0.1:8000/api/v1/channels/oauth/callback",
  });
  const [savingRuntime, setSavingRuntime] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [provRes, budRes, rtRes] = await Promise.all([
        museApi.listProviders(),
        museApi.getBudgets(),
        museApi.getRuntimeBackends().catch(() => null),
      ]);
      setProviders(provRes.providers);
      setBudgets(budRes);
      setProjectMinor(budRes.per_project_minor);
      setRunMinor(budRes.per_run_minor);
      setCurrency(budRes.currency);
      if (rtRes) {
        setRuntimeCfg(rtRes);
      }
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

  const handleSaveRuntime = async (e: FormEvent) => {
    e.preventDefault();
    setSavingRuntime(true);
    setError(null);
    setNotice(null);
    try {
      const saved = await museApi.saveRuntimeBackends({
        llm_backend: runtimeCfg.llm_backend,
        llm_model: runtimeCfg.llm_model,
        image_backend: runtimeCfg.image_backend,
        tts_backend: runtimeCfg.tts_backend,
        tts_voice_name: runtimeCfg.tts_voice_name,
        youtube_backend: runtimeCfg.youtube_backend,
        youtube_client_id: runtimeCfg.youtube_client_id,
      });
      setRuntimeCfg(saved);
      setNotice(
        `Đã kích hoạt nóng chế độ chạy: LLM=${saved.llm_backend} · Image=${saved.image_backend} · TTS=${saved.tts_backend} · YouTube=${saved.youtube_backend} (không cần khởi động lại server).`
      );
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setSavingRuntime(false);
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

          <section className="rounded-xl border border-indigo-800/70 bg-slate-900/70 p-5 space-y-4">
            <div>
              <h2 className="text-lg font-semibold text-white">
                3. Chế độ Vận hành Thực tế (Plug-and-Play Runtime Switcher)
              </h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Sau khi dán API Key ở mục 1 bên trên, chỉ cần chọn nhà cung cấp thật tại đây và bấm{" "}
                <strong>Kích hoạt Chế độ Chạy</strong> — hệ thống áp dụng ngay lập tức mà không cần sửa <code>.env</code> hay khởi động lại server.
              </p>
            </div>

            <form onSubmit={(e) => void handleSaveRuntime(e)} className="grid gap-4 sm:grid-cols-3 text-xs">
              <label className="block text-slate-300">
                LLM Backend (DNA / Ideation / Script)
                <select
                  aria-label="Chế độ LLM Backend"
                  value={runtimeCfg.llm_backend}
                  onChange={(e) =>
                    setRuntimeCfg((prev) => ({
                      ...prev,
                      llm_backend: e.target.value as RuntimeBackendsSettings["llm_backend"],
                    }))
                  }
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                >
                  <option value="fake">fake (Chạy thử Offline - 0 USD)</option>
                  <option value="gemini">gemini (Google Gemini API)</option>
                  <option value="openai">openai (OpenAI ChatGPT API)</option>
                  <option value="meta">meta (Meta Model API)</option>
                </select>
              </label>

              <label className="block text-slate-300">
                Tên Model LLM (để trống = tự chọn chuẩn)
                <input
                  type="text"
                  placeholder="gemini-2.5-flash / gpt-4o-mini..."
                  value={runtimeCfg.llm_model}
                  onChange={(e) => setRuntimeCfg((prev) => ({ ...prev, llm_model: e.target.value }))}
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </label>

              <label className="block text-slate-300">
                Image Backend (Ảnh từng cảnh 9:16)
                <select
                  aria-label="Chế độ Image Backend"
                  value={runtimeCfg.image_backend}
                  onChange={(e) =>
                    setRuntimeCfg((prev) => ({
                      ...prev,
                      image_backend: e.target.value as RuntimeBackendsSettings["image_backend"],
                    }))
                  }
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                >
                  <option value="fake">fake (Khung đồ họa Offline - 0 USD)</option>
                  <option value="gemini">gemini (Google Imagen 3)</option>
                  <option value="openai">openai (OpenAI gpt-image-1 / DALL-E)</option>
                  <option value="meta">meta (Meta Muse Image)</option>
                </select>
              </label>

              <label className="block text-slate-300">
                TTS Backend (Giọng đọc thuyết minh)
                <select
                  aria-label="Chế độ TTS Backend"
                  value={runtimeCfg.tts_backend}
                  onChange={(e) =>
                    setRuntimeCfg((prev) => ({
                      ...prev,
                      tts_backend: e.target.value as RuntimeBackendsSettings["tts_backend"],
                    }))
                  }
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                >
                  <option value="fake">fake (Tone nhịp đọc Offline - 0 USD)</option>
                  <option value="windows_sapi">windows_sapi (Giọng Windows SAPI5 - 0 USD)</option>
                  <option value="google_cloud_tts">google_cloud_tts (Google Neural2 Tiếng Việt)</option>
                  <option value="openai_tts">openai_tts (OpenAI Audio Speech)</option>
                </select>
              </label>

              <label className="block text-slate-300">
                Mã Giọng đọc TTS (Voice Name)
                <input
                  type="text"
                  placeholder="vi-VN-Neural2-D hoặc alloy"
                  value={runtimeCfg.tts_voice_name}
                  onChange={(e) => setRuntimeCfg((prev) => ({ ...prev, tts_voice_name: e.target.value }))}
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </label>

              <label className="block text-slate-300">
                Chế độ Kênh YouTube (OAuth &amp; Upload)
                <select
                  aria-label="Chế độ YouTube Backend"
                  value={runtimeCfg.youtube_backend}
                  onChange={(e) =>
                    setRuntimeCfg((prev) => ({
                      ...prev,
                      youtube_backend: e.target.value as RuntimeBackendsSettings["youtube_backend"],
                    }))
                  }
                  className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                >
                  <option value="fake">fake (Mô phỏng an toàn Offline)</option>
                  <option value="official">official (YouTube Data &amp; Analytics API thật)</option>
                </select>
              </label>

              <div className="sm:col-span-2">
                <label className="block text-slate-300">
                  Google OAuth 2.0 Client ID (dành cho YouTube chế độ <code>official</code>; Client Secret nhập ở thẻ YouTube mục 1)
                  <input
                    type="text"
                    placeholder="xxxxxx.apps.googleusercontent.com"
                    value={runtimeCfg.youtube_client_id}
                    onChange={(e) => setRuntimeCfg((prev) => ({ ...prev, youtube_client_id: e.target.value }))}
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white font-mono"
                  />
                </label>
                <p className="text-[11px] text-slate-400 mt-1">
                  Authorized Redirect URI cần khai báo trong Google Cloud Console:{" "}
                  <code className="text-indigo-300 select-all">
                    {runtimeCfg.oauth_redirect_uri || "http://127.0.0.1:8000/api/v1/channels/oauth/callback"}
                  </code>
                </p>
              </div>

              <div className="flex items-end">
                <button
                  type="submit"
                  disabled={savingRuntime}
                  className="w-full px-4 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-sm font-semibold text-white"
                >
                  Kích hoạt Chế độ Chạy
                </button>
              </div>
            </form>
          </section>
        </>
      )}
    </div>
  );
}
