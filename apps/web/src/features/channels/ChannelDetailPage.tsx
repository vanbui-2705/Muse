import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { MuseApiError, museApi } from "../../api/client";
import type { Channel, ChannelExample, ChannelSkillVersion, ExampleSourceType, RightsBasis } from "../../api/types";
import { ErrorBanner } from "../../components/Layout";

export function ChannelDetailPage() {
  const { id = "" } = useParams();
  const [channel, setChannel] = useState<Channel | null>(null);
  const [examples, setExamples] = useState<ChannelExample[]>([]);
  const [skills, setSkills] = useState<ChannelSkillVersion[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<MuseApiError | null>(null);

  const [sourceType, setSourceType] = useState<ExampleSourceType>("manual_url");
  const [sourceRef, setSourceRef] = useState("");
  const [rightsBasis, setRightsBasis] = useState<RightsBasis>("owned_channel_manual");
  const [observedAt, setObservedAt] = useState(() => new Date().toISOString().slice(0, 16));
  const [title, setTitle] = useState("");
  const [transcript, setTranscript] = useState("");
  const [durationSec, setDurationSec] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [oauthBusy, setOauthBusy] = useState(false);

  const handleConnectYouTubeOAuth = async () => {
    if (!id) return;
    setOauthBusy(true);
    setError(null);
    try {
      const start = await museApi.startChannelOAuth(id);
      // In local fake mode, complete PKCE callback directly; in official mode, navigate/open Google OAuth consent
      if (start.mode === "fake" || (start.authorization_url.includes("accounts.google.com") && !start.authorization_url.includes("client_id="))) {
        await museApi.completeChannelOAuth(id, "local_dev_code", start.state);
        await loadAll();
      } else {
        window.location.assign(start.authorization_url);
      }
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setOauthBusy(false);
    }
  };

  const loadAll = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      const [ch, exRes, skRes] = await Promise.all([
        museApi.getChannel(id),
        museApi.listExamples(id),
        museApi.listSkillVersions(id),
      ]);
      setChannel(ch);
      setExamples(exRes.examples);
      setSkills(skRes.skill_versions);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleImportExample = async (e: FormEvent) => {
    e.preventDefault();
    if (!id || !sourceRef.trim() || !title.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      const isoDate = observedAt.endsWith("Z") ? observedAt : `${observedAt}:00Z`;
      await museApi.addExample(id, {
        source_type: sourceType,
        source_ref: sourceRef.trim(),
        observed_at: isoDate,
        rights_basis: rightsBasis,
        metadata: {
          title: title.trim(),
          transcript_or_script: transcript.trim() || undefined,
          duration_seconds: durationSec ? Number(durationSec) : null,
        },
      });
      setSourceRef("");
      setTitle("");
      setTranscript("");
      setDurationSec("");
      await loadAll();
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setSubmitting(false);
    }
  };

  if (loading) {
    return (
      <p role="status" className="text-sm text-slate-400">
        Đang tải dữ liệu kênh...
      </p>
    );
  }

  return (
    <div className="space-y-6">
      <nav aria-label="Breadcrumb" className="text-xs text-slate-400 flex items-center gap-2">
        <Link to="/channels" className="hover:text-white">
          Kênh sở hữu
        </Link>
        <span>/</span>
        <span className="text-slate-200">{channel?.name || id}</span>
      </nav>

      <ErrorBanner error={error} onRetry={loadAll} />

      {channel ? (
        <>
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 flex flex-wrap items-center justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold text-white">{channel.name}</h1>
              <p className="text-sm text-slate-400 mt-1">
                Ngách: {channel.profile.niche || "Chưa nhập"} · Ngôn ngữ: {channel.profile.language} · Trạng thái kết
                nối: <code>{channel.status}</code>
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-sm">
              {channel.status !== "connected" ? (
                <button
                  type="button"
                  disabled={oauthBusy}
                  onClick={() => void handleConnectYouTubeOAuth()}
                  className="px-3.5 py-2 rounded-lg border border-emerald-600 text-emerald-200 hover:bg-emerald-950/50 font-medium"
                >
                  {oauthBusy ? "Đang nối..." : "Kết nối YouTube OAuth"}
                </button>
              ) : (
                <>
                  <span className="px-3 py-2 rounded-lg bg-emerald-950/70 border border-emerald-700 text-emerald-300 text-xs font-semibold">
                    YouTube Connected ({channel.external_channel_id})
                  </span>
                  <button
                    type="button"
                    disabled={oauthBusy}
                    onClick={() =>
                      void museApi.syncOwnedChannelVideos(channel.id).then(() => loadAll())
                    }
                    className="px-3 py-2 rounded-lg border border-emerald-700 text-emerald-200 hover:bg-emerald-950/50 text-xs font-medium"
                  >
                    Đồng bộ Video Kênh Sở hữu (API)
                  </button>
                </>
              )}
              <Link
                to={`/channels/${channel.id}/analysis`}
                className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-medium"
              >
                Phân tích Channel DNA ({examples.length} mẫu)
              </Link>
              <Link
                to={`/channels/${channel.id}/intelligence`}
                className="px-3.5 py-2 rounded-lg border border-slate-700 hover:bg-slate-800 text-slate-200"
              >
                P1 Growth Loop
              </Link>
              {skills[0] ? (
                <Link
                  to={`/channels/${channel.id}/skills/${skills[0].id}`}
                  className="px-4 py-2 rounded-lg border border-slate-700 hover:bg-slate-800 text-slate-100"
                >
                  Mở ChannelSkill v{skills[0].version} ({skills[0].status})
                </Link>
              ) : null}
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-12">
            <section aria-labelledby="examples-heading" className="lg:col-span-7 space-y-3">
              <h2 id="examples-heading" className="text-lg font-semibold text-white">
                Ví dụ mẫu đã xác thực quyền ({examples.length})
              </h2>
              {examples.length === 0 ? (
                <div className="rounded-xl border border-dashed border-slate-700 p-5 text-sm text-slate-400">
                  Chưa có ví dụ nào. Hãy nhập ít nhất 1 video mẫu hoặc kịch bản thuộc quyền sở hữu của kênh ở khung bên
                  phải để mở khóa phân tích <code>Channel DNA</code>.
                </div>
              ) : (
                <div className="space-y-3">
                  {examples.map((ex) => (
                    <article key={ex.id} className="rounded-xl border border-slate-800 bg-slate-900/50 p-4 space-y-1.5">
                      <div className="flex items-start justify-between gap-2">
                        <h3 className="font-medium text-white text-sm">{ex.metadata.title}</h3>
                        <span className="px-2 py-0.5 rounded bg-emerald-950/80 border border-emerald-800 text-emerald-300 text-xs shrink-0">
                          {ex.rights_basis}
                        </span>
                      </div>
                      <p className="text-xs text-slate-400 break-all">
                        ID: <code>{ex.id}</code> · Nguồn ({ex.source_type}): {ex.source_ref}
                      </p>
                      <p className="text-xs text-slate-500">
                        Quan sát lúc: {new Date(ex.observed_at).toLocaleString("vi-VN")}
                        {ex.metadata.duration_seconds ? ` · Thời lượng: ${ex.metadata.duration_seconds}s` : ""}
                      </p>
                      {ex.metadata.transcript_or_script ? (
                        <p className="text-xs text-slate-300 bg-slate-950/80 rounded p-2 line-clamp-3">
                          {ex.metadata.transcript_or_script}
                        </p>
                      ) : null}
                    </article>
                  ))}
                </div>
              )}
            </section>

            <section
              aria-labelledby="import-example-heading"
              className="lg:col-span-5 rounded-xl border border-slate-800 bg-slate-900/60 p-5"
            >
              <h2 id="import-example-heading" className="text-lg font-semibold text-white mb-3">
                Nhập Ví dụ Mẫu được phép dùng
              </h2>
              <form onSubmit={(e) => void handleImportExample(e)} className="space-y-3">
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label htmlFor="ex-source-type" className="block text-xs font-medium text-slate-300 mb-1">
                      Loại nguồn
                    </label>
                    <select
                      id="ex-source-type"
                      value={sourceType}
                      onChange={(e) => setSourceType(e.target.value as ExampleSourceType)}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-white"
                    >
                      <option value="manual_url">URL video kênh sở hữu</option>
                      <option value="manual_text">Bản kịch bản tự biên</option>
                      <option value="owned_api_video">YouTube Owned API ID</option>
                    </select>
                  </div>
                  <div>
                    <label htmlFor="ex-rights" className="block text-xs font-medium text-slate-300 mb-1">
                      Cơ sở quyền sử dụng *
                    </label>
                    <select
                      id="ex-rights"
                      value={rightsBasis}
                      onChange={(e) => setRightsBasis(e.target.value as RightsBasis)}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-white"
                    >
                      <option value="owned_channel_manual">Kênh sở hữu (nhập tay)</option>
                      <option value="user_created">Tác giả tự biên soạn</option>
                      <option value="owned_channel_api">Kênh sở hữu (Official API)</option>
                    </select>
                  </div>
                </div>

                <div>
                  <label htmlFor="ex-ref" className="block text-xs font-medium text-slate-300 mb-1">
                    Đường dẫn / Mã định danh nguồn (source_ref) *
                  </label>
                  <input
                    id="ex-ref"
                    required
                    value={sourceRef}
                    onChange={(e) => setSourceRef(e.target.value)}
                    placeholder="https://youtube.com/shorts/... hoặc script-01"
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                </div>

                <div className="grid grid-cols-3 gap-2">
                  <div className="col-span-2">
                    <label htmlFor="ex-observed" className="block text-xs font-medium text-slate-300 mb-1">
                      Thời điểm ghi nhận *
                    </label>
                    <input
                      id="ex-observed"
                      type="datetime-local"
                      required
                      value={observedAt}
                      onChange={(e) => setObservedAt(e.target.value)}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-white"
                    />
                  </div>
                  <div>
                    <label htmlFor="ex-dur" className="block text-xs font-medium text-slate-300 mb-1">
                      Thời lượng (s)
                    </label>
                    <input
                      id="ex-dur"
                      type="number"
                      min={1}
                      max={3600}
                      value={durationSec}
                      onChange={(e) => setDurationSec(e.target.value)}
                      placeholder="45"
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-white"
                    />
                  </div>
                </div>

                <div>
                  <label htmlFor="ex-title" className="block text-xs font-medium text-slate-300 mb-1">
                    Tiêu đề video mẫu *
                  </label>
                  <input
                    id="ex-title"
                    required
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder="Tiêu đề thực tế của video mẫu"
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                </div>

                <div>
                  <label htmlFor="ex-transcript" className="block text-xs font-medium text-slate-300 mb-1">
                    Lời thoại / Transcript (khuyến nghị để bóc tách Hook &amp; Xưng hô)
                  </label>
                  <textarea
                    id="ex-transcript"
                    rows={4}
                    value={transcript}
                    onChange={(e) => setTranscript(e.target.value)}
                    placeholder="Dán lời bình thực tế của video mẫu..."
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                </div>

                <button
                  type="submit"
                  disabled={submitting || !sourceRef.trim() || !title.trim()}
                  className="w-full py-2.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-sm font-medium text-white"
                >
                  {submitting ? "Đang lưu..." : "Thêm Ví dụ vào Kênh"}
                </button>
              </form>
            </section>
          </div>
        </>
      ) : null}
    </div>
  );
}
