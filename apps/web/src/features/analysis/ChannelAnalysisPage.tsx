import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { MuseApiError, museApi } from "../../api/client";
import type { Channel, ChannelObservation, ChannelSkillVersion, JobRecord } from "../../api/types";
import { ErrorBanner } from "../../components/Layout";

const TERMINAL_JOB_STATES = new Set(["succeeded", "failed", "cancelled"]);

export function ChannelAnalysisPage() {
  const { id = "" } = useParams();
  const [channel, setChannel] = useState<Channel | null>(null);
  const [observed, setObserved] = useState<ChannelObservation[]>([]);
  const [inferred, setInferred] = useState<ChannelObservation[]>([]);
  const [skills, setSkills] = useState<ChannelSkillVersion[]>([]);
  const [activeJob, setActiveJob] = useState<JobRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<MuseApiError | null>(null);

  const pollDelayRef = useRef<number>(1000);

  const fetchSnapshot = useCallback(async () => {
    if (!id) return;
    try {
      const [ch, obsRes, jobsRes, skRes] = await Promise.all([
        museApi.getChannel(id),
        museApi.listObservations(id),
        museApi.listChannelJobs(id),
        museApi.listSkillVersions(id),
      ]);
      setChannel(ch);
      setObserved(obsRes.observed);
      setInferred(obsRes.inferred);
      setSkills(skRes.skill_versions);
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
    void fetchSnapshot();
  }, [fetchSnapshot]);

  // Server-authoritative polling with backoff; stops automatically on terminal state
  useEffect(() => {
    if (!activeJob || TERMINAL_JOB_STATES.has(activeJob.status)) {
      pollDelayRef.current = 1000;
      return;
    }

    let cancelled = false;
    const timeoutId = window.setTimeout(async () => {
      try {
        const freshJob = await museApi.getJob(activeJob.id);
        if (cancelled) return;
        setActiveJob(freshJob);
        if (TERMINAL_JOB_STATES.has(freshJob.status)) {
          await fetchSnapshot();
        } else {
          pollDelayRef.current = Math.min(Math.round(pollDelayRef.current * 1.4), 5000);
        }
      } catch (err) {
        if (!cancelled) setError(err as MuseApiError);
      }
    }, pollDelayRef.current);

    return () => {
      cancelled = true;
      window.clearTimeout(timeoutId);
    };
  }, [activeJob, fetchSnapshot]);

  const handleTriggerAnalysis = async () => {
    if (!id) return;
    setStarting(true);
    setError(null);
    try {
      const idemKey = `ui-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      const res = await museApi.triggerChannelAnalysis(id, idemKey);
      const job = await museApi.getJob(res.job_id);
      pollDelayRef.current = 800;
      setActiveJob(job);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setStarting(false);
    }
  };

  const handleCancelJob = async () => {
    if (!activeJob) return;
    setError(null);
    try {
      const cancelledJob = await museApi.cancelJob(activeJob.id);
      setActiveJob(cancelledJob);
    } catch (err) {
      setError(err as MuseApiError);
    }
  };

  const isRunning = Boolean(activeJob && !TERMINAL_JOB_STATES.has(activeJob.status));

  return (
    <div className="space-y-6">
      <nav aria-label="Breadcrumb" className="text-xs text-slate-400 flex items-center gap-2">
        <Link to="/channels" className="hover:text-white">
          Kênh sở hữu
        </Link>
        <span>/</span>
        <Link to={`/channels/${id}`} className="hover:text-white">
          {channel?.name || id}
        </Link>
        <span>/</span>
        <span className="text-slate-200">Channel DNA</span>
      </nav>

      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Phân tích Channel DNA &amp; Bằng chứng</h1>
          <p className="text-sm text-slate-400 mt-1">
            Tách bạch rõ <strong>dữ liệu quan sát trực tiếp (Observed)</strong> và{" "}
            <strong>nhận định suy luận (Inferred)</strong> trước khi đề xuất bản nháp <code>ChannelSkill</code>.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={starting || isRunning || (channel?.examples_count ?? 0) === 0}
            onClick={() => void handleTriggerAnalysis()}
            className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-sm font-medium text-white"
          >
            {isRunning ? "Đang phân tích..." : "Chạy Phân tích Channel DNA"}
          </button>
          {skills[0] ? (
            <Link
              to={`/channels/${id}/skills/${skills[0].id}`}
              className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-sm font-medium text-white"
            >
              Xem &amp; Duyệt ChannelSkill v{skills[0].version} ({skills[0].status})
            </Link>
          ) : null}
        </div>
      </div>

      <ErrorBanner error={error} onRetry={fetchSnapshot} />

      {channel && channel.examples_count === 0 ? (
        <div className="rounded-xl border border-amber-700/70 bg-amber-950/40 p-4 text-sm text-amber-200">
          Kênh chưa có ví dụ mẫu nào (Blocked). Hãy{" "}
          <Link to={`/channels/${id}`} className="underline font-medium">
            quay lại trang kênh để nhập ít nhất 1 ví dụ hợp lệ
          </Link>{" "}
          trước khi chạy phân tích.
        </div>
      ) : null}

      {activeJob ? (
        <section
          aria-label="Trạng thái Job chạy nền"
          role="status"
          className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-slate-200 font-medium">
              Job <code>{activeJob.id}</code> · Bước: <code>{activeJob.step}</code> · Trạng thái:{" "}
              <strong className="uppercase text-indigo-300">{activeJob.status}</strong> (Lần thử {activeJob.attempt}/
              {activeJob.max_attempts})
            </span>
            {isRunning ? (
              <button
                type="button"
                onClick={() => void handleCancelJob()}
                className="px-3 py-1 rounded border border-rose-700 text-rose-200 hover:bg-rose-950"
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
          {activeJob.error_message ? (
            <p className="text-xs text-rose-300">
              Lỗi ({activeJob.error_code}): {activeJob.error_message}
            </p>
          ) : null}
        </section>
      ) : null}

      {loading ? (
        <p className="text-sm text-slate-400">Đang tải kết quả quan sát...</p>
      ) : observed.length === 0 && inferred.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-700 p-6 text-sm text-slate-400">
          Chưa có kết quả phân tích Channel DNA nào cho kênh này. Nhấn <strong>Chạy Phân tích Channel DNA</strong> để
          bóc tách từ các ví dụ mẫu.
        </div>
      ) : (
        <div className="grid gap-6 md:grid-cols-2">
          <section aria-labelledby="observed-col-heading" className="space-y-3">
            <h2 id="observed-col-heading" className="text-base font-semibold text-emerald-300">
              Sự thật Quan sát Trực tiếp (Observed · {observed.length})
            </h2>
            {observed.map((obs) => (
              <article key={obs.id} className="rounded-xl border border-emerald-900/60 bg-slate-900/60 p-4 space-y-1.5">
                <div className="flex items-center justify-between text-xs">
                  <code className="text-emerald-300 font-medium">{obs.field}</code>
                  <span className="px-2 py-0.5 rounded bg-emerald-950 text-emerald-300">observed</span>
                </div>
                <p className="text-sm text-slate-100">{obs.value.summary}</p>
                <p className="text-xs text-slate-400">
                  Ví dụ dẫn chứng: <code>{obs.value.supporting_example_ids.join(", ")}</code>
                </p>
              </article>
            ))}
          </section>

          <section aria-labelledby="inferred-col-heading" className="space-y-3">
            <h2 id="inferred-col-heading" className="text-base font-semibold text-amber-300">
              Giả thuyết Suy luận của AI (Inferred · {inferred.length})
            </h2>
            <p className="text-xs text-amber-200/80 bg-amber-950/30 border border-amber-900/60 rounded p-2.5">
              Các mục dưới đây là đề xuất suy luận, không phải số liệu đo đạc khán giả thực tế; người vận hành cần kiểm
              tra trước khi duyệt vào ChannelSkill.
            </p>
            {inferred.map((hyp) => (
              <article key={hyp.id} className="rounded-xl border border-amber-900/60 bg-slate-900/60 p-4 space-y-1.5">
                <div className="flex items-center justify-between text-xs">
                  <code className="text-amber-300 font-medium">{hyp.field}</code>
                  <span className="px-2 py-0.5 rounded bg-amber-950 text-amber-200">
                    inferred · độ tự tin: {hyp.confidence || "unknown"}
                  </span>
                </div>
                <p className="text-sm text-slate-100">{hyp.value.summary}</p>
                {hyp.value.uncertainty_note ? (
                  <p className="text-xs text-amber-200/80 italic">{hyp.value.uncertainty_note}</p>
                ) : null}
                <p className="text-xs text-slate-400">
                  Căn cứ từ mẫu: <code>{hyp.value.supporting_example_ids.join(", ")}</code>
                </p>
              </article>
            ))}
          </section>
        </div>
      )}
    </div>
  );
}
