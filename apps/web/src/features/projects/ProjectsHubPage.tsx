import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { MuseApiError, museApi } from "../../api/client";
import type { Channel, TopicIdeaProposal, VideoProject } from "../../api/types";
import { ErrorBanner } from "../../components/Layout";

function nextActionRoute(project: VideoProject): { to: string; label: string } {
  switch (project.status) {
    case "draft":
    case "script_review":
      return { to: `/projects/${project.id}/script`, label: "Mở Kịch bản (G1)" };
    case "production":
      return { to: `/projects/${project.id}/production`, label: "Mở Production" };
    case "final_review":
      return { to: `/projects/${project.id}/review`, label: "Duyệt Final (G2)" };
    case "approved":
    case "published":
      return { to: `/projects/${project.id}/publish`, label: "Mở Xuất bản (G3)" };
    default:
      return { to: `/projects/${project.id}/script`, label: "Chi tiết Dự án" };
  }
}

export function ProjectsHubPage() {
  const navigate = useNavigate();

  const [channels, setChannels] = useState<Channel[]>([]);
  const [projects, setProjects] = useState<VideoProject[]>([]);
  const [proposals, setProposals] = useState<TopicIdeaProposal[]>([]);

  const [filterChannelId, setFilterChannelId] = useState("");
  const [filterStatus, setFilterStatus] = useState("");

  const [ideationChannelId, setIdeationChannelId] = useState("");
  const [focusNote, setFocusNote] = useState("");
  const [ideaCount, setIdeaCount] = useState(3);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MuseApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [chRes, prjRes] = await Promise.all([
        museApi.listChannels(),
        museApi.listProjects(filterChannelId || undefined),
      ]);
      setChannels(chRes.channels);
      setProjects(prjRes.projects);
      const defaultCh = chRes.channels[0]?.id || "";
      setIdeationChannelId((prev) => prev || defaultCh);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setLoading(false);
    }
  }, [filterChannelId]);

  const loadIdeas = useCallback(async (chId: string) => {
    if (!chId) {
      setProposals([]);
      return;
    }
    try {
      const res = await museApi.listIdeaProposals(chId);
      setProposals(res.proposals);
    } catch {
      setProposals([]);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (ideationChannelId) {
      void loadIdeas(ideationChannelId);
    }
  }, [ideationChannelId, loadIdeas]);

  const handleGenerateIdeas = async (e: FormEvent) => {
    e.preventDefault();
    if (!ideationChannelId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await museApi.generateIdeaProposals(ideationChannelId, {
        count: Number(ideaCount),
        focus_note: focusNote.trim(),
      });
      await loadIdeas(ideationChannelId);
      setNotice(`Đã đề xuất ${res.proposals.length} ý tưởng chủ đề & câu mở đầu 3 giây bám sát ChannelSkill.`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleSpawnProject = async (proposalId: string) => {
    setBusy(true);
    setError(null);
    try {
      const proj = await museApi.createProjectFromIdeaProposal(proposalId);
      navigate(`/projects/${proj.id}/script`);
    } catch (err) {
      setError(err as MuseApiError);
      setBusy(false);
    }
  };

  const visibleProjects = filterStatus ? projects.filter((p) => p.status === filterStatus) : projects;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-white">Trung tâm Dự án Video &amp; Đề xuất Ý tưởng AI (CT-01)</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Theo dõi tiến độ các cổng duyệt (Script G1 · Final Render G2 · Publish G3) và khởi tạo nhanh dự án từ gợi ý Hook 3 giây.
          </p>
        </div>
        <Link
          to="/projects/new"
          className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white"
        >
          + Tạo Dự Án Thủ Công
        </Link>
      </div>

      <ErrorBanner error={error} onRetry={loadAll} />

      {notice ? (
        <div role="status" className="rounded-lg border border-emerald-700/80 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200">
          {notice}
        </div>
      ) : null}

      {/* AI Topic & Hook Ideation Studio */}
      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
        <div>
          <h2 className="text-base font-semibold text-white">Bộ Đề xuất Ý tưởng &amp; Hook 3 Giây Bám sát ChannelSkill</h2>
          <p className="text-xs text-slate-400">
            Tự động kết hợp ChannelSkill đã duyệt, trụ cột StrategyVersion và các tín hiệu cơ hội của kênh.
          </p>
        </div>

        <form onSubmit={handleGenerateIdeas} className="grid gap-3 md:grid-cols-12 items-end">
          <label className="block text-xs text-slate-300 md:col-span-4">
            Kênh sở hữu
            <select
              aria-label="Kênh sinh ý tưởng"
              value={ideationChannelId}
              onChange={(e) => setIdeationChannelId(e.target.value)}
              className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-white"
            >
              {channels.length === 0 ? <option value="">-- Chưa có kênh --</option> : null}
              {channels.map((ch) => (
                <option key={ch.id} value={ch.id}>
                  {ch.name}
                </option>
              ))}
            </select>
          </label>

          <label className="block text-xs text-slate-300 md:col-span-5">
            Góc nhìn / đối tượng ưu tiên (tùy chọn)
            <input
              type="text"
              placeholder="Ví dụ: dành cho sinh viên ôn thi hoặc dân văn phòng..."
              value={focusNote}
              onChange={(e) => setFocusNote(e.target.value)}
              className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-white"
            />
          </label>

          <label className="block text-xs text-slate-300 md:col-span-1">
            Số lượng
            <select
              value={ideaCount}
              onChange={(e) => setIdeaCount(Number(e.target.value))}
              className="mt-1 w-full rounded-lg bg-slate-950 border border-slate-700 px-2 py-2 text-xs text-white"
            >
              <option value={3}>3</option>
              <option value={4}>4</option>
              <option value={5}>5</option>
            </select>
          </label>

          <div className="md:col-span-2">
            <button
              type="submit"
              disabled={busy || !ideationChannelId}
              className="w-full px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-semibold text-white"
            >
              Đề xuất Ý tưởng
            </button>
          </div>
        </form>

        {proposals.length > 0 ? (
          <div className="grid gap-3 md:grid-cols-3 pt-2">
            {proposals.slice(0, 6).map((p) => (
              <div key={p.id} className="rounded-lg border border-slate-800 bg-slate-950/70 p-3.5 flex flex-col justify-between space-y-3">
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2 text-[11px]">
                    <span className="px-2 py-0.5 rounded bg-indigo-950/80 border border-indigo-800 text-indigo-200">
                      {p.content_pillar}
                    </span>
                    <span className="text-emerald-300 font-semibold">Fit {p.estimated_fit_score}%</span>
                  </div>
                  <h3 className="text-sm font-semibold text-white">{p.title}</h3>
                  <p className="text-xs text-amber-200/90 italic">&ldquo;{p.hook_opening}&rdquo;</p>
                  <p className="text-[11px] text-slate-400">{p.rationale}</p>
                </div>
                <div>
                  {p.created_project_id ? (
                    <Link
                      to={`/projects/${p.created_project_id}/script`}
                      className="inline-block w-full text-center px-3 py-1.5 rounded-lg border border-emerald-700 bg-emerald-950/50 text-xs font-medium text-emerald-200"
                    >
                      Mở Dự Án Đã Tạo ({p.created_project_id})
                    </Link>
                  ) : (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleSpawnProject(p.id)}
                      className="w-full px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-semibold text-white"
                    >
                      1-Click Tạo Dự Án
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        ) : null}
      </section>

      {/* Pipeline Hub Filter & Cards */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300">
            Danh sách Dự án ({visibleProjects.length})
          </h2>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              aria-label="Lọc dự án theo kênh"
              value={filterChannelId}
              onChange={(e) => setFilterChannelId(e.target.value)}
              className="rounded-lg bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-white"
            >
              <option value="">Tất cả kênh</option>
              {channels.map((ch) => (
                <option key={ch.id} value={ch.id}>
                  {ch.name}
                </option>
              ))}
            </select>
            <select
              aria-label="Lọc dự án theo trạng thái"
              value={filterStatus}
              onChange={(e) => setFilterStatus(e.target.value)}
              className="rounded-lg bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-white"
            >
              <option value="">Tất cả giai đoạn</option>
              <option value="draft">Draft</option>
              <option value="script_review">Script Review (G1)</option>
              <option value="production">Production</option>
              <option value="final_review">Final Review (G2)</option>
              <option value="approved">Approved</option>
              <option value="published">Published (G3)</option>
            </select>
          </div>
        </div>

        {loading ? (
          <p role="status" className="text-sm text-slate-400">
            Đang tải danh mục dự án...
          </p>
        ) : visibleProjects.length === 0 ? (
          <div className="rounded-xl border border-dashed border-slate-800 p-6 text-sm text-slate-400">
            Chưa có dự án nào khớp bộ lọc. Hãy bấm &ldquo;Đề xuất Ý tưởng&rdquo; ở trên hoặc &ldquo;+ Tạo Dự Án Thủ Công&rdquo;.
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {visibleProjects.map((proj) => {
              const action = nextActionRoute(proj);
              const thumbUrl = proj.latest_render_artifact?.thumbnail_url;
              return (
                <div
                  key={proj.id}
                  className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 flex items-start gap-4 justify-between"
                >
                  <div className="space-y-1.5 flex-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2 text-[11px]">
                      <span className="px-2 py-0.5 rounded-full bg-slate-800 text-indigo-300 font-medium">
                        {proj.status}
                      </span>
                      <span className="text-slate-400">
                        {proj.channel_name} · Skill v{proj.skill_version ?? "?"}
                      </span>
                      <span className="text-slate-500">Chi phí: {proj.spent_minor} minor</span>
                    </div>
                    <h3 className="text-sm font-semibold text-white truncate">{proj.topic}</h3>
                    <div className="pt-1 flex items-center gap-2">
                      <Link
                        to={action.to}
                        className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white"
                      >
                        {action.label}
                      </Link>
                      <span className="text-[11px] font-mono text-slate-500">{proj.id}</span>
                    </div>
                  </div>
                  {thumbUrl ? (
                    <img
                      src={museApi.resolveStreamUrl(thumbUrl)}
                      alt={`Thumbnail ${proj.topic}`}
                      className="w-12 h-20 rounded-lg object-cover border border-slate-700 shrink-0"
                    />
                  ) : null}
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
