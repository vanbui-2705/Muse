import { type ChangeEvent, type FormEvent, useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { MuseApiError, museApi } from "../../api/client";
import type {
  HighlightCandidate,
  MediaAssetRecord,
  ReframeLayoutMode,
  SmartEditRenderResult,
  VideoProject,
} from "../../api/types";
import { ErrorBanner } from "../../components/Layout";

const SAMPLE_SRT = `1
00:00:00,000 --> 00:00:05,500
Tại sao 80% người mới xây kênh thường bỏ cuộc ngay trong tháng đầu tiên?

2
00:00:05,700 --> 00:00:12,000
Bí quyết nằm ở việc tận dụng code cắt khoảng lặng và phụ đề tự động để không tốn chi phí token.
`;

export function SmartEditPage() {
  const [projects, setProjects] = useState<VideoProject[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [projectAssets, setProjectAssets] = useState<MediaAssetRecord[]>([]);

  const [srtText, setSrtText] = useState(SAMPLE_SRT);
  const [highlights, setHighlights] = useState<HighlightCandidate[]>([]);

  const [primaryAssetId, setPrimaryAssetId] = useState("");
  const [secondaryAssetId, setSecondaryAssetId] = useState("");
  const [layoutMode, setLayoutMode] = useState<ReframeLayoutMode>("blur_canvas_16x9");
  const [clipStartMs, setClipStartMs] = useState<string>("");
  const [clipEndMs, setClipEndMs] = useState<string>("");
  const [trimSilence, setTrimSilence] = useState(true);
  const [normalizeLufs, setNormalizeLufs] = useState(true);

  const [brollQuery, setBrollQuery] = useState("minimalist workspace");
  const [brollKind, setBrollKind] = useState<"image" | "video">("image");
  const [uploadRights, setUploadRights] = useState("owned_channel_original");

  const [renderResult, setRenderResult] = useState<SmartEditRenderResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MuseApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadProjects = useCallback(async () => {
    setError(null);
    try {
      const res = await museApi.listProjects();
      setProjects(res.projects);
      const firstId = res.projects[0]?.id || "";
      setSelectedProjectId((prev) => prev || firstId);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setLoading(false);
    }
  }, []);

  const loadAssetsForProject = useCallback(async (projId: string) => {
    if (!projId) {
      setProjectAssets([]);
      return;
    }
    try {
      const res = await museApi.listProjectAssets(projId);
      setProjectAssets(res.assets);
      const firstVid = res.assets.find((a) => a.kind === "video");
      if (firstVid) {
        setPrimaryAssetId((prev) => prev || firstVid.id);
      }
    } catch {
      setProjectAssets([]);
    }
  }, []);

  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  useEffect(() => {
    if (selectedProjectId) {
      void loadAssetsForProject(selectedProjectId);
    }
  }, [selectedProjectId, loadAssetsForProject]);

  const handleScanHighlights = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await museApi.scanSmartEditHighlights({
        transcript_text: srtText,
        min_sec: 15,
        max_sec: 55,
        max_clips: 5,
      });
      setHighlights(res.highlights);
      setNotice(
        `Đã phân tích ${res.total_cues_parsed} câu phụ đề bằng thuật toán Python (0 AI Token) và lọc ra ${res.highlights.length} đoạn Highlight tốt nhất.`
      );
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleUploadSourceVideo = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !selectedProjectId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("kind", file.type.startsWith("image/") ? "image" : "video");
      fd.append("rights_basis", uploadRights);
      fd.append("source_note", "Uploaded via Zero-Token Smart Edit Studio");
      const uploaded = await museApi.uploadProjectAsset(selectedProjectId, fd);
      await loadAssetsForProject(selectedProjectId);
      if (uploaded.kind === "video") {
        setPrimaryAssetId(uploaded.id);
      } else {
        setSecondaryAssetId(uploaded.id);
      }
      setNotice(`Đã tải lên tư liệu ${uploaded.id} (${uploaded.kind}, rights=${uploaded.rights_basis}).`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  };

  const handleFetchStockBroll = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedProjectId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const asset = await museApi.fetchProjectStockBroll(selectedProjectId, {
        query: brollQuery.trim(),
        kind: brollKind,
      });
      await loadAssetsForProject(selectedProjectId);
      setSecondaryAssetId(asset.id);
      setNotice(`Đã nhập B-Roll miễn phí ${asset.id} (${asset.rights_basis}) vào dự án.`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleRunSmartRender = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedProjectId || !primaryAssetId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await museApi.renderProjectSmartEdit(selectedProjectId, {
        primary_asset_id: primaryAssetId,
        secondary_asset_id: layoutMode === "split_top_bottom" && secondaryAssetId ? secondaryAssetId : null,
        layout_mode: layoutMode,
        clip_start_ms: clipStartMs.trim() ? Number(clipStartMs) : null,
        clip_end_ms: clipEndMs.trim() ? Number(clipEndMs) : null,
        trim_silence: trimSilence,
        normalize_lufs: normalizeLufs,
        subtitle_text: srtText,
      });
      setRenderResult(res);
      setNotice(
        `Đã dựng xong MP4 9:16 (${res.artifact.id}) bằng FFmpeg với 0 AI Token! Đã cắt ${res.stats.silences_removed_count} khoảng lặng (${res.stats.input_duration_ms}ms → ${res.stats.output_duration_ms}ms).`
      );
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const videoAssets = projectAssets.filter((a) => a.kind === "video");
  const secondaryCandidates = projectAssets.filter((a) => a.kind === "video" || a.kind === "image");

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-semibold text-white">
              Smart Clipper &amp; B-Roll Remix Studio
            </h1>
            <span className="px-2.5 py-0.5 rounded-full bg-emerald-950 border border-emerald-700 text-xs font-semibold text-emerald-300">
              0 AI Token ($0.00)
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-0.5">
            Cắt highlight từ video dài/podcast (<code>wf-10</code>), tự động cắt khoảng lặng, chuyển khung{" "}
            <code>16:9 → 9:16</code> nền mờ hoặc chia đôi màn hình kèm B-Roll <code>Pexels</code> miễn phí (<code>wf-09 / wf-11</code>).
          </p>
        </div>
      </div>

      <ErrorBanner error={error} onRetry={loadProjects} />

      {notice ? (
        <div role="status" className="rounded-lg border border-emerald-700/80 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200">
          {notice}
        </div>
      ) : null}

      {/* Section 1: Zero-Token SRT / VTT Highlight Clipper */}
      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
        <div>
          <h2 className="text-base font-semibold text-white">
            1. Quét Đoạn Highlight từ Phụ đề <code>.srt</code> / <code>.vtt</code> (0 AI Token)
          </h2>
          <p className="text-xs text-slate-400">
            Dán phụ đề của podcast/video dài để thuật toán tự chấm điểm câu hỏi mở đầu, con số dẫn chứng và nhịp nói mà không tốn token LLM.
          </p>
        </div>

        <form onSubmit={handleScanHighlights} className="space-y-3">
          <textarea
            aria-label="Nội dung phụ đề SRT hoặc VTT"
            rows={5}
            value={srtText}
            onChange={(e) => setSrtText(e.target.value)}
            className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 font-mono text-xs text-slate-100"
          />
          <button
            type="submit"
            disabled={busy || !srtText.trim()}
            className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-semibold text-white"
          >
            Quét Đoạn Hay Nhất (0 Token)
          </button>
        </form>

        {highlights.length > 0 ? (
          <div className="grid gap-3 md:grid-cols-2 pt-2">
            {highlights.map((h, idx) => (
              <div key={idx} className="rounded-lg border border-slate-800 bg-slate-950/80 p-3.5 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono text-indigo-300">
                    {(h.start_ms / 1000).toFixed(1)}s → {(h.end_ms / 1000).toFixed(1)}s ({h.duration_seconds}s)
                  </span>
                  <span className="px-2 py-0.5 rounded bg-emerald-950 border border-emerald-700 text-emerald-300 font-semibold">
                    Điểm Hook: {h.score}
                  </span>
                </div>
                <p className="font-semibold text-white">&ldquo;{h.hook_preview}&rdquo;</p>
                <p className="text-[11px] text-slate-400">{h.reasons.join(" · ")}</p>
                <button
                  type="button"
                  onClick={() => {
                    setClipStartMs(String(h.start_ms));
                    setClipEndMs(String(h.end_ms));
                  }}
                  className="px-3 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-100 font-medium"
                >
                  Chọn Khung Giờ Cắt Này
                </button>
              </div>
            ))}
          </div>
        ) : null}
      </section>

      {/* Section 2: Multi-Source B-Roll & Deterministic FFmpeg Auto-Editor */}
      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-5">
        <div>
          <h2 className="text-base font-semibold text-white">
            2. Bàn Dựng Tự Động FFmpeg &amp; Ghép Stock B-Roll Hợp Lệ (<code>wf-09</code> &amp; <code>wf-11</code>)
          </h2>
          <p className="text-xs text-slate-400">
            Tuân thủ chính sách chống &ldquo;Reused Content&rdquo; của YouTube: bắt buộc ghi rõ nguồn bản quyền (<code>rights_basis</code>) và biến đổi bố cục + phụ đề Karaoke.
          </p>
        </div>

        {loading ? (
          <p className="text-xs text-slate-400">Đang tải danh sách dự án...</p>
        ) : projects.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-700 p-4 text-xs text-slate-300">
            Cần tạo ít nhất 1 dự án trước khi render.{" "}
            <Link to="/projects/new" className="text-indigo-400 underline">
              Tạo dự án mới tại đây
            </Link>
            .
          </div>
        ) : (
          <>
            <div className="grid gap-4 md:grid-cols-3 text-xs">
              <label className="block text-slate-300">
                Dự án đích nhận Video Render
                <select
                  aria-label="Dự án nhận bản dựng Smart Edit"
                  value={selectedProjectId}
                  onChange={(e) => setSelectedProjectId(e.target.value)}
                  className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white"
                >
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.topic} ({p.channel_name})
                    </option>
                  ))}
                </select>
              </label>

              <label className="block text-slate-300">
                Nguồn bản quyền khi tải video máy lên
                <select
                  value={uploadRights}
                  onChange={(e) => setUploadRights(e.target.value)}
                  className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white"
                >
                  <option value="owned_channel_original">Video gốc của kênh sở hữu (Owned Original)</option>
                  <option value="royalty_free_licensed">Tư liệu có giấy phép thương mại (Royalty-Free)</option>
                  <option value="cc_by_transformative">Creative Commons CC-BY (có bình luận biến đổi)</option>
                </select>
              </label>

              <label className="block text-slate-300">
                Tải Video Nguồn (16:9 hoặc 9:16 MP4) / B-Roll
                <input
                  type="file"
                  accept="video/mp4,image/png,image/jpeg"
                  disabled={busy}
                  onChange={(e) => void handleUploadSourceVideo(e)}
                  className="mt-1 block w-full text-xs text-slate-300 file:mr-3 file:rounded-lg file:border-0 file:bg-slate-800 file:px-3 file:py-1.5 file:text-xs file:text-white hover:file:bg-slate-700"
                />
              </label>
            </div>

            {/* Free Pexels Stock B-Roll Importer */}
            <form onSubmit={handleFetchStockBroll} className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-800 bg-slate-950/60 p-3.5 text-xs">
              <label className="flex-1 min-w-[200px] text-slate-300">
                Tìm B-Roll Dọc Miễn Phí từ Pexels API (0 USD — cài key ở <code>/settings</code> hoặc dùng mẫu offline)
                <input
                  type="text"
                  value={brollQuery}
                  onChange={(e) => setBrollQuery(e.target.value)}
                  placeholder="coding desk, nature rain, coffee aesthetic..."
                  className="mt-1 w-full rounded-lg bg-slate-900 border border-slate-700 px-3 py-1.5 text-white"
                />
              </label>
              <label className="text-slate-300">
                Loại B-Roll
                <select
                  value={brollKind}
                  onChange={(e) => setBrollKind(e.target.value as "image" | "video")}
                  className="mt-1 block rounded-lg bg-slate-900 border border-slate-700 px-3 py-1.5 text-white"
                >
                  <option value="image">Ảnh dọc (Photo)</option>
                  <option value="video">Video dọc (MP4)</option>
                </select>
              </label>
              <button
                type="submit"
                disabled={busy}
                className="px-3.5 py-1.5 rounded-lg border border-indigo-700 bg-indigo-950/70 hover:bg-indigo-900 text-indigo-200 font-medium"
              >
                Tải Stock B-Roll Vào Dự Án
              </button>
            </form>

            {/* Main Deterministic FFmpeg Smart Render Form */}
            <form onSubmit={handleRunSmartRender} className="grid gap-4 md:grid-cols-3 text-xs pt-1">
              <label className="block text-slate-300">
                Video Chính (Primary Clip)
                <select
                  aria-label="Chọn Video Chính"
                  value={primaryAssetId}
                  onChange={(e) => setPrimaryAssetId(e.target.value)}
                  className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white"
                >
                  <option value="">-- Chọn video MP4 đã tải lên --</option>
                  {videoAssets.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.id} ({a.rights_basis})
                    </option>
                  ))}
                </select>
              </label>

              <label className="block text-slate-300">
                Bố cục Chuyển khung 9:16
                <select
                  aria-label="Bố cục Chuyển khung 9:16"
                  value={layoutMode}
                  onChange={(e) => setLayoutMode(e.target.value as ReframeLayoutMode)}
                  className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white"
                >
                  <option value="blur_canvas_16x9">blur_canvas_16x9 (16:9 Nền mờ Podcast/Tin tức)</option>
                  <option value="split_top_bottom">split_top_bottom (Chia đôi Trên = Chính / Dưới = B-Roll)</option>
                  <option value="center_crop">center_crop (Cắt dọc trung tâm 1080×1920)</option>
                </select>
              </label>

              <label className="block text-slate-300">
                B-Roll Nửa Dưới (khi chọn <code>split_top_bottom</code>)
                <select
                  value={secondaryAssetId}
                  onChange={(e) => setSecondaryAssetId(e.target.value)}
                  disabled={layoutMode !== "split_top_bottom"}
                  className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white disabled:opacity-40"
                >
                  <option value="">-- Chọn B-Roll phụ --</option>
                  {secondaryCandidates.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.id} ({a.kind} · {a.rights_basis})
                    </option>
                  ))}
                </select>
              </label>

              <label className="block text-slate-300">
                Cắt từ mốc (ms — để trống = từ đầu)
                <input
                  type="number"
                  min={0}
                  value={clipStartMs}
                  onChange={(e) => setClipStartMs(e.target.value)}
                  placeholder="Ví dụ: 20000"
                  className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white"
                />
              </label>

              <label className="block text-slate-300">
                Cắt đến mốc (ms — để trống = hết clip)
                <input
                  type="number"
                  min={0}
                  value={clipEndMs}
                  onChange={(e) => setClipEndMs(e.target.value)}
                  placeholder="Ví dụ: 48000"
                  className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white"
                />
              </label>

              <div className="flex flex-col justify-center gap-2 pt-3">
                <label className="flex items-center gap-2 text-slate-200">
                  <input
                    type="checkbox"
                    checked={trimSilence}
                    onChange={(e) => setTrimSilence(e.target.checked)}
                  />
                  Tự động cắt khoảng lặng (Jump-Cut Silence)
                </label>
                <label className="flex items-center gap-2 text-slate-200">
                  <input
                    type="checkbox"
                    checked={normalizeLufs}
                    onChange={(e) => setNormalizeLufs(e.target.checked)}
                  />
                  Chuẩn hóa âm lượng phát sóng (-14 LUFS)
                </label>
              </div>

              <div className="md:col-span-3 flex flex-wrap items-center gap-3 pt-2">
                <button
                  type="submit"
                  disabled={busy || !primaryAssetId}
                  className="px-5 py-2.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-xs font-semibold text-white"
                >
                  Render Smart Short (0 AI Token)
                </button>
                {renderResult ? (
                  <Link
                    to={`/projects/${selectedProjectId}/review`}
                    className="px-4 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white"
                  >
                    Sang Duyệt Final G2 &amp; Đăng YouTube →
                  </Link>
                ) : null}
              </div>
            </form>
          </>
        )}
      </section>
    </div>
  );
}
