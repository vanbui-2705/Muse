import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { MuseApiError, museApi } from "../../api/client";
import type { BudgetSettings, Channel, ChannelSkillVersion, VideoProject } from "../../api/types";
import { ErrorBanner } from "../../components/Layout";

export function NewProjectPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const preselectedChannelId = searchParams.get("channel_id") || "";

  const [channels, setChannels] = useState<Channel[]>([]);
  const [projects, setProjects] = useState<VideoProject[]>([]);
  const [budgets, setBudgets] = useState<BudgetSettings | null>(null);
  const [approvedSkills, setApprovedSkills] = useState<ChannelSkillVersion[]>([]);

  const [selectedChannelId, setSelectedChannelId] = useState<string>(preselectedChannelId);
  const [selectedSkillId, setSelectedSkillId] = useState<string>("");
  const [topic, setTopic] = useState<string>("");
  const [referenceNotes, setReferenceNotes] = useState<string>("");

  const [loading, setLoading] = useState(true);
  const [loadingSkills, setLoadingSkills] = useState(false);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<MuseApiError | null>(null);

  const loadInitial = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [chRes, prRes, budRes] = await Promise.all([
        museApi.listChannels(),
        museApi.listProjects(),
        museApi.getBudgets(),
      ]);
      setChannels(chRes.channels);
      setProjects(prRes.projects);
      setBudgets(budRes);
      if (!selectedChannelId && chRes.channels.length > 0) {
        setSelectedChannelId(preselectedChannelId || chRes.channels[0].id);
      }
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setLoading(false);
    }
  }, [preselectedChannelId, selectedChannelId]);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  useEffect(() => {
    if (!selectedChannelId) {
      setApprovedSkills([]);
      setSelectedSkillId("");
      return;
    }
    let active = true;
    setLoadingSkills(true);
    museApi
      .listSkillVersions(selectedChannelId)
      .then((res) => {
        if (!active) return;
        const onlyApproved = res.skill_versions.filter((sv) => sv.status === "approved");
        setApprovedSkills(onlyApproved);
        setSelectedSkillId(onlyApproved[0]?.id || "");
      })
      .catch((err) => {
        if (active) setError(err as MuseApiError);
      })
      .finally(() => {
        if (active) setLoadingSkills(false);
      });

    return () => {
      active = false;
    };
  }, [selectedChannelId]);

  const selectedSkill = approvedSkills.find((s) => s.id === selectedSkillId) || null;

  const handleCreateProject = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedChannelId || !selectedSkillId || !topic.trim()) return;
    setCreating(true);
    setError(null);
    try {
      const created = await museApi.createProject({
        channel_id: selectedChannelId,
        skill_version_id: selectedSkillId,
        topic: topic.trim(),
        reference_notes: referenceNotes.trim(),
      });
      navigate(`/projects/${created.id}/script`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-bold text-white">Dự án Video &amp; Khởi tạo Kịch bản (SPEC_02)</h1>
        <p className="text-sm text-slate-400 mt-1">
          Mỗi dự án khóa cứng một phiên bản <code>ChannelSkill</code> đã duyệt và bắt buộc đi qua cổng{" "}
          <strong>Script Approval</strong> trước khi sản xuất hình ảnh/âm thanh tốn phí.
        </p>
      </div>

      <ErrorBanner error={error} onRetry={loadInitial} />

      {loading ? (
        <p role="status" className="text-sm text-slate-400">
          Đang tải danh sách kênh và dự án...
        </p>
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          <section
            aria-labelledby="new-project-heading"
            className="lg:col-span-6 rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4"
          >
            <h2 id="new-project-heading" className="text-lg font-semibold text-white">
              Tạo Dự án Video Mới
            </h2>

            {channels.length === 0 ? (
              <div className="rounded-lg border border-amber-700/70 bg-amber-950/40 p-4 text-sm text-amber-200">
                Chưa có kênh sở hữu nào. Hãy{" "}
                <Link to="/channels" className="underline font-semibold">
                  thiết lập Kênh A và duyệt ChannelSkill
                </Link>{" "}
                trước.
              </div>
            ) : (
              <form onSubmit={(e) => void handleCreateProject(e)} className="space-y-4">
                <div>
                  <label htmlFor="proj-channel" className="block text-xs font-medium text-slate-300 mb-1">
                    Chọn Kênh Sở hữu *
                  </label>
                  <select
                    id="proj-channel"
                    value={selectedChannelId}
                    onChange={(e) => setSelectedChannelId(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  >
                    {channels.map((ch) => (
                      <option key={ch.id} value={ch.id}>
                        {ch.name} ({ch.profile.language})
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label htmlFor="proj-skill" className="block text-xs font-medium text-slate-300 mb-1">
                    Phiên bản ChannelSkill đã duyệt (Khóa bất biến) *
                  </label>
                  {loadingSkills ? (
                    <p className="text-xs text-slate-400">Đang kiểm tra các phiên bản ChannelSkill...</p>
                  ) : approvedSkills.length === 0 ? (
                    <div className="rounded-lg border border-amber-700/70 bg-amber-950/40 p-3 text-xs text-amber-200">
                      Kênh này chưa có phiên bản <code>ChannelSkill</code> nào ở trạng thái <strong>approved</strong>{" "}
                      (Blocked).{" "}
                      <Link to={`/channels/${selectedChannelId}/analysis`} className="underline font-medium">
                        Mở trang phân tích &amp; duyệt Skill tại đây
                      </Link>
                      .
                    </div>
                  ) : (
                    <select
                      id="proj-skill"
                      value={selectedSkillId}
                      onChange={(e) => setSelectedSkillId(e.target.value)}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                    >
                      {approvedSkills.map((sk) => (
                        <option key={sk.id} value={sk.id}>
                          ChannelSkill v{sk.version} (Approved)
                        </option>
                      ))}
                    </select>
                  )}
                </div>

                {selectedSkill ? (
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs text-slate-300 space-y-1">
                    <p className="font-medium text-indigo-300">
                      Tóm tắt quy tắc ChannelSkill v{selectedSkill.version} sẽ áp dụng:
                    </p>
                    <p>
                      • Thời lượng Shorts: {selectedSkill.rules.target_format.duration_seconds_min}–
                      {selectedSkill.rules.target_format.duration_seconds_max}s · Hook tối đa{" "}
                      {selectedSkill.rules.hook_rules.max_opening_seconds}s
                    </p>
                    <p>• Giọng điệu: {selectedSkill.rules.voice_and_tone.style}</p>
                    {selectedSkill.rules.topic_boundaries.forbidden_topics.length > 0 ? (
                      <p className="text-rose-300">
                        • Chủ đề cấm: {selectedSkill.rules.topic_boundaries.forbidden_topics.join(", ")}
                      </p>
                    ) : null}
                  </div>
                ) : null}

                <div>
                  <label htmlFor="proj-topic" className="block text-xs font-medium text-slate-300 mb-1">
                    Chủ đề Video (Topic) *
                  </label>
                  <input
                    id="proj-topic"
                    required
                    maxLength={500}
                    value={topic}
                    onChange={(e) => setTopic(e.target.value)}
                    placeholder="Ví dụ: 3 thói quen giúp kiểm soát chi tiêu cuối tháng"
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                </div>

                <div>
                  <label htmlFor="proj-notes" className="block text-xs font-medium text-slate-300 mb-1">
                    Ghi chú / Đường dẫn Nguồn tham khảo (dùng cho các con số thống kê)
                  </label>
                  <textarea
                    id="proj-notes"
                    rows={3}
                    value={referenceNotes}
                    onChange={(e) => setReferenceNotes(e.target.value)}
                    placeholder="Dán link nguồn hoặc ghi chú dữ kiện thật để gắn vào bảng Claims..."
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                </div>

                <div className="flex items-center justify-between text-xs text-slate-400">
                  <span>
                    Ước tính chi phí bước viết Script (wf-03): ~1–2 minor units ({budgets?.currency || "USD"} · Trần dự
                    án: {budgets?.per_project_minor ?? "—"})
                  </span>
                </div>

                <button
                  type="submit"
                  disabled={creating || !selectedSkillId || !topic.trim()}
                  className="w-full py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-sm font-semibold text-white"
                >
                  {creating ? "Đang khởi tạo..." : "Khởi tạo Dự án & Mở Trình Soạn Script"}
                </button>
              </form>
            )}
          </section>

          <section aria-labelledby="existing-projects-heading" className="lg:col-span-6 space-y-3">
            <h2 id="existing-projects-heading" className="text-lg font-semibold text-white">
              Các Dự án Gần đây ({projects.length})
            </h2>
            {projects.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-700 p-6 text-sm text-slate-400">
                Chưa có dự án video nào. Sau khi tạo ở cột bên trái, dự án sẽ hiển thị tại đây kèm trạng thái duyệt
                Script và chi phí lũy kế.
              </div>
            ) : (
              <div className="space-y-3">
                {projects.map((pr) => (
                  <article
                    key={pr.id}
                    className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 flex flex-wrap items-center justify-between gap-3"
                  >
                    <div className="space-y-1">
                      <Link
                        to={`/projects/${pr.id}/script`}
                        className="text-sm font-semibold text-white hover:underline block"
                      >
                        {pr.topic}
                      </Link>
                      <p className="text-xs text-slate-400">
                        Kênh: {pr.channel_name} · Khóa cứng <code>ChannelSkill v{pr.skill_version ?? "?"}</code> · Chi
                        phí: {pr.spent_minor} minor units
                      </p>
                      <div className="flex flex-wrap items-center gap-2 text-xs pt-0.5">
                        <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-200">status: {pr.status}</span>
                        {pr.script_approval ? (
                          <span
                            className={`px-2 py-0.5 rounded font-medium ${
                              pr.script_approval.status === "approved"
                                ? "bg-emerald-950 text-emerald-300 border border-emerald-700"
                                : pr.script_approval.status === "invalidated"
                                  ? "bg-amber-950 text-amber-200 border border-amber-700"
                                  : "bg-rose-950 text-rose-200 border border-rose-700"
                            }`}
                          >
                            script approval: {pr.script_approval.status}
                          </span>
                        ) : (
                          <span className="text-slate-500">Chưa duyệt script</span>
                        )}
                      </div>
                    </div>
                    <Link
                      to={`/projects/${pr.id}/script`}
                      className="px-3 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white shrink-0"
                    >
                      Mở Script
                    </Link>
                  </article>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
