import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { MuseApiError, museApi } from "../../api/client";
import type { JobRecord, MediaAssetRecord, TemplateId, VideoManifestRecord, VideoProject } from "../../api/types";
import { ErrorBanner } from "../../components/Layout";
import { ProjectStageNav } from "../../components/ProjectStageNav";

const TERMINAL_JOB_STATES = new Set(["succeeded", "failed", "cancelled"]);

export function ProductionPage() {
  const { id = "" } = useParams();

  const [project, setProject] = useState<VideoProject | null>(null);
  const [manifests, setManifests] = useState<VideoManifestRecord[]>([]);
  const [assets, setAssets] = useState<MediaAssetRecord[]>([]);
  const [activeJob, setActiveJob] = useState<JobRecord | null>(null);

  const [templateId, setTemplateId] = useState<TemplateId>("shorts_kenburns_clean_v1");
  const [uploadKind, setUploadKind] = useState<"image" | "audio" | "video">("image");
  const [uploadRights, setUploadRights] = useState("operator_owned");
  const [uploadSeq, setUploadSeq] = useState<string>("1");
  const [uploadFile, setUploadFile] = useState<File | null>(null);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MuseApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const pollDelayRef = useRef<number>(900);

  const loadSnapshot = useCallback(async () => {
    if (!id) return;
    setError(null);
    try {
      const [proj, mfRes, astRes, jobsRes] = await Promise.all([
        museApi.getProject(id),
        museApi.listManifests(id),
        museApi.listProjectAssets(id),
        museApi.listProjectJobs(id),
      ]);
      setProject(proj);
      setManifests(mfRes.manifests);
      setAssets(astRes.assets);
      const prodJobs = jobsRes.jobs.filter(
        (j) => j.kind === "manifest_preparation" || j.kind === "video_render"
      );
      if (prodJobs.length > 0) {
        setActiveJob(prodJobs[0]);
      }
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void loadSnapshot();
  }, [loadSnapshot]);

  useEffect(() => {
    if (!activeJob || TERMINAL_JOB_STATES.has(activeJob.status)) {
      pollDelayRef.current = 900;
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const fresh = await museApi.getJob(activeJob.id);
        if (cancelled) return;
        setActiveJob(fresh);
        if (TERMINAL_JOB_STATES.has(fresh.status)) {
          await loadSnapshot();
        } else {
          pollDelayRef.current = Math.min(Math.round(pollDelayRef.current * 1.4), 5000);
        }
      } catch (err) {
        if (!cancelled) setError(err as MuseApiError);
      }
    }, pollDelayRef.current);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [activeJob, loadSnapshot]);

  const isJobRunning = Boolean(activeJob && !TERMINAL_JOB_STATES.has(activeJob.status));
  const isScriptApproved =
    project?.script_approval?.status === "approved" &&
    project?.script_approval?.script_revision_id === project?.current_script_revision_id;

  const handlePrepareManifest = async (regenerateSequences?: number[]) => {
    if (!id) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const idemKey = `mf-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      const res = await museApi.triggerManifestPreparation(id, idemKey, {
        template_id: templateId,
        regenerate_sequences: regenerateSequences || [],
      });
      const job = await museApi.getJob(res.job_id);
      setActiveJob(job);
      setNotice(
        regenerateSequences?.length
          ? `Đã xếp hàng sinh lại media cho Cảnh #${regenerateSequences.join(", ")} (giữ nguyên các cảnh khác).`
          : "Đã xếp hàng tổng hợp ảnh + giọng đọc tiếng Việt và dựng VideoManifest v1 (wf-04)."
      );
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleRenderMp4 = async () => {
    if (!id || !manifests[0]) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const idemKey = `render-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      const res = await museApi.triggerRender(id, manifests[0].id, idemKey);
      const job = await museApi.getJob(res.job_id);
      setActiveJob(job);
      setNotice("Đã xếp hàng chạy FFmpeg 9:16 (1080x1920) + kiểm định kỹ thuật ffprobe (wf-05).");
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleUploadAsset = async (e: FormEvent) => {
    e.preventDefault();
    if (!id || !uploadFile) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const fd = new FormData();
      fd.append("file", uploadFile);
      fd.append("kind", uploadKind);
      fd.append("rights_basis", uploadRights);
      if (uploadSeq) {
        fd.append("bind_scene_sequence", uploadSeq);
      }
      await museApi.uploadProjectAsset(id, fd);
      setUploadFile(null);
      await loadSnapshot();
      setNotice(`Đã tải lên media hợp lệ và gắn vào Cảnh #${uploadSeq}. Hãy dựng lại VideoManifest trước khi Render.`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <p role="status" className="text-sm text-slate-400">
        Đang tải trạng thái sản xuất media...
      </p>
    );
  }

  const latestManifest = manifests[0] || null;
  const bindingsBySeq = new Map((project?.scene_bindings || []).map((b) => [b.sequence, b]));
  const scenes = project?.current_script_revision?.script.scenes || [];

  return (
    <div className="space-y-6">
      {project ? <ProjectStageNav project={project} /> : null}

      <ErrorBanner error={error} onRetry={loadSnapshot} />

      {notice ? (
        <div role="status" className="rounded-lg border border-emerald-700/80 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200">
          {notice}
        </div>
      ) : null}

      {!isScriptApproved ? (
        <div
          role="alert"
          className="rounded-xl border border-amber-700 bg-amber-950/50 p-5 text-sm text-amber-100 flex flex-wrap items-center justify-between gap-3"
        >
          <span>
            <strong>Chặn an toàn chi phí (AC-S3-01):</strong> Phiên bản kịch bản hiện tại chưa được phê duyệt. Hệ thống
            khóa bước sinh media và FFmpeg render cho tới khi có <code>Script Approval</code> hợp lệ.
          </span>
          {project ? (
            <Link
              to={`/projects/${project.id}/script`}
              className="px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-xs font-semibold text-white"
            >
              Quay lại Duyệt Script
            </Link>
          ) : null}
        </div>
      ) : null}

      {activeJob ? (
        <section
          role="status"
          aria-label="Tiến độ xử lý media và FFmpeg"
          className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2"
        >
          <div className="flex items-center justify-between text-xs">
            <span>
              Job <code>{activeJob.id}</code> ({activeJob.kind}) · Trạng thái:{" "}
              <strong className="uppercase text-indigo-300">{activeJob.status}</strong>
              {activeJob.error_message ? ` — ${activeJob.error_message}` : ""}
            </span>
            {isJobRunning ? (
              <button
                type="button"
                onClick={() => void museApi.cancelJob(activeJob.id).then(setActiveJob)}
                className="px-2.5 py-1 rounded border border-rose-700 text-rose-200 hover:bg-rose-950"
              >
                Hủy Render / Job
              </button>
            ) : null}
          </div>
          <div className="w-full h-2 rounded-full bg-slate-800 overflow-hidden">
            <div
              className={`h-full transition-all ${
                activeJob.status === "failed"
                  ? "bg-rose-600"
                  : activeJob.status === "succeeded"
                    ? "bg-emerald-500"
                    : "bg-indigo-500"
              }`}
              style={{ width: `${Math.max(activeJob.progress, activeJob.status === "succeeded" ? 100 : 12)}%` }}
            />
          </div>
        </section>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-7 space-y-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="text-lg font-bold text-white">Visual, Voice &amp; VideoManifest v1</h1>
              <p className="text-xs text-slate-400 mt-0.5">
                Sinh ảnh 9:16 + TTS tiếng Việt từng cảnh, đo thời lượng thực bằng <code>ffprobe</code>, không dùng shell.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Chọn template chuyển động 9:16"
                value={templateId}
                onChange={(e) => setTemplateId(e.target.value as TemplateId)}
                className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-2 text-xs text-white"
              >
                <option value="shorts_kenburns_clean_v1">Shorts KenBurns Clean v1</option>
                <option value="shorts_static_clean_v1">Shorts Static Clean v1</option>
              </select>
              <button
                type="button"
                disabled={!isScriptApproved || busy || isJobRunning}
                onClick={() => void handlePrepareManifest()}
                className="px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-semibold text-white"
              >
                Tổng hợp Media &amp; Dựng Manifest (wf-04)
              </button>
            </div>
          </div>

          <div className="space-y-3">
            {scenes.map((sc) => {
              const b = bindingsBySeq.get(sc.sequence);
              return (
                <article
                  key={sc.sequence}
                  className="rounded-xl border border-slate-800 bg-slate-900/50 p-4 flex flex-wrap items-start justify-between gap-3"
                >
                  <div className="space-y-1 flex-1 min-w-[220px]">
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded bg-indigo-950 text-indigo-300 text-xs font-semibold">
                        Cảnh #{sc.sequence}
                      </span>
                      <span className="text-xs text-slate-400">{sc.section}</span>
                    </div>
                    <p className="text-sm text-slate-100">{sc.narration_text}</p>
                    <p className="text-xs text-slate-400">
                      Ảnh: <code>{b?.visual_asset_id || "chưa sinh"}</code> · Audio:{" "}
                      <code>{b?.audio_asset_id || "chưa sinh"}</code> · Thời lượng đo thực:{" "}
                      <strong>{b?.duration_ms ? `${(b.duration_ms / 1000).toFixed(2)}s` : "—"}</strong>
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={!isScriptApproved || busy || isJobRunning}
                    onClick={() => void handlePrepareManifest([sc.sequence])}
                    className="px-3 py-1.5 rounded-lg border border-slate-700 hover:bg-slate-800 disabled:opacity-40 text-xs text-slate-200"
                  >
                    Sinh lại riêng Cảnh #{sc.sequence}
                  </button>
                </article>
              );
            })}
          </div>
        </div>

        <div className="lg:col-span-5 space-y-5">
          {/* Render Gate Card */}
          <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
            <h2 className="text-base font-semibold text-white">Dựng MP4 9:16 bằng FFmpeg (wf-05)</h2>
            {latestManifest ? (
              <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-1 text-slate-300">
                <p>
                  Manifest hiện hành: <strong>Revision #{latestManifest.revision}</strong> (<code>{latestManifest.id}</code>)
                </p>
                <p>
                  Template: <code>{latestManifest.manifest.template_id}</code> · Số cảnh:{" "}
                  {latestManifest.manifest.scenes.length} · Phụ đề ASS: {latestManifest.manifest.subtitle_cues.length} câu
                </p>
                <p className="text-slate-400 break-all">SHA-256: {latestManifest.sha256.slice(0, 24)}...</p>
              </div>
            ) : (
              <p className="text-xs text-slate-400">
                Chưa có <code>VideoManifest v1</code>. Hãy bấm <strong>Tổng hợp Media &amp; Dựng Manifest</strong> trước.
              </p>
            )}

            <button
              type="button"
              disabled={!isScriptApproved || !latestManifest || busy || isJobRunning}
              onClick={() => void handleRenderMp4()}
              className="w-full py-2.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-sm font-semibold text-white"
            >
              Render MP4 1080x1920 &amp; Chạy QA Kỹ thuật
            </button>

            {project?.latest_render_artifact ? (
              <Link
                to={`/projects/${project.id}/review`}
                className="block text-center py-2 rounded-lg border border-indigo-600 text-indigo-300 hover:bg-indigo-950/50 text-xs font-semibold"
              >
                Mở Bản Render Mới Nhất ở Cổng Duyệt Cuối (QA: {project.latest_render_artifact.qa_status}) →
              </Link>
            ) : null}
          </section>

          {/* Upload Custom Licensed Asset */}
          <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
            <h2 className="text-base font-semibold text-white">Nhạc nền Bản quyền (Licensed BGM Ducking · SPEC_07)</h2>
            <div className="flex gap-2 text-xs">
              <select
                aria-label="Chọn nhạc nền BGM đã tải lên"
                value={project?.bgm_asset_id || ""}
                onChange={(e) => {
                  if (!project) return;
                  const val = e.target.value || null;
                  void museApi.setProjectBgm(project.id, val).then((updated) => {
                    setProject(updated);
                    setNotice("Đã cập nhật Nhạc nền BGM (Hãy dựng lại Manifest và Render để trộn âm thanh).");
                  });
                }}
                className="flex-1 rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
              >
                <option value="">Không dùng nhạc nền (Chỉ giữ lời bình)</option>
                {assets
                  .filter((a) => a.kind === "audio")
                  .map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.id} ({a.rights_basis})
                    </option>
                  ))}
              </select>
            </div>
          </section>

          <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
            <h2 className="text-base font-semibold text-white">Tải lên Media Tự Chụp / Có Bản Quyền ({assets.length})</h2>
            <form onSubmit={(e) => void handleUploadAsset(e)} className="space-y-2.5 text-xs">
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label htmlFor="up-kind" className="block text-slate-300 mb-1">
                    Loại media
                  </label>
                  <select
                    id="up-kind"
                    value={uploadKind}
                    onChange={(e) => setUploadKind(e.target.value as "image" | "audio" | "video")}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
                  >
                    <option value="image">Ảnh nền (PNG/JPG/WebP)</option>
                    <option value="audio">Giọng đọc (WAV/MP3/AAC)</option>
                    <option value="video">Đoạn video (MP4)</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="up-seq" className="block text-slate-300 mb-1">
                    Gắn vào Cảnh #
                  </label>
                  <input
                    id="up-seq"
                    type="number"
                    min={1}
                    max={Math.max(scenes.length, 1)}
                    value={uploadSeq}
                    onChange={(e) => setUploadSeq(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="up-rights" className="block text-slate-300 mb-1">
                  Cơ sở bản quyền (rights_basis) *
                </label>
                <input
                  id="up-rights"
                  required
                  value={uploadRights}
                  onChange={(e) => setUploadRights(e.target.value)}
                  className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
                />
              </div>

              <div>
                <label htmlFor="up-file" className="block text-slate-300 mb-1">
                  Chọn tệp *
                </label>
                <input
                  id="up-file"
                  type="file"
                  onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                  className="w-full text-slate-300"
                />
              </div>

              <button
                type="submit"
                disabled={busy || !uploadFile || !uploadRights.trim()}
                className="w-full py-2 rounded-lg border border-slate-700 hover:bg-slate-800 disabled:opacity-50 font-medium text-white"
              >
                Tải lên &amp; Gắn Cảnh
              </button>
            </form>
          </section>
        </div>
      </div>
    </div>
  );
}
