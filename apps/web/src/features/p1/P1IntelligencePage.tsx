import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Link, NavLink, useNavigate, useParams } from "react-router-dom";
import { MuseApiError, museApi } from "../../api/client";
import type {
  AnalyticsSnapshotRecord,
  CalendarEntryRecord,
  Channel,
  CohortMetricAggregate,
  LearningRecommendationRecord,
  ResearchFindingRecord,
  StrategyVersionRecord,
  VideoProject,
} from "../../api/types";
import { ErrorBanner } from "../../components/Layout";

export function P1IntelligencePage() {
  const { id: routeChannelId } = useParams();
  const navigate = useNavigate();

  const [channels, setChannels] = useState<Channel[]>([]);
  const [selectedChannelId, setSelectedChannelId] = useState<string>(routeChannelId || "");
  const [projects, setProjects] = useState<VideoProject[]>([]);
  const [findings, setFindings] = useState<ResearchFindingRecord[]>([]);
  const [strategies, setStrategies] = useState<StrategyVersionRecord[]>([]);
  const [calendarEntries, setCalendarEntries] = useState<CalendarEntryRecord[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");
  const [snapshots, setSnapshots] = useState<AnalyticsSnapshotRecord[]>([]);
  const [cohortSummary, setCohortSummary] = useState<Record<string, Record<string, CohortMetricAggregate>>>({});
  const [recommendations, setRecommendations] = useState<LearningRecommendationRecord[]>([]);

  // Forms
  const [resTitle, setResTitle] = useState("");
  const [resSourceRef, setResSourceRef] = useState("");
  const [resRights, setResRights] = useState("operator_curated_dataset");
  const [compFit, setCompFit] = useState("88");
  const [compMomentum, setCompMomentum] = useState(""); // empty = missing!
  const [compGap, setCompGap] = useState("80");
  const [compFeas, setCompFeas] = useState("85");

  const [pillarsText, setPillarsText] = useState("Mẹo thực hành nhanh, Phân tích sai lầm phổ biến");
  const [cadencePerWeek, setCadencePerWeek] = useState("3");
  const [calTopic, setCalTopic] = useState("");
  const [calDate, setCalDate] = useState("2026-12-15");

  const [snapPostId, setSnapPostId] = useState("yt_post_01");
  const [snapAgeHours, setSnapAgeHours] = useState("48");
  const [snapViews, setSnapViews] = useState("1500");
  const [snapAvp, setSnapAvp] = useState("64.5");
  const [snapCtr, setSnapCtr] = useState(""); // empty = missing != 0!

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MuseApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadChannelData = useCallback(async (chId: string) => {
    if (!chId) return;
    setError(null);
    try {
      const [fRes, stRes, prRes, recRes] = await Promise.all([
        museApi.listChannelFindings(chId),
        museApi.listStrategyVersions(chId),
        museApi.listProjects(chId),
        museApi.listRecommendations(chId),
      ]);
      setFindings(fRes.findings);
      setStrategies(stRes.strategy_versions);
      setProjects(prRes.projects);
      setRecommendations(recRes.recommendations);

      const approvedSt = stRes.strategy_versions.find((s) => s.status === "approved") || stRes.strategy_versions[0];
      if (approvedSt) {
        const calRes = await museApi.listCalendarEntries(approvedSt.id);
        setCalendarEntries(calRes.calendar_entries);
      } else {
        setCalendarEntries([]);
      }

      const targetProj = prRes.projects[0]?.id || "";
      setSelectedProjectId((prev) => prev || targetProj);
      if (targetProj) {
        const anRes = await museApi.getProjectAnalytics(targetProj);
        setSnapshots(anRes.snapshots);
        setCohortSummary(anRes.cohort_summary);
      } else {
        setSnapshots([]);
        setCohortSummary({});
      }
    } catch (err) {
      setError(err as MuseApiError);
    }
  }, []);

  useEffect(() => {
    const init = async () => {
      setLoading(true);
      try {
        const chRes = await museApi.listChannels();
        setChannels(chRes.channels);
        const chosen = routeChannelId || chRes.channels[0]?.id || "";
        setSelectedChannelId(chosen);
        if (chosen) {
          await loadChannelData(chosen);
        }
      } catch (err) {
        setError(err as MuseApiError);
      } finally {
        setLoading(false);
      }
    };
    void init();
  }, [routeChannelId, loadChannelData]);

  const handleIngestResearch = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedChannelId || !resSourceRef.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await museApi.runResearchIngestion(selectedChannelId, [
        {
          source_ref: resSourceRef.trim(),
          rights_basis: resRights,
          title: resTitle.trim() || "Chủ đề nghiên cứu thị trường",
          components: {
            audience_fit: compFit ? Number(compFit) : null,
            recent_momentum: compMomentum.trim() === "" ? null : Number(compMomentum),
            competition_gap: compGap ? Number(compGap) : null,
            production_feasibility: compFeas ? Number(compFeas) : null,
          },
        },
      ]);
      setResSourceRef("");
      setResTitle("");
      await loadChannelData(selectedChannelId);
      setNotice(
        `Đã nạp bằng chứng thị trường (Thêm mới: ${res.inserted_count}, Khử trùng: ${res.deduplicated_count}).`
      );
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleCreateStrategy = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedChannelId) return;
    setBusy(true);
    setError(null);
    try {
      const pillars = pillarsText
        .split(",")
        .map((p) => p.trim())
        .filter(Boolean);
      const created = await museApi.createStrategyVersion(selectedChannelId, {
        rules: {
          content_pillars: pillars,
          target_cadence_per_week: Number(cadencePerWeek) || 3,
        },
      });
      await museApi.approveStrategyVersion(created.id);
      await loadChannelData(selectedChannelId);
      setNotice(`Đã tạo và phê duyệt StrategyVersion v${created.version}.`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleRollbackStrategy = async (sourceVersionId: string, sourceVer: number) => {
    if (!selectedChannelId) return;
    setBusy(true);
    setError(null);
    try {
      const cloned = await museApi.createStrategyVersion(selectedChannelId, {
        clone_from_version_id: sourceVersionId,
      });
      await museApi.approveStrategyVersion(cloned.id);
      await loadChannelData(selectedChannelId);
      setNotice(`Đã Rollback quy tắc từ v${sourceVer} bằng cách tạo và duyệt bản bất biến mới v${cloned.version}.`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleAddCalendar = async (e: FormEvent) => {
    e.preventDefault();
    const approvedSt = strategies.find((s) => s.status === "approved");
    if (!approvedSt || !calTopic.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await museApi.createCalendarEntry(approvedSt.id, {
        topic: calTopic.trim(),
        planned_at: calDate,
      });
      setCalTopic("");
      await loadChannelData(selectedChannelId);
      setNotice("Đã thêm chủ đề vào Lịch đăng nội dung.");
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleCreateProjectFromCalendar = async (entryId: string) => {
    setBusy(true);
    setError(null);
    try {
      const proj = await museApi.createProjectFromCalendarEntry(entryId);
      navigate(`/projects/${proj.id}/script`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleSyncAnalytics = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedProjectId) return;
    setBusy(true);
    setError(null);
    try {
      const res = await museApi.syncAnalyticsSnapshots(selectedProjectId, {
        external_post_id: snapPostId.trim(),
        age_hours: Number(snapAgeHours) || 48,
        metrics: [
          {
            metric_name: "views",
            availability: snapViews.trim() === "" ? "missing" : "available",
            value: snapViews.trim() === "" ? null : Number(snapViews),
          },
          {
            metric_name: "average_view_percentage",
            availability: snapAvp.trim() === "" ? "missing" : "available",
            value: snapAvp.trim() === "" ? null : Number(snapAvp),
          },
          {
            metric_name: "impressions_ctr",
            availability: snapCtr.trim() === "" ? "missing" : "available",
            value: snapCtr.trim() === "" ? null : Number(snapCtr),
          },
        ],
      });
      setSnapshots(res.snapshots);
      setCohortSummary(res.cohort_summary);
      setNotice("Đã lưu Analytics Snapshot (giữ nguyên NULL cho chỉ số khuyết — không ép thành số 0!).");
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleRunLearning = async () => {
    if (!selectedChannelId) return;
    setBusy(true);
    setError(null);
    try {
      const res = await museApi.runChannelLearning(selectedChannelId);
      setRecommendations(res.recommendations);
      setCohortSummary(res.cohort_summary);
      setNotice(`Đã chạy vòng lặp học hỏi theo tầng tuổi bài đăng (wf-08) — sinh ${res.recommendations.length} đề xuất.`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleRecommendationDecision = async (recId: string, decision: "accept_as_draft" | "reject") => {
    setBusy(true);
    setError(null);
    try {
      const res = await museApi.decideRecommendation(recId, decision);
      await loadChannelData(selectedChannelId);
      if (res.created_skill_draft) {
        setNotice(
          `Đã tạo bản nháp ChannelSkill v${res.created_skill_draft.version} (status=draft). Bản approved hiện hành vẫn được giữ nguyên cho tới khi bạn tự duyệt!`
        );
      } else {
        setNotice("Đã từ chối đề xuất học hỏi.");
      }
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <p role="status" className="text-sm text-slate-400">
        Đang tải dữ liệu P1 Research, Strategy, Analytics &amp; Learning...
      </p>
    );
  }

  return (
    <div className="space-y-6">
      <nav
        aria-label="Điều hướng chuyên khu P1"
        className="rounded-xl border border-slate-800 bg-slate-900/70 p-2 flex flex-wrap items-center gap-2 text-xs"
      >
        {[
          { to: "/research", label: "Research & Score (/research)" },
          { to: "/strategy", label: "Strategy (/strategy)" },
          { to: "/calendar", label: "Calendar (/calendar)" },
          { to: "/analytics", label: "Analytics (/analytics)" },
          { to: "/recommendations", label: "Learning (/recommendations)" },
        ].map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            className={({ isActive }) =>
              `px-3 py-1.5 rounded-lg font-medium ${
                isActive ? "bg-indigo-600 text-white" : "text-slate-300 hover:bg-slate-800"
              }`
            }
          >
            {item.label}
          </NavLink>
        ))}
      </nav>

      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white">P1 Growth Loop: Research · Strategy · Analytics · Learning</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Chấm điểm cơ hội giải thích được (<code>RE-02</code>), lịch đăng có version (<code>ST-01</code>),{" "}
            <code>missing != 0</code> (<code>AN-01</code>) và đề xuất <code>ChannelSkill draft</code> không tự kích hoạt (<code>LE-01</code>).
          </p>
        </div>
        {channels.length > 0 ? (
          <select
            aria-label="Chọn kênh phân tích P1"
            value={selectedChannelId}
            onChange={(e) => {
              setSelectedChannelId(e.target.value);
              void loadChannelData(e.target.value);
            }}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          >
            {channels.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        ) : null}
      </div>

      <ErrorBanner error={error} onRetry={() => void loadChannelData(selectedChannelId)} />

      {notice ? (
        <div role="status" className="rounded-lg border border-emerald-700/80 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200">
          {notice}
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-2">
        {/* 1. Market Research & Explainable Opportunity Score */}
        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
          <h2 className="text-base font-semibold text-white">1. Bằng chứng Thị trường &amp; Opportunity Score (wf-07)</h2>
          <form onSubmit={(e) => void handleIngestResearch(e)} className="space-y-2.5 text-xs">
            <div className="grid sm:grid-cols-2 gap-2">
              <input
                aria-label="Tiêu đề chủ đề thị trường"
                value={resTitle}
                onChange={(e) => setResTitle(e.target.value)}
                placeholder="Tiêu đề / Chủ đề tham khảo..."
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
              />
              <select
                aria-label="Cơ sở quyền nghiên cứu"
                value={resRights}
                onChange={(e) => setResRights(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
              >
                <option value="operator_curated_dataset">Bộ dữ liệu chọn lọc hợp lệ</option>
                <option value="official_youtube_public_api">Official YouTube Public API</option>
                <option value="owned_channel_export">Dữ liệu xuất từ kênh sở hữu</option>
              </select>
            </div>
            <input
              aria-label="Nguồn tham chiếu research source_ref"
              required
              value={resSourceRef}
              onChange={(e) => setResSourceRef(e.target.value)}
              placeholder="URL hoặc mã nguồn tham chiếu (source_ref)..."
              className="w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
            />
            <div className="grid grid-cols-4 gap-2">
              <input
                aria-label="Điểm audience_fit"
                type="number"
                value={compFit}
                onChange={(e) => setCompFit(e.target.value)}
                placeholder="Fit (0-100)"
                className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-white"
              />
              <input
                aria-label="Điểm recent_momentum"
                type="number"
                value={compMomentum}
                onChange={(e) => setCompMomentum(e.target.value)}
                placeholder="Momentum (Trống=Missing)"
                className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-white"
              />
              <input
                aria-label="Điểm competition_gap"
                type="number"
                value={compGap}
                onChange={(e) => setCompGap(e.target.value)}
                placeholder="Gap (0-100)"
                className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-white"
              />
              <input
                aria-label="Điểm production_feasibility"
                type="number"
                value={compFeas}
                onChange={(e) => setCompFeas(e.target.value)}
                placeholder="Feasibility"
                className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-white"
              />
            </div>
            <button
              type="submit"
              disabled={busy || !selectedChannelId}
              className="w-full py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 font-semibold text-white"
            >
              Chấm Điểm &amp; Lưu Bằng Chứng (Tự động Dedup)
            </button>
          </form>

          <div className="space-y-2 max-h-60 overflow-y-auto">
            {findings.map((f) => (
              <article key={f.id} className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-1">
                <div className="flex items-center justify-between">
                  <strong className="text-slate-100">{f.normalized.title || f.source_ref}</strong>
                  {f.score ? (
                    <span className="px-2 py-0.5 rounded bg-indigo-950 text-indigo-200 font-semibold">
                      Score: {f.score.total_score} ({f.score.confidence})
                    </span>
                  ) : null}
                </div>
                {f.score ? (
                  <p className="text-slate-400">
                    Weights v{f.score.weights_version} · {f.score.explanation}
                  </p>
                ) : null}
              </article>
            ))}
          </div>
        </section>

        {/* 2. Versioned Strategy & Content Calendar */}
        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
          <h2 className="text-base font-semibold text-white">2. StrategyVersion &amp; Lịch Đăng (ST-01)</h2>
          <form onSubmit={(e) => void handleCreateStrategy(e)} className="space-y-2 text-xs">
            <div className="grid grid-cols-4 gap-2">
              <input
                aria-label="Các trụ cột nội dung chiến lược"
                value={pillarsText}
                onChange={(e) => setPillarsText(e.target.value)}
                className="col-span-3 rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
              />
              <input
                aria-label="Tần suất đăng mỗi tuần"
                type="number"
                min={1}
                max={21}
                value={cadencePerWeek}
                onChange={(e) => setCadencePerWeek(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
              />
            </div>
            <button
              type="submit"
              disabled={busy || !selectedChannelId}
              className="w-full py-2 rounded-lg border border-indigo-600 text-indigo-200 hover:bg-indigo-950/60 font-semibold"
            >
              Tạo &amp; Duyệt StrategyVersion Mới
            </button>
          </form>

          {strategies.length > 0 ? (
            <div className="space-y-1.5 text-xs">
              {strategies.slice(0, 3).map((st) => (
                <div key={st.id} className="flex items-center justify-between rounded border border-slate-800 bg-slate-950/60 px-3 py-1.5">
                  <span>
                    Strategy <strong>v{st.version}</strong> ({st.status}) — {st.rules.content_pillars.join(", ")}
                  </span>
                  {st.status === "retired" ? (
                    <button
                      type="button"
                      onClick={() => void handleRollbackStrategy(st.id, st.version)}
                      className="text-amber-300 underline"
                    >
                      Rollback về v{st.version}
                    </button>
                  ) : null}
                </div>
              ))}
            </div>
          ) : null}

          <form onSubmit={(e) => void handleAddCalendar(e)} className="flex gap-2 text-xs pt-1">
            <input
              aria-label="Chủ đề lịch đăng"
              value={calTopic}
              onChange={(e) => setCalTopic(e.target.value)}
              placeholder="Chủ đề lên lịch..."
              className="flex-1 rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-white"
            />
            <input
              aria-label="Ngày dự kiến đăng"
              type="date"
              value={calDate}
              onChange={(e) => setCalDate(e.target.value)}
              className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
            />
            <button
              type="submit"
              disabled={busy || strategies.every((s) => s.status !== "approved")}
              className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-white font-semibold"
            >
              + Lịch
            </button>
          </form>

          <div className="space-y-1.5 text-xs">
            {calendarEntries.map((ce) => (
              <div key={ce.id} className="flex items-center justify-between rounded border border-slate-800 bg-slate-950/70 px-3 py-2">
                <span>
                  <strong>{ce.planned_at}:</strong> {ce.topic}
                </span>
                {ce.project_id ? (
                  <Link to={`/projects/${ce.project_id}/script`} className="text-indigo-300 underline">
                    Mở Project →
                  </Link>
                ) : (
                  <button
                    type="button"
                    onClick={() => void handleCreateProjectFromCalendar(ce.id)}
                    className="px-2.5 py-1 rounded bg-indigo-600 text-white font-medium"
                  >
                    Tạo VideoProject
                  </button>
                )}
              </div>
            ))}
          </div>
        </section>

        {/* 3. Analytics Snapshots (missing != 0) */}
        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
          <h2 className="text-base font-semibold text-white">3. Analytics Snapshots — Missing != 0 (AN-01)</h2>
          {projects.length > 0 ? (
            <form onSubmit={(e) => void handleSyncAnalytics(e)} className="space-y-2.5 text-xs">
              <div className="grid grid-cols-3 gap-2">
                <select
                  aria-label="Chọn dự án ghi nhận analytics"
                  value={selectedProjectId}
                  onChange={(e) => {
                    setSelectedProjectId(e.target.value);
                    void museApi.getProjectAnalytics(e.target.value).then((r) => {
                      setSnapshots(r.snapshots);
                      setCohortSummary(r.cohort_summary);
                    });
                  }}
                  className="col-span-2 rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
                >
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.topic}
                    </option>
                  ))}
                </select>
                <input
                  aria-label="Tuổi bài đăng tính theo giờ"
                  type="number"
                  value={snapAgeHours}
                  onChange={(e) => setSnapAgeHours(e.target.value)}
                  placeholder="Tuổi (giờ)"
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
                />
              </div>
              <div className="grid grid-cols-4 gap-2">
                <input
                  aria-label="Mã bài đăng external_post_id"
                  value={snapPostId}
                  onChange={(e) => setSnapPostId(e.target.value)}
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
                />
                <input
                  aria-label="Lượt xem views"
                  value={snapViews}
                  onChange={(e) => setSnapViews(e.target.value)}
                  placeholder="Views"
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
                />
                <input
                  aria-label="Tỷ lệ xem trung bình AVP"
                  value={snapAvp}
                  onChange={(e) => setSnapAvp(e.target.value)}
                  placeholder="AVP %"
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
                />
                <input
                  aria-label="Impressions CTR để trống nếu chưa có dữ liệu"
                  value={snapCtr}
                  onChange={(e) => setSnapCtr(e.target.value)}
                  placeholder="CTR (Trống=Missing)"
                  className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-white"
                />
              </div>
              <button
                type="submit"
                disabled={busy}
                className="w-full py-2 rounded-lg border border-emerald-600 text-emerald-200 hover:bg-emerald-950/50 font-semibold"
              >
                Ghi Snapshot Theo Tuổi Bài Đăng
              </button>
              <button
                type="button"
                disabled={busy || !selectedProjectId}
                onClick={() =>
                  void museApi
                    .syncYouTubeAnalytics(selectedProjectId, Number(snapAgeHours) || 48)
                    .then((res) => {
                      setSnapshots(res.snapshots);
                      setCohortSummary(res.cohort_summary);
                      setNotice("Đã đồng bộ chỉ số từ YouTube Data API v3 (missing != 0).");
                    })
                    .catch((err) => setError(err as MuseApiError))
                }
                className="w-full py-2 rounded-lg border border-indigo-600 text-indigo-200 hover:bg-indigo-950/50 font-semibold"
              >
                Đồng bộ Tự động từ YouTube Data API v3 (videos.list)
              </button>
            </form>
          ) : (
            <p className="text-xs text-slate-400">Hãy tạo ít nhất 1 VideoProject để ghi nhận chỉ số sau đăng.</p>
          )}

          <div className="space-y-1.5 text-xs">
            {snapshots.map((s) => (
              <div key={s.id} className="flex items-center justify-between rounded border border-slate-800 bg-slate-950/70 px-3 py-1.5">
                <span>
                  <code>{s.metric_name}</code> (mốc {s.age_hours}h)
                </span>
                {s.availability === "available" && s.value !== null ? (
                  <strong className="text-emerald-300">{s.value}</strong>
                ) : (
                  <span className="text-amber-300 italic">Chưa có dữ liệu ({s.availability} — không tính là 0)</span>
                )}
              </div>
            ))}
          </div>
        </section>

        {/* 4. Cohort Learning Recommendations (Draft Only — Never Auto-Activate) */}
        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-white">4. Đề xuất Học hỏi (wf-08 · No Auto-Activation)</h2>
            <button
              type="button"
              disabled={busy || !selectedChannelId}
              onClick={() => void handleRunLearning()}
              className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white"
            >
              Chạy Phân tích Cohort
            </button>
          </div>

          {Object.keys(cohortSummary).length > 0 ? (
            <p className="text-xs text-slate-400">
              Các tầng tuổi mẫu đang có: <code>{Object.keys(cohortSummary).join(", ")}</code>
            </p>
          ) : null}

          <div className="space-y-3 text-xs">
            {recommendations.length === 0 ? (
              <p className="text-slate-400">Chưa có đề xuất nào. Hãy ghi nhận snapshot mốc 24h–72h rồi bấm Chạy Phân tích Cohort.</p>
            ) : (
              recommendations.map((rec) => (
                <article key={rec.id} className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-indigo-300">{rec.proposed_change.summary}</span>
                    <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-200">
                      Confidence: {rec.confidence} · {rec.status}
                    </span>
                  </div>
                  <p className="text-slate-400">{rec.evidence.framing}</p>
                  {rec.created_skill_draft_id ? (
                    <Link
                      to={`/channels/${selectedChannelId}/skills/${rec.created_skill_draft_id}`}
                      className="inline-block text-emerald-300 underline font-semibold"
                    >
                      Mở Bản Nháp ChannelSkill Mới ({rec.created_skill_draft_id}) để Review →
                    </Link>
                  ) : rec.status === "draft" ? (
                    <div className="flex gap-2 pt-1">
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleRecommendationDecision(rec.id, "accept_as_draft")}
                        className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-white font-semibold"
                      >
                        Tạo Bản Nháp ChannelSkill Mới (Không tự kích hoạt)
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleRecommendationDecision(rec.id, "reject")}
                        className="px-3 py-1.5 rounded border border-rose-800 text-rose-300 hover:bg-rose-950"
                      >
                        Từ chối
                      </button>
                    </div>
                  ) : null}
                </article>
              ))
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
