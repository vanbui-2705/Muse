import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { MuseApiError, museApi } from "../../api/client";
import type { Channel, JobRecord, PrivacyStatus, PublishAttemptRecord, VideoProject } from "../../api/types";
import { ErrorBanner } from "../../components/Layout";
import { ProjectStageNav } from "../../components/ProjectStageNav";

const TERMINAL_JOB_STATES = new Set(["succeeded", "failed", "cancelled"]);

export function PublishPage() {
  const { id = "" } = useParams();

  const [project, setProject] = useState<VideoProject | null>(null);
  const [channel, setChannel] = useState<Channel | null>(null);
  const [attempts, setAttempts] = useState<PublishAttemptRecord[]>([]);
  const [activeJob, setActiveJob] = useState<JobRecord | null>(null);

  const [privacyStatus, setPrivacyStatus] = useState<PrivacyStatus>("private");
  const [publishAtUtc, setPublishAtUtc] = useState("");
  const [manualVideoId, setManualVideoId] = useState("");

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MuseApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const pollDelayRef = useRef<number>(900);

  const loadSnapshot = useCallback(async () => {
    if (!id) return;
    setError(null);
    try {
      const [proj, attRes, jobsRes] = await Promise.all([
        museApi.getProject(id),
        museApi.listPublishAttempts(id),
        museApi.listProjectJobs(id),
      ]);
      const ch = await museApi.getChannel(proj.channel_id);
      setProject(proj);
      setChannel(ch);
      setAttempts(attRes.attempts);

      const pubJobs = jobsRes.jobs.filter(
        (j) => j.kind === "youtube_publish" || j.kind === "youtube_reconcile"
      );
      if (pubJobs.length > 0) {
        setActiveJob(pubJobs[0]);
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

  const latestArtifact = project?.latest_render_artifact || null;
  const finalAp = project?.final_approval || null;
  const unknownAttempt = attempts.find((a) => a.status === "unknown") || null;
  const publishedAttempt = attempts.find((a) => a.status === "published") || null;

  const checkApprovalOk = Boolean(finalAp?.status === "approved");
  const checkHashOk = Boolean(
    finalAp && latestArtifact && finalAp.render_hash === latestArtifact.render_hash
  );
  const checkMetaOk = Boolean(
    finalAp && finalAp.metadata_revision === project?.metadata_revision
  );
  const checkChannelOk = Boolean(channel?.status === "connected");
  const allPreflightReady = checkApprovalOk && checkHashOk && checkMetaOk && checkChannelOk && !unknownAttempt && !publishedAttempt;

  const handlePublish = async () => {
    if (!project || !finalAp) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const idemKey = `pub-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      const isoPublishAt = publishAtUtc.trim()
        ? (publishAtUtc.trim().endsWith("Z") ? publishAtUtc.trim() : `${publishAtUtc.trim()}:00Z`)
        : null;
      const res = await museApi.publishProject(project.id, idemKey, {
        approval_id: finalAp.approval_id,
        privacy_status: privacyStatus,
        publish_at: isoPublishAt,
      });
      if (res.job_id) {
        const job = await museApi.getJob(res.job_id);
        setActiveJob(job);
      }
      await loadSnapshot();
      setNotice(`Đã tạo Publish Attempt (${privacyStatus}) và xếp hàng Resumable Upload (wf-06).`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleReconcileAuto = async (attemptId: string) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await museApi.reconcilePublishAttempt(attemptId, {});
      if (typeof res.job_id === "string") {
        const job = await museApi.getJob(res.job_id);
        setActiveJob(job);
      }
      await loadSnapshot();
      setNotice("Đang đối soát trạng thái Resumable Session trên máy chủ YouTube (không tạo videos.insert trùng lặp)...");
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleReconcileManual = async (
    attemptId: string,
    resolution: "confirmed_absent" | "confirmed_present"
  ) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await museApi.reconcilePublishAttempt(attemptId, {
        operator_resolution: resolution,
        external_id: resolution === "confirmed_present" ? manualVideoId.trim() : undefined,
      });
      setManualVideoId("");
      await loadSnapshot();
      setNotice(
        resolution === "confirmed_present"
          ? "Đã ghi nhận video đã lên sóng trên YouTube Studio."
          : "Đã xác nhận video chưa tồn tại trên YouTube; mở khóa đăng lại an toàn."
      );
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <p role="status" className="text-sm text-slate-400">
        Đang kiểm tra Preflight Gate và lịch sử đăng bài...
      </p>
    );
  }

  return (
    <div className="space-y-6">
      {project ? <ProjectStageNav project={project} /> : null}

      <ErrorBanner error={error} onRetry={loadSnapshot} />

      {notice ? (
        <div role="status" className="rounded-lg border border-emerald-700/80 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200">
          {notice}
        </div>
      ) : null}

      {/* Prominent Orange Banner when publish_unknown occurs (AC-S4-02) */}
      {unknownAttempt ? (
        <section
          role="alert"
          aria-labelledby="reconcile-heading"
          className="rounded-xl border-2 border-amber-500 bg-amber-950/60 p-5 space-y-3 text-amber-100"
        >
          <h2 id="reconcile-heading" className="text-base font-bold text-amber-200">
            CẢNH BÁO TRẠNG THÁI MƠ HỒ (publish_unknown — Cấm Retry Mù!)
          </h2>
          <p className="text-xs leading-relaxed">
            Lượt tải lên <code>{unknownAttempt.id}</code> bị gián đoạn mạng sau khi đã mở phiên{" "}
            <code>Resumable Session</code>. Để không đăng trùng 2 video giống hệt nhau lên kênh, hệ thống đã khóa nút{" "}
            <strong>Publish mới</strong> cho tới khi bạn chạy đối soát (<code>Reconcile</code>).
          </p>
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleReconcileAuto(unknownAttempt.id)}
              className="px-4 py-2 rounded-lg bg-amber-600 hover:bg-amber-500 text-xs font-bold text-white"
            >
              Đối Soát Tự Động &amp; Nối Tiếp Phiên Cũ (Reconcile Session)
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleReconcileManual(unknownAttempt.id, "confirmed_absent")}
              className="px-3 py-2 rounded-lg border border-amber-600 hover:bg-amber-900/50 text-xs font-medium"
            >
              Xác nhận thủ công: Chưa có trên YouTube Studio (Mở khóa Retry)
            </button>
            <div className="flex items-center gap-1.5">
              <input
                aria-label="YouTube Video ID xác nhận thủ công"
                value={manualVideoId}
                onChange={(e) => setManualVideoId(e.target.value)}
                placeholder="Nhập Video ID nếu đã lên..."
                className="rounded border border-amber-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
              />
              <button
                type="button"
                disabled={busy || !manualVideoId.trim()}
                onClick={() => void handleReconcileManual(unknownAttempt.id, "confirmed_present")}
                className="px-3 py-1.5 rounded bg-emerald-700 hover:bg-emerald-600 disabled:opacity-40 text-xs font-semibold text-white"
              >
                Gắn Video ID Đã Lên
              </button>
            </div>
          </div>
        </section>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: 4-Lamp Preflight Checklist + Publish Action */}
        <section className="lg:col-span-6 rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
          <h1 className="text-lg font-bold text-white">Cổng Đăng YouTube Data API v3 (Gate G3)</h1>

          <ul className="space-y-2 text-xs">
            <li className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2">
              <span>1. Phê duyệt cuối của con người (Final Approval)</span>
              <strong className={checkApprovalOk ? "text-emerald-400" : "text-rose-400"}>
                {checkApprovalOk ? "ĐẠT" : "CHƯA ĐẠT"}
              </strong>
            </li>
            <li className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2">
              <span>2. Khớp mã băm tệp MP4 (render_hash SHA-256)</span>
              <strong className={checkHashOk ? "text-emerald-400" : "text-rose-400"}>
                {checkHashOk ? "KHỚP" : "LỆCH / CHƯA CÓ"}
              </strong>
            </li>
            <li className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2">
              <span>3. Khớp phiên bản Metadata đã khóa (Rev #{project?.metadata_revision})</span>
              <strong className={checkMetaOk ? "text-emerald-400" : "text-rose-400"}>
                {checkMetaOk ? "KHỚP" : "ĐÃ ĐỔI SAU DUYỆT"}
              </strong>
            </li>
            <li className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2">
              <span>4. Kênh YouTube sở hữu đã kết nối OAuth 2.0</span>
              {checkChannelOk ? (
                <strong className="text-emerald-400">CONNECTED ({channel?.external_channel_id})</strong>
              ) : (
                <Link to={`/channels/${project?.channel_id || ""}`} className="text-amber-300 underline font-semibold">
                  Chưa kết nối — Bấm để nối OAuth →
                </Link>
              )}
            </li>
          </ul>

          <div>
            <label htmlFor="pub-privacy" className="block text-xs font-medium text-slate-300 mb-1">
              Chế độ hiển thị (Khuyến nghị mặc định Private cho lần kiểm thử đầu)
            </label>
            <select
              id="pub-privacy"
              value={privacyStatus}
              onChange={(e) => setPrivacyStatus(e.target.value as PrivacyStatus)}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
            >
              <option value="private">Private (Riêng tư — Bắt buộc nếu dùng Hẹn giờ publishAt)</option>
              <option value="unlisted">Unlisted (Không công khai)</option>
              <option value="public">Public (Công khai ngay)</option>
            </select>
          </div>

          {privacyStatus === "private" ? (
            <div>
              <label htmlFor="pub-schedule" className="block text-xs font-medium text-slate-300 mb-1">
                Hẹn giờ tự động mở Công khai trên YouTube (status.publishAt UTC — tùy chọn, SPEC_07)
              </label>
              <input
                id="pub-schedule"
                type="datetime-local"
                value={publishAtUtc}
                onChange={(e) => setPublishAtUtc(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
          ) : null}

          <button
            type="button"
            disabled={!allPreflightReady || busy}
            onClick={() => void handlePublish()}
            className="w-full py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-45 text-sm font-semibold text-white"
          >
            {publishedAttempt
              ? `Đã đăng thành công (${publishedAttempt.external_id})`
              : unknownAttempt
                ? "Đang khóa chờ Reconcile"
                : "Đăng Video Lên YouTube Shorts (Resumable Upload)"}
          </button>
        </section>

        {/* Right: Publish Attempts History */}
        <section className="lg:col-span-6 rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
          <h2 className="text-base font-semibold text-white">Lịch sử Lượt Đăng ({attempts.length})</h2>
          {attempts.length === 0 ? (
            <p className="text-xs text-slate-400">Chưa có lượt đăng nào cho dự án này.</p>
          ) : (
            <div className="space-y-2.5">
              {attempts.map((att) => (
                <article key={att.id} className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <code>{att.id}</code>
                    <span
                      className={`px-2 py-0.5 rounded font-semibold uppercase ${
                        att.status === "published"
                          ? "bg-emerald-950 text-emerald-300"
                          : att.status === "unknown"
                            ? "bg-amber-950 text-amber-200"
                            : att.status === "failed"
                              ? "bg-rose-950 text-rose-300"
                              : "bg-indigo-950 text-indigo-200"
                      }`}
                    >
                      {att.status}
                    </span>
                  </div>
                  <p className="text-slate-400">
                    Chế độ: <code>{att.privacy_status}</code> · Cập nhật:{" "}
                    {new Date(att.updated_at).toLocaleString("vi-VN")}
                  </p>
                  {att.remote_url ? (
                    <p className="text-emerald-300">
                      URL YouTube Shorts:{" "}
                      <a href={att.remote_url} target="_blank" rel="noreferrer" className="underline">
                        {att.remote_url}
                      </a>
                    </p>
                  ) : null}
                  {att.error_message ? (
                    <p className="text-rose-300">
                      Lỗi ({att.error_code}): {att.error_message}
                    </p>
                  ) : null}
                </article>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
