import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { MuseApiError, museApi } from "../../api/client";
import type {
  ClaimItem,
  JobRecord,
  ScriptRevision,
  ScriptSceneItem,
  StoryboardSceneItem,
  VideoProject,
} from "../../api/types";
import { ErrorBanner } from "../../components/Layout";
import { ProjectStageNav } from "../../components/ProjectStageNav";

const TERMINAL_JOB_STATES = new Set(["succeeded", "failed", "cancelled"]);

export function ProjectScriptPage() {
  const { id = "" } = useParams();

  const [project, setProject] = useState<VideoProject | null>(null);
  const [revisions, setRevisions] = useState<ScriptRevision[]>([]);
  const [selectedRevisionNum, setSelectedRevisionNum] = useState<number | null>(null);
  const [activeJob, setActiveJob] = useState<JobRecord | null>(null);

  const [hookText, setHookText] = useState("");
  const [estTotalSec, setEstTotalSec] = useState(45);
  const [scenes, setScenes] = useState<ScriptSceneItem[]>([]);
  const [storyboard, setStoryboard] = useState<StoryboardSceneItem[]>([]);
  const [claims, setClaims] = useState<ClaimItem[]>([]);

  const [metaTitle, setMetaTitle] = useState("");
  const [metaDescription, setMetaDescription] = useState("");
  const [metaTagsText, setMetaTagsText] = useState("");

  const [guidanceNote, setGuidanceNote] = useState("");
  const [approvalNote, setApprovalNote] = useState("");

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [startingRun, setStartingRun] = useState(false);
  const [conflictDetected, setConflictDetected] = useState(false);
  const [error, setError] = useState<MuseApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const pollDelayRef = useRef<number>(900);

  const hydrateFromRevision = (rev: ScriptRevision) => {
    setHookText(rev.script.hook_text);
    setEstTotalSec(rev.script.estimated_total_duration_seconds);
    setScenes(rev.script.scenes.map((s) => ({ ...s })));
    setStoryboard(rev.storyboard.map((sb) => ({ ...sb })));
    setClaims(rev.claims.map((c) => ({ ...c })));
  };

  const loadSnapshot = useCallback(async () => {
    if (!id) return;
    setError(null);
    setConflictDetected(false);
    try {
      const [proj, revRes, jobsRes] = await Promise.all([
        museApi.getProject(id),
        museApi.listScriptRevisions(id),
        museApi.listProjectJobs(id),
      ]);
      setProject(proj);
      setRevisions(revRes.script_revisions);

      if (proj.current_script_revision) {
        setSelectedRevisionNum(proj.current_script_revision.revision);
        hydrateFromRevision(proj.current_script_revision);
      } else {
        setSelectedRevisionNum(null);
      }

      if (proj.current_metadata) {
        setMetaTitle(proj.current_metadata.metadata.title);
        setMetaDescription(proj.current_metadata.metadata.description);
        setMetaTagsText(proj.current_metadata.metadata.tags.join(", "));
      }

      if (jobsRes.jobs.length > 0) {
        setActiveJob(jobsRes.jobs[0]);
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

  // Poll active script generation job with backoff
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

  const currentRevNum = project?.current_script_revision?.revision ?? 0;
  const isViewingLatest = selectedRevisionNum === null || selectedRevisionNum === currentRevNum;
  const isJobRunning = Boolean(activeJob && !TERMINAL_JOB_STATES.has(activeJob.status));

  const unresolvedClaims = claims.filter(
    (c) => c.requires_source && !(c.source_ref && c.source_ref.trim()) && !c.operator_verified
  );

  const handleSelectRevision = (revNum: number) => {
    setSelectedRevisionNum(revNum);
    const found = revisions.find((r) => r.revision === revNum);
    if (found) {
      hydrateFromRevision(found);
    }
  };

  const handleTriggerScriptRun = async () => {
    if (!id) return;
    setStartingRun(true);
    setError(null);
    setNotice(null);
    try {
      const idemKey = `script-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      const res = await museApi.triggerScriptRun(id, idemKey, guidanceNote);
      const job = await museApi.getJob(res.job_id);
      pollDelayRef.current = 800;
      setActiveJob(job);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setStartingRun(false);
    }
  };

  const handleCancelJob = async () => {
    if (!activeJob) return;
    try {
      const cancelled = await museApi.cancelJob(activeJob.id);
      setActiveJob(cancelled);
    } catch (err) {
      setError(err as MuseApiError);
    }
  };

  const handleSceneChange = (idx: number, patch: Partial<ScriptSceneItem>) => {
    setScenes((prev) => prev.map((s, i) => (i === idx ? { ...s, ...patch } : s)));
  };

  const handleStoryboardChange = (idx: number, patch: Partial<StoryboardSceneItem>) => {
    setStoryboard((prev) => prev.map((sb, i) => (i === idx ? { ...sb, ...patch } : sb)));
  };

  const handleMoveScene = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= scenes.length) return;
    const nextScenes = [...scenes];
    const nextSb = [...storyboard];
    [nextScenes[idx], nextScenes[target]] = [nextScenes[target], nextScenes[idx]];
    [nextSb[idx], nextSb[target]] = [nextSb[target], nextSb[idx]];
    setScenes(nextScenes.map((s, i) => ({ ...s, sequence: i + 1 })));
    setStoryboard(nextSb.map((sb, i) => ({ ...sb, sequence: i + 1 })));
  };

  const handleAddScene = () => {
    const nextSeq = scenes.length + 1;
    setScenes((prev) => [
      ...prev,
      {
        sequence: nextSeq,
        section: "core_points",
        narration_text: "Nội dung lời bình cảnh mới.",
        on_screen_caption_hint: "Điểm nhấn",
        estimated_seconds: 5,
      },
    ]);
    setStoryboard((prev) => [
      ...prev,
      {
        sequence: nextSeq,
        visual_intent: "Khung hình dọc 9:16 minh họa chủ thể trung tâm rõ nét.",
        asset_mode: "generate_image",
      },
    ]);
  };

  const handleRemoveScene = (idx: number) => {
    if (scenes.length <= 1) return;
    const removedSeq = idx + 1;
    const nextScenes = scenes.filter((_, i) => i !== idx).map((s, i) => ({ ...s, sequence: i + 1 }));
    const nextSb = storyboard.filter((_, i) => i !== idx).map((sb, i) => ({ ...sb, sequence: i + 1 }));
    const nextClaims = claims
      .filter((c) => c.scene_sequence !== removedSeq)
      .map((c) => ({
        ...c,
        scene_sequence: c.scene_sequence > removedSeq ? c.scene_sequence - 1 : c.scene_sequence,
      }));
    setScenes(nextScenes);
    setStoryboard(nextSb);
    setClaims(nextClaims);
  };

  const handleSaveScriptRevision = async (e: FormEvent) => {
    e.preventDefault();
    if (!project) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const saved = await museApi.saveScriptRevision(project.id, {
        script: {
          schema_version: 1,
          hook_text: hookText.trim(),
          estimated_total_duration_seconds: Number(estTotalSec),
          scenes,
        },
        storyboard,
        claims,
        expected_revision: currentRevNum,
      });
      await loadSnapshot();
      setNotice(
        `Đã lưu Script Revision #${saved.revision}. (Mọi phê duyệt Script trước đó tự động chuyển sang Invalidated).`
      );
    } catch (err) {
      const apiErr = err as MuseApiError;
      if (apiErr.status === 409 && apiErr.code === "revision_conflict") {
        setConflictDetected(true);
      }
      setError(apiErr);
    } finally {
      setSaving(false);
    }
  };

  const handleSaveMetadataRevision = async (e: FormEvent) => {
    e.preventDefault();
    if (!project) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const tags = metaTagsText
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean);
      const saved = await museApi.saveMetadataRevision(project.id, {
        title: metaTitle.trim(),
        description: metaDescription,
        tags,
        expected_revision: project.metadata_revision,
      });
      await loadSnapshot();
      setNotice(`Đã lưu Metadata Revision #${saved.revision}.`);
    } catch (err) {
      const apiErr = err as MuseApiError;
      if (apiErr.status === 409) setConflictDetected(true);
      setError(apiErr);
    } finally {
      setSaving(false);
    }
  };

  const handleApprovalDecision = async (decision: "approve" | "reject") => {
    if (!project || !project.current_script_revision_id) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const res = await museApi.decideScriptApproval(project.id, {
        script_revision_id: project.current_script_revision_id,
        decision,
        note: approvalNote.trim(),
      });
      await loadSnapshot();
      setNotice(
        res.status === "approved"
          ? `Đã phê duyệt khóa cổng Script Approval cho Revision #${currentRevNum}!`
          : `Đã đánh dấu từ chối Revision #${currentRevNum}.`
      );
    } catch (err) {
      const apiErr = err as MuseApiError;
      if (apiErr.status === 409) setConflictDetected(true);
      setError(apiErr);
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <p role="status" className="text-sm text-slate-400">
        Đang tải dữ liệu dự án và kịch bản...
      </p>
    );
  }

  const approvalStatus = project?.script_approval?.status || "none";
  const isCurrentRevisionApproved =
    approvalStatus === "approved" &&
    project?.script_approval?.script_revision_id === project?.current_script_revision_id;

  return (
    <div className="space-y-6">
      <nav aria-label="Breadcrumb" className="text-xs text-slate-400 flex items-center gap-2">
        <Link to="/projects/new" className="hover:text-white">
          Dự án Video
        </Link>
        <span>/</span>
        <span className="text-slate-200">{project?.topic || id}</span>
      </nav>

      {project ? <ProjectStageNav project={project} /> : null}

      {/* Sticky Project & Revision Header */}
      {project ? (
        <div className="sticky top-0 z-10 rounded-xl border border-slate-800 bg-slate-900/95 backdrop-blur p-4 flex flex-wrap items-center justify-between gap-4 shadow-lg">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-lg font-bold text-white">{project.topic}</h1>
              <span className="px-2.5 py-0.5 rounded bg-indigo-950 border border-indigo-700 text-indigo-200 text-xs font-medium">
                Khóa cứng ChannelSkill v{project.skill_version ?? "?"}
              </span>
              <span className="px-2.5 py-0.5 rounded bg-slate-800 text-slate-300 text-xs">
                Đã chi: {project.spent_minor} minor units
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              {isCurrentRevisionApproved ? (
                <span className="px-2.5 py-0.5 rounded-full bg-emerald-950 border border-emerald-700 text-emerald-300 font-semibold">
                  Đã duyệt Script Revision #{currentRevNum} (Sẵn sàng sang SPEC_03 Production)
                </span>
              ) : approvalStatus === "invalidated" ? (
                <span className="px-2.5 py-0.5 rounded-full bg-amber-950 border border-amber-700 text-amber-200 font-semibold">
                  Approval Invalidated (Kịch bản đã chỉnh sửa sang Revision #{currentRevNum} — cần duyệt lại)
                </span>
              ) : approvalStatus === "rejected" ? (
                <span className="px-2.5 py-0.5 rounded-full bg-rose-950 border border-rose-700 text-rose-200 font-semibold">
                  Đã từ chối Revision — chờ chỉnh sửa
                </span>
              ) : (
                <span className="px-2.5 py-0.5 rounded-full bg-slate-800 text-slate-300">
                  Chưa duyệt Script
                </span>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs">
            {revisions.length > 0 ? (
              <div className="flex items-center gap-1.5">
                <label htmlFor="rev-select" className="text-slate-400">
                  Lịch sử:
                </label>
                <select
                  id="rev-select"
                  value={selectedRevisionNum ?? currentRevNum}
                  onChange={(e) => handleSelectRevision(Number(e.target.value))}
                  className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
                >
                  {revisions.map((r) => (
                    <option key={r.id} value={r.revision}>
                      Revision #{r.revision} {r.revision === currentRevNum ? "(Hiện hành)" : "(Bản cũ)"}
                    </option>
                  ))}
                </select>
              </div>
            ) : null}

            <button
              type="button"
              disabled={startingRun || isJobRunning}
              onClick={() => void handleTriggerScriptRun()}
              className="px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 font-semibold text-white"
            >
              {isJobRunning
                ? "Đang sinh Script..."
                : currentRevNum === 0
                  ? "Tạo Script & Storyboard (wf-03)"
                  : "Sinh lại bằng AI (Tạo Revision mới)"}
            </button>
          </div>
        </div>
      ) : null}

      {conflictDetected ? (
        <div
          role="alert"
          className="rounded-xl border border-amber-600 bg-amber-950/60 p-4 text-sm text-amber-100 flex flex-wrap items-center justify-between gap-3"
        >
          <span>
            <strong>Phát hiện xung đột phiên bản (409 Revision Conflict):</strong> Trên máy chủ đã có bản chỉnh sửa mới
            hơn. Hệ thống không ghi đè mù để bảo vệ dữ liệu của bạn.
          </span>
          <button
            type="button"
            onClick={() => void loadSnapshot()}
            className="px-3 py-1.5 rounded bg-amber-600 hover:bg-amber-500 text-xs font-semibold text-white"
          >
            Tải lại bản mới nhất từ Server
          </button>
        </div>
      ) : null}

      <ErrorBanner error={error} onRetry={loadSnapshot} />

      {notice ? (
        <div
          role="status"
          className="rounded-lg border border-emerald-700/80 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200"
        >
          {notice}
        </div>
      ) : null}

      {activeJob ? (
        <section
          role="status"
          aria-label="Tiến độ sinh kịch bản"
          className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2"
        >
          <div className="flex items-center justify-between text-xs">
            <span className="text-slate-200">
              Job <code>{activeJob.id}</code> ({activeJob.workflow_id}@{activeJob.workflow_version}) · Trạng thái:{" "}
              <strong className="uppercase text-indigo-300">{activeJob.status}</strong>
            </span>
            {isJobRunning ? (
              <button
                type="button"
                onClick={() => void handleCancelJob()}
                className="px-2.5 py-1 rounded border border-rose-700 text-rose-200 hover:bg-rose-950"
              >
                Hủy Job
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
              style={{ width: `${activeJob.progress}%` }}
            />
          </div>
        </section>
      ) : null}

      {currentRevNum === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-700 bg-slate-900/40 p-6 space-y-3">
          <p className="text-sm text-slate-200 font-medium">Dự án mới ở trạng thái nháp (chưa có Script Revision).</p>
          <div className="flex flex-wrap gap-2">
            <input
              aria-label="Ghi chú hướng dẫn thêm cho AI"
              value={guidanceNote}
              onChange={(e) => setGuidanceNote(e.target.value)}
              placeholder="Ghi chú thêm góc tiếp cận cho lần chạy wf-03 (tùy chọn)..."
              className="flex-1 min-w-[240px] rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            />
            <button
              type="button"
              disabled={startingRun || isJobRunning}
              onClick={() => void handleTriggerScriptRun()}
              className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-sm font-semibold text-white"
            >
              Chạy Tạo Script &amp; Storyboard Ngay
            </button>
          </div>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          {/* Main Column: Scenes + Storyboard */}
          <form onSubmit={(e) => void handleSaveScriptRevision(e)} className="lg:col-span-7 space-y-4">
            {!isViewingLatest ? (
              <div className="rounded-lg border border-indigo-700/70 bg-indigo-950/40 px-4 py-2.5 text-xs text-indigo-200 flex items-center justify-between">
                <span>Đang xem bản lịch sử Revision #{selectedRevisionNum} (chế độ chỉ đọc).</span>
                <button
                  type="button"
                  onClick={() => handleSelectRevision(currentRevNum)}
                  className="underline font-semibold"
                >
                  Quay về Revision #{currentRevNum} hiện hành
                </button>
              </div>
            ) : null}

            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
              <div className="grid sm:grid-cols-4 gap-3">
                <div className="sm:col-span-3">
                  <label htmlFor="script-hook" className="block text-xs font-medium text-slate-300 mb-1">
                    Câu Hook mở đầu (3 giây đầu)
                  </label>
                  <input
                    id="script-hook"
                    disabled={!isViewingLatest}
                    value={hookText}
                    onChange={(e) => setHookText(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white disabled:opacity-60"
                  />
                </div>
                <div>
                  <label htmlFor="script-est-sec" className="block text-xs font-medium text-slate-300 mb-1">
                    Tổng giây ước tính
                  </label>
                  <input
                    id="script-est-sec"
                    type="number"
                    disabled={!isViewingLatest}
                    value={estTotalSec}
                    onChange={(e) => setEstTotalSec(Number(e.target.value))}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white disabled:opacity-60"
                  />
                </div>
              </div>
            </div>

            <div className="space-y-3">
              {scenes.map((scene, idx) => {
                const sb = storyboard[idx] || {
                  sequence: scene.sequence,
                  visual_intent: "",
                  asset_mode: "generate_image" as const,
                };
                return (
                  <article
                    key={scene.sequence}
                    className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="px-2 py-0.5 rounded bg-indigo-950 text-indigo-300 text-xs font-semibold">
                          Cảnh #{scene.sequence}
                        </span>
                        <input
                          aria-label={`Tên phần cảnh ${scene.sequence}`}
                          disabled={!isViewingLatest}
                          value={scene.section}
                          onChange={(e) => handleSceneChange(idx, { section: e.target.value })}
                          className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200 w-36"
                        />
                      </div>
                      {isViewingLatest ? (
                        <div className="flex items-center gap-1 text-xs">
                          <button
                            type="button"
                            onClick={() => handleMoveScene(idx, -1)}
                            disabled={idx === 0}
                            className="px-2 py-1 rounded border border-slate-700 hover:bg-slate-800 disabled:opacity-40"
                          >
                            ↑
                          </button>
                          <button
                            type="button"
                            onClick={() => handleMoveScene(idx, 1)}
                            disabled={idx === scenes.length - 1}
                            className="px-2 py-1 rounded border border-slate-700 hover:bg-slate-800 disabled:opacity-40"
                          >
                            ↓
                          </button>
                          <button
                            type="button"
                            onClick={() => handleRemoveScene(idx)}
                            disabled={scenes.length <= 1}
                            className="px-2 py-1 rounded border border-rose-800 text-rose-300 hover:bg-rose-950 disabled:opacity-40"
                          >
                            Xóa
                          </button>
                        </div>
                      ) : null}
                    </div>

                    <div>
                      <label
                        htmlFor={`narration-${scene.sequence}`}
                        className="block text-xs font-medium text-slate-300 mb-1"
                      >
                        Lời bình tiếng Việt (Narration)
                      </label>
                      <textarea
                        id={`narration-${scene.sequence}`}
                        rows={2}
                        disabled={!isViewingLatest}
                        value={scene.narration_text}
                        onChange={(e) => handleSceneChange(idx, { narration_text: e.target.value })}
                        className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-60"
                      />
                    </div>

                    <div className="grid sm:grid-cols-3 gap-2">
                      <div className="sm:col-span-2">
                        <label
                          htmlFor={`caption-${scene.sequence}`}
                          className="block text-xs font-medium text-slate-400 mb-1"
                        >
                          Chữ nhấn trên màn hình (Caption Hint)
                        </label>
                        <input
                          id={`caption-${scene.sequence}`}
                          disabled={!isViewingLatest}
                          value={scene.on_screen_caption_hint}
                          onChange={(e) => handleSceneChange(idx, { on_screen_caption_hint: e.target.value })}
                          className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
                        />
                      </div>
                      <div>
                        <label
                          htmlFor={`sec-${scene.sequence}`}
                          className="block text-xs font-medium text-slate-400 mb-1"
                        >
                          Giây dự kiến
                        </label>
                        <input
                          id={`sec-${scene.sequence}`}
                          type="number"
                          min={1}
                          max={60}
                          disabled={!isViewingLatest}
                          value={scene.estimated_seconds}
                          onChange={(e) => handleSceneChange(idx, { estimated_seconds: Number(e.target.value) })}
                          className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
                        />
                      </div>
                    </div>

                    <div>
                      <label
                        htmlFor={`visual-${scene.sequence}`}
                        className="block text-xs font-medium text-slate-400 mb-1"
                      >
                        Storyboard Visual Intent (9:16)
                      </label>
                      <textarea
                        id={`visual-${scene.sequence}`}
                        rows={2}
                        disabled={!isViewingLatest}
                        value={sb.visual_intent}
                        onChange={(e) => handleStoryboardChange(idx, { visual_intent: e.target.value })}
                        className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200 disabled:opacity-60"
                      />
                    </div>
                  </article>
                );
              })}
            </div>

            {isViewingLatest ? (
              <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                <button
                  type="button"
                  onClick={handleAddScene}
                  className="px-3.5 py-2 rounded-lg border border-slate-700 hover:bg-slate-800 text-xs font-medium text-slate-200"
                >
                  + Thêm Cảnh Mới
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="px-5 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-sm font-semibold text-white"
                >
                  {saving ? "Đang lưu..." : `Lưu thành Revision #${currentRevNum + 1}`}
                </button>
              </div>
            ) : null}
          </form>

          {/* Side Column: Claims, Approval Gate & Metadata */}
          <div className="lg:col-span-5 space-y-5">
            {/* 1. Script Approval Gate */}
            <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
              <h2 className="text-base font-semibold text-white">Cổng Duyệt Kịch bản (Script Approval Gate)</h2>
              {unresolvedClaims.length > 0 ? (
                <p
                  role="alert"
                  className="text-xs text-amber-200 bg-amber-950/50 border border-amber-700/70 rounded p-2.5"
                >
                  Còn <strong>{unresolvedClaims.length} khẳng định/con số</strong> bắt buộc nguồn chưa có{" "}
                  <code>source_ref</code> hoặc chưa tích xác nhận kiểm chứng ở khung Claims bên dưới. Hãy bổ sung rồi{" "}
                  <strong>Lưu thành Revision mới</strong> trước khi bấm Approve.
                </p>
              ) : null}

              <input
                aria-label="Ghi chú phê duyệt Script"
                value={approvalNote}
                onChange={(e) => setApprovalNote(e.target.value)}
                placeholder="Ghi chú duyệt hoặc lý do từ chối (tùy chọn)..."
                className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />

              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={saving || !isViewingLatest || unresolvedClaims.length > 0 || isCurrentRevisionApproved}
                  onClick={() => void handleApprovalDecision("approve")}
                  className="flex-1 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-xs font-semibold text-white"
                >
                  {isCurrentRevisionApproved
                    ? `Đã duyệt Revision #${currentRevNum}`
                    : `Approve Script Revision #${currentRevNum}`}
                </button>
                <button
                  type="button"
                  disabled={saving || !isViewingLatest}
                  onClick={() => void handleApprovalDecision("reject")}
                  className="px-3.5 py-2 rounded-lg border border-rose-800 text-rose-300 hover:bg-rose-950 disabled:opacity-50 text-xs font-medium"
                >
                  Từ chối
                </button>
              </div>
            </section>

            {/* 2. Claims & Sources Panel */}
            <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-white">Claims &amp; Nguồn Kiểm chứng ({claims.length})</h2>
                {isViewingLatest ? (
                  <button
                    type="button"
                    onClick={() =>
                      setClaims((prev) => [
                        ...prev,
                        {
                          claim_id: `cl_${prev.length + 1}`,
                          scene_sequence: 1,
                          statement: "Khẳng định cần lưu vết nguồn",
                          requires_source: true,
                          source_ref: "",
                          operator_verified: false,
                          verification_note: "",
                        },
                      ])
                    }
                    className="text-xs text-indigo-400 hover:text-indigo-300"
                  >
                    + Thêm Claim
                  </button>
                ) : null}
              </div>

              {claims.length === 0 ? (
                <p className="text-xs text-slate-400">Không có claim định lượng nào trong bản kịch bản này.</p>
              ) : (
                <div className="space-y-3">
                  {claims.map((cl, cIdx) => {
                    const isUnresolved =
                      cl.requires_source && !(cl.source_ref && cl.source_ref.trim()) && !cl.operator_verified;
                    return (
                      <div
                        key={cl.claim_id}
                        className={`rounded-lg border p-3 space-y-2 text-xs ${
                          isUnresolved
                            ? "border-amber-700 bg-amber-950/30"
                            : "border-slate-800 bg-slate-950/70"
                        }`}
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-semibold text-slate-200">
                            {cl.claim_id} (Cảnh #{cl.scene_sequence})
                          </span>
                          <span className={isUnresolved ? "text-amber-300 font-medium" : "text-emerald-400"}>
                            {isUnresolved ? "Thiếu nguồn!" : "Hợp lệ"}
                          </span>
                        </div>
                        <input
                          aria-label={`Nội dung claim ${cl.claim_id}`}
                          disabled={!isViewingLatest}
                          value={cl.statement}
                          onChange={(e) =>
                            setClaims((prev) =>
                              prev.map((item, i) => (i === cIdx ? { ...item, statement: e.target.value } : item))
                            )
                          }
                          className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
                        />
                        <input
                          aria-label={`Nguồn cho claim ${cl.claim_id}`}
                          disabled={!isViewingLatest}
                          placeholder="Dán URL hoặc tài liệu nguồn (source_ref)..."
                          value={cl.source_ref || ""}
                          onChange={(e) =>
                            setClaims((prev) =>
                              prev.map((item, i) =>
                                i === cIdx ? { ...item, source_ref: e.target.value || null } : item
                              )
                            )
                          }
                          className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
                        />
                        <label className="flex items-center gap-2 text-slate-300">
                          <input
                            type="checkbox"
                            disabled={!isViewingLatest}
                            checked={cl.operator_verified}
                            onChange={(e) =>
                              setClaims((prev) =>
                                prev.map((item, i) =>
                                  i === cIdx ? { ...item, operator_verified: e.target.checked } : item
                                )
                              )
                            }
                          />
                          Tôi đã tự kiểm chứng khẳng định này là chính xác
                        </label>
                      </div>
                    );
                  })}
                </div>
              )}
              {isViewingLatest ? (
                <p className="text-[11px] text-slate-400">
                  Sau khi cập nhật nguồn ở trên, nhấn nút <strong>Lưu thành Revision #{currentRevNum + 1}</strong> ở cột
                  trái để ghi nhận vào phiên bản kịch bản.
                </p>
              ) : null}
            </section>

            {/* 3. Metadata Draft Revision */}
            <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
              <h2 className="text-base font-semibold text-white">
                Metadata Nháp (Revision #{project?.metadata_revision ?? 1})
              </h2>
              <form onSubmit={(e) => void handleSaveMetadataRevision(e)} className="space-y-2.5 text-xs">
                <div>
                  <label htmlFor="meta-title" className="block text-slate-300 mb-1">
                    Tiêu đề YouTube Shorts
                  </label>
                  <input
                    id="meta-title"
                    required
                    maxLength={100}
                    value={metaTitle}
                    onChange={(e) => setMetaTitle(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
                  />
                </div>
                <div>
                  <label htmlFor="meta-desc" className="block text-slate-300 mb-1">
                    Mô tả (Description)
                  </label>
                  <textarea
                    id="meta-desc"
                    rows={3}
                    value={metaDescription}
                    onChange={(e) => setMetaDescription(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
                  />
                </div>
                <div>
                  <label htmlFor="meta-tags" className="block text-slate-300 mb-1">
                    Hashtags (phân cách bằng dấu phẩy)
                  </label>
                  <input
                    id="meta-tags"
                    value={metaTagsText}
                    onChange={(e) => setMetaTagsText(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
                  />
                </div>
                <button
                  type="submit"
                  disabled={saving}
                  className="w-full py-2 rounded-lg border border-slate-700 hover:bg-slate-800 font-medium text-slate-100"
                >
                  Lưu Metadata Revision mới
                </button>
              </form>
            </section>
          </div>
        </div>
      )}
    </div>
  );
}
