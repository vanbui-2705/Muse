import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { MuseApiError, museApi } from "../../api/client";
import type { Channel } from "../../api/types";
import { ErrorBanner } from "../../components/Layout";

export function ChannelListPage() {
  const navigate = useNavigate();
  const [channels, setChannels] = useState<Channel[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<MuseApiError | null>(null);

  const [name, setName] = useState("");
  const [niche, setNiche] = useState("");
  const [language, setLanguage] = useState("vi");
  const [goals, setGoals] = useState("");
  const [audienceHint, setAudienceHint] = useState("");
  const [creating, setCreating] = useState(false);

  const loadChannels = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await museApi.listChannels();
      setChannels(res.channels);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadChannels();
  }, [loadChannels]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const created = await museApi.createChannel({
        name: name.trim(),
        platform: "youtube",
        profile: {
          niche: niche.trim(),
          language: language.trim() || "vi",
          goals: goals.trim(),
          target_audience_hint: audienceHint.trim(),
        },
      });
      navigate(`/channels/${created.id}`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-bold text-white">Kênh YouTube Sở hữu (Channel-First Pipeline)</h1>
        <p className="text-sm text-slate-400 mt-1">
          Bước 1 của lộ trình P0: Thiết lập kênh sở hữu → nhập các ví dụ mẫu được phép phân tích → duyệt khóa phiên bản{" "}
          <code>ChannelSkill</code> trước khi sinh kịch bản video.
        </p>
      </div>

      <ErrorBanner error={error} onRetry={loadChannels} />

      <div className="grid gap-6 lg:grid-cols-12">
        <section aria-labelledby="channel-list-heading" className="lg:col-span-7 space-y-4">
          <h2 id="channel-list-heading" className="text-lg font-semibold text-slate-100">
            Danh sách Kênh
          </h2>

          {loading ? (
            <p role="status" className="text-sm text-slate-400">
              Đang tải danh sách kênh...
            </p>
          ) : channels.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-700 bg-slate-900/40 p-6 text-sm text-slate-300 space-y-2">
              <p className="font-medium text-white">Chưa có kênh sở hữu nào được tạo.</p>
              <p className="text-slate-400">
                Hãy điền biểu mẫu bên phải để khởi tạo <strong>Kênh A</strong>, sau đó nhập tối thiểu 1–5 ví dụ mẫu của
                kênh để hệ thống phân tích <code>Channel DNA</code>.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {channels.map((ch) => (
                <div
                  key={ch.id}
                  className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 flex flex-wrap items-center justify-between gap-4"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <Link to={`/channels/${ch.id}`} className="text-base font-semibold text-white hover:underline">
                        {ch.name}
                      </Link>
                      <span className="px-2 py-0.5 rounded text-xs bg-slate-800 text-slate-300">{ch.status}</span>
                    </div>
                    <p className="text-xs text-slate-400">
                      Ngách: {ch.profile.niche || "Chưa mô tả"} · Ngôn ngữ: {ch.profile.language} · Ví dụ mẫu:{" "}
                      <strong className="text-slate-200">{ch.examples_count}</strong>
                    </p>
                    <p className="text-xs">
                      {ch.latest_approved_skill ? (
                        <span className="text-emerald-400 font-medium">
                          ChannelSkill đang hiệu lực: v{ch.latest_approved_skill.version} (Approved)
                        </span>
                      ) : ch.latest_skill ? (
                        <span className="text-amber-300">
                          Có bản nháp ChannelSkill v{ch.latest_skill.version} ({ch.latest_skill.status}) — chờ duyệt
                        </span>
                      ) : (
                        <span className="text-slate-500">Chưa có ChannelSkill</span>
                      )}
                    </p>
                  </div>
                  <div className="flex items-center gap-2 text-xs">
                    <Link
                      to={`/channels/${ch.id}`}
                      className="px-3 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-white font-medium"
                    >
                      Quản lý ví dụ
                    </Link>
                    <Link
                      to={`/channels/${ch.id}/analysis`}
                      className="px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-medium"
                    >
                      Channel DNA
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section
          aria-labelledby="create-channel-heading"
          className="lg:col-span-5 rounded-xl border border-slate-800 bg-slate-900/60 p-5"
        >
          <h2 id="create-channel-heading" className="text-lg font-semibold text-white mb-4">
            Tạo Kênh Sở hữu Mới
          </h2>
          <form onSubmit={(e) => void handleCreate(e)} className="space-y-3">
            <div>
              <label htmlFor="ch-name" className="block text-xs font-medium text-slate-300 mb-1">
                Tên Kênh YouTube *
              </label>
              <input
                id="ch-name"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Ví dụ: Tài Chính Phổ Thông Shorts"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label htmlFor="ch-niche" className="block text-xs font-medium text-slate-300 mb-1">
                Chủ đề / Ngách chính (Niche)
              </label>
              <input
                id="ch-niche"
                value={niche}
                onChange={(e) => setNiche(e.target.value)}
                placeholder="Ví dụ: Quản lý chi tiêu & tiết kiệm cho người mới đi làm"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>
            <div className="grid grid-cols-3 gap-3">
              <div>
                <label htmlFor="ch-lang" className="block text-xs font-medium text-slate-300 mb-1">
                  Ngôn ngữ
                </label>
                <input
                  id="ch-lang"
                  value={language}
                  onChange={(e) => setLanguage(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
              <div className="col-span-2">
                <label htmlFor="ch-audience" className="block text-xs font-medium text-slate-300 mb-1">
                  Gợi ý tệp người xem mục tiêu
                </label>
                <input
                  id="ch-audience"
                  value={audienceHint}
                  onChange={(e) => setAudienceHint(e.target.value)}
                  placeholder="22-30 tuổi, văn phòng..."
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
            </div>
            <div>
              <label htmlFor="ch-goals" className="block text-xs font-medium text-slate-300 mb-1">
                Mục tiêu vận hành kênh
              </label>
              <textarea
                id="ch-goals"
                rows={2}
                value={goals}
                onChange={(e) => setGoals(e.target.value)}
                placeholder="Đăng đều Shorts 35-55s, thông tin có nguồn rõ ràng..."
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
              />
            </div>
            <button
              type="submit"
              disabled={creating || !name.trim()}
              className="w-full py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-sm font-medium text-white"
            >
              {creating ? "Đang khởi tạo..." : "Khởi tạo Kênh"}
            </button>
          </form>
        </section>
      </div>
    </div>
  );
}
