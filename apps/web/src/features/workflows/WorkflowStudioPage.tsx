import { type FormEvent, useCallback, useEffect, useState } from "react";
import { MuseApiError, museApi } from "../../api/client";
import type { Channel, WorkflowEvalRunRecord, WorkflowPackInfo } from "../../api/types";
import { ErrorBanner } from "../../components/Layout";

export function WorkflowStudioPage() {
  const [workflows, setWorkflows] = useState<WorkflowPackInfo[]>([]);
  const [channels, setChannels] = useState<Channel[]>([]);
  const [selectedChannelId, setSelectedChannelId] = useState("");
  const [evalRuns, setEvalRuns] = useState<WorkflowEvalRunRecord[]>([]);

  const [editingWfId, setEditingWfId] = useState<string | null>(null);
  const [tunablesJsonText, setTunablesJsonText] = useState("");
  const [overrideNote, setOverrideNote] = useState("");

  const [evalTopicsText, setEvalTopicsText] = useState(
    "Mẹo tập trung sâu khi làm việc tại nhà\nCách giảm mỏi mắt khi nhìn màn hình máy tính"
  );
  const [candWpm, setCandWpm] = useState(145);
  const [candMinScore, setCandMinScore] = useState(8.2);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MuseApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [wfRes, chRes] = await Promise.all([museApi.listWorkflows(), museApi.listChannels()]);
      setWorkflows(wfRes.workflows);
      setChannels(chRes.channels);
      const firstCh = chRes.channels[0]?.id || "";
      setSelectedChannelId((prev) => prev || firstCh);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setLoading(false);
    }
  }, []);

  const loadEvalHistory = useCallback(async (chId: string) => {
    if (!chId) {
      setEvalRuns([]);
      return;
    }
    try {
      const res = await museApi.listChannelWorkflowEvals(chId);
      setEvalRuns(res.eval_runs);
    } catch {
      setEvalRuns([]);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (selectedChannelId) {
      void loadEvalHistory(selectedChannelId);
    }
  }, [selectedChannelId, loadEvalHistory]);

  const startEditWorkflow = (wf: WorkflowPackInfo) => {
    setEditingWfId(wf.workflow_id);
    setTunablesJsonText(JSON.stringify(wf.active_tunables, null, 2));
    setOverrideNote("");
    setNotice(null);
  };

  const handleSaveTunables = async (e: FormEvent) => {
    e.preventDefault();
    if (!editingWfId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      let parsed: Record<string, unknown>;
      try {
        parsed = JSON.parse(tunablesJsonText) as Record<string, unknown>;
      } catch {
        throw new MuseApiError({
          code: "invalid_json",
          message: "Chuỗi JSON thông số Tunables không hợp lệ.",
          status: 422,
          correlationId: "local_ui",
          retryable: false,
        });
      }
      const res = await museApi.saveWorkflowTunables(editingWfId, {
        tunables: parsed,
        note: overrideNote.trim(),
      });
      setEditingWfId(null);
      await loadAll();
      setNotice(`Đã lưu Override v${res.override_version} cho ${res.workflow_id}.`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleResetTunables = async (workflowId: string) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await museApi.resetWorkflowTunables(workflowId);
      if (editingWfId === workflowId) setEditingWfId(null);
      await loadAll();
      setNotice(`Đã khôi phục thông số mặc định cho ${workflowId}.`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleRunAbEval = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedChannelId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const topics = evalTopicsText
        .split("\n")
        .map((t) => t.trim())
        .filter(Boolean);
      const res = await museApi.runWorkflowAbEval({
        channel_id: selectedChannelId,
        workflow_id: "wf-03-shorts-script-and-storyboard",
        candidate_tunables: {
          vi_speaking_rate_wpm: Number(candWpm),
          min_rubric_pass_score: Number(candMinScore),
        },
        topics,
      });
      await loadEvalHistory(selectedChannelId);
      setNotice(
        `Hoàn tất A/B Eval (${res.eval_id}): Baseline ${res.summary.baseline_pass_rate} vs Candidate ${res.summary.candidate_pass_rate} → Khuyến nghị: ${res.recommendation}.`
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
        Đang tải danh sách Workflow Packs (wf-01..08)...
      </p>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-white">Workflow Pack Studio &amp; Offline A/B Eval</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Tinh chỉnh thông số an toàn có phiên bản cho bộ <code>wf-01..08</code> (không phơi bày raw system prompt theo D-003).
          </p>
        </div>
      </div>

      <ErrorBanner error={error} onRetry={loadAll} />

      {notice ? (
        <div role="status" className="rounded-lg border border-emerald-700/80 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200">
          {notice}
        </div>
      ) : null}

      {/* Section 1: Declarative Workflow Packs wf-01..08 */}
      <section className="space-y-3">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
          Bộ 8 Workflow Packs (Declarative Tunables)
        </h2>
        <div className="grid gap-4 md:grid-cols-2">
          {workflows.map((wf) => {
            const isEditing = editingWfId === wf.workflow_id;
            return (
              <div
                key={wf.workflow_id}
                className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-semibold text-white">{wf.workflow_id}</h3>
                    <p className="text-[11px] text-slate-400">
                      v{wf.version} · Nguồn: <code>{wf.source}</code> · SHA: <code>{wf.sha256.slice(0, 10)}</code>
                    </p>
                  </div>
                  {wf.override_version ? (
                    <span className="px-2 py-0.5 rounded-full bg-amber-950/80 border border-amber-700 text-[11px] text-amber-200">
                      Override v{wf.override_version}
                    </span>
                  ) : (
                    <span className="px-2 py-0.5 rounded-full bg-slate-800 text-[11px] text-slate-300">
                      Mặc định
                    </span>
                  )}
                </div>

                {!isEditing ? (
                  <>
                    <pre className="rounded-lg bg-slate-950 border border-slate-800 p-2.5 text-xs text-slate-300 overflow-x-auto">
                      {JSON.stringify(wf.active_tunables, null, 2)}
                    </pre>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => startEditWorkflow(wf)}
                        className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white"
                      >
                        Tinh chỉnh Tunables
                      </button>
                      {wf.override_version ? (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleResetTunables(wf.workflow_id)}
                          className="px-3 py-1.5 rounded-lg border border-slate-700 hover:bg-slate-800 text-xs text-slate-200"
                        >
                          Khôi phục mặc định
                        </button>
                      ) : null}
                    </div>
                  </>
                ) : (
                  <form onSubmit={handleSaveTunables} className="space-y-2.5">
                    <label className="block text-xs text-slate-300">
                      Thông số Tunables (JSON Allowlist)
                      <textarea
                        aria-label={`Tunables JSON cho ${wf.workflow_id}`}
                        rows={5}
                        value={tunablesJsonText}
                        onChange={(e) => setTunablesJsonText(e.target.value)}
                        className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 font-mono text-xs text-slate-100"
                      />
                    </label>
                    <input
                      type="text"
                      placeholder="Ghi chú lý do tinh chỉnh..."
                      value={overrideNote}
                      onChange={(e) => setOverrideNote(e.target.value)}
                      className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs text-slate-100"
                    />
                    <div className="flex items-center gap-2">
                      <button
                        type="submit"
                        disabled={busy}
                        className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white"
                      >
                        Lưu Override
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingWfId(null)}
                        className="px-3 py-1.5 rounded-lg border border-slate-700 text-xs text-slate-300"
                      >
                        Hủy
                      </button>
                    </div>
                  </form>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* Section 2: Offline A/B Eval Runner for wf-03 */}
      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
        <div>
          <h2 className="text-base font-semibold text-white">
            Trình chạy A/B Eval Offline (<code>wf-03-shorts-script-and-storyboard</code>)
          </h2>
          <p className="text-xs text-slate-400">
            So sánh trực tiếp thông số Baseline hiện hành với Candidate trên tập chủ đề mẫu dựa trên ChannelSkill đã duyệt.
          </p>
        </div>

        <form onSubmit={handleRunAbEval} className="grid gap-4 md:grid-cols-3">
          <label className="block text-xs text-slate-300">
            Kênh áp dụng ChannelSkill
            <select
              aria-label="Kênh chạy A/B Eval"
              value={selectedChannelId}
              onChange={(e) => setSelectedChannelId(e.target.value)}
              className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-white"
            >
              {channels.length === 0 ? <option value="">-- Chưa có kênh --</option> : null}
              {channels.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>

          <label className="block text-xs text-slate-300">
            Candidate: Tốc độ đọc tiếng Việt (WPM)
            <input
              type="number"
              min={90}
              max={220}
              value={candWpm}
              onChange={(e) => setCandWpm(Number(e.target.value))}
              className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-white"
            />
          </label>

          <label className="block text-xs text-slate-300">
            Candidate: Ngưỡng điểm Rubric tối thiểu
            <input
              type="number"
              step="0.1"
              min={5}
              max={9.8}
              value={candMinScore}
              onChange={(e) => setCandMinScore(Number(e.target.value))}
              className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-white"
            />
          </label>

          <label className="block text-xs text-slate-300 md:col-span-3">
            Danh sách chủ đề thử nghiệm (mỗi dòng 1 chủ đề, tối đa 5)
            <textarea
              rows={3}
              value={evalTopicsText}
              onChange={(e) => setEvalTopicsText(e.target.value)}
              className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-white"
            />
          </label>

          <div className="md:col-span-3">
            <button
              type="submit"
              disabled={busy || !selectedChannelId}
              className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-semibold text-white"
            >
              Chạy A/B Eval So Sánh
            </button>
          </div>
        </form>

        {evalRuns.length > 0 ? (
          <div className="space-y-3 pt-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Lịch sử A/B Eval của kênh
            </h3>
            {evalRuns.map((ev) => (
              <div key={ev.eval_id} className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-white">
                    {ev.eval_id} · Baseline {ev.summary.baseline_pass_rate} vs Candidate {ev.summary.candidate_pass_rate}
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded-full border ${
                      ev.recommendation === "adopt_candidate"
                        ? "bg-emerald-950/70 border-emerald-700 text-emerald-200"
                        : "bg-slate-800 border-slate-700 text-slate-300"
                    }`}
                  >
                    {ev.recommendation}
                  </span>
                </div>
                <div className="grid gap-2 md:grid-cols-2">
                  {ev.summary.topics.map((t, idx) => (
                    <div key={idx} className="rounded border border-slate-800 p-2 text-[11px] text-slate-300">
                      <p className="font-medium text-white truncate">{t.topic}</p>
                      <p>
                        Baseline: {t.baseline.estimated_seconds}s · Rubric {t.baseline.rubric_score} (
                        {t.baseline.rubric_passed ? "Đạt" : "Trượt"})
                      </p>
                      <p>
                        Candidate: {t.candidate.estimated_seconds}s · Rubric {t.candidate.rubric_score} (
                        {t.candidate.rubric_passed ? "Đạt" : "Trượt"})
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        ) : null}
      </section>
    </div>
  );
}
