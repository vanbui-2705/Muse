import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { MuseApiError, museApi } from "../../api/client";
import type { RenderArtifactRecord, VideoProject } from "../../api/types";
import { ErrorBanner } from "../../components/Layout";
import { ProjectStageNav } from "../../components/ProjectStageNav";

export function FinalReviewPage() {
  const { id = "" } = useParams();

  const [project, setProject] = useState<VideoProject | null>(null);
  const [artifacts, setArtifacts] = useState<RenderArtifactRecord[]>([]);

  const [metaTitle, setMetaTitle] = useState("");
  const [metaDescription, setMetaDescription] = useState("");
  const [metaTagsText, setMetaTagsText] = useState("");

  const [qaConfirmed, setQaConfirmed] = useState(false);
  const [approvalNote, setApprovalNote] = useState("");

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<MuseApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadSnapshot = useCallback(async () => {
    if (!id) return;
    setError(null);
    try {
      const [proj, artRes] = await Promise.all([museApi.getProject(id), museApi.listArtifacts(id)]);
      setProject(proj);
      setArtifacts(artRes.artifacts);
      if (proj.current_metadata) {
        setMetaTitle(proj.current_metadata.metadata.title);
        setMetaDescription(proj.current_metadata.metadata.description);
        setMetaTagsText(proj.current_metadata.metadata.tags.join(", "));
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

  const latestArtifact = artifacts[0] || project?.latest_render_artifact || null;
  const finalAp = project?.final_approval || null;
  const isFinalApproved =
    finalAp?.status === "approved" &&
    latestArtifact &&
    finalAp.render_artifact_id === latestArtifact.id &&
    finalAp.render_hash === latestArtifact.render_hash &&
    finalAp.metadata_revision === project?.metadata_revision;

  const handleSaveMetadata = async (e: FormEvent) => {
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
      setNotice(
        `Đã lưu Metadata Revision #${saved.revision}. Lưu ý: mọi Final Approval trước đó tự động chuyển sang Invalidated để tránh đăng nhầm metadata.`
      );
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setSaving(false);
    }
  };

  const handleFinalDecision = async (decision: "approve" | "reject") => {
    if (!project || !latestArtifact) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const res = await museApi.decideFinalApproval(project.id, {
        render_artifact_id: latestArtifact.id,
        render_hash: latestArtifact.render_hash,
        metadata_revision: project.metadata_revision,
        decision,
        qa_confirmed: qaConfirmed,
        note: approvalNote.trim(),
      });
      await loadSnapshot();
      setNotice(
        res.status === "approved"
          ? "Đã phê duyệt Final Video! Dự án sẵn sàng Xuất gói G2 hoặc Đăng lên YouTube Shorts."
          : "Đã đánh dấu từ chối bản render hiện hành."
      );
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setSaving(false);
    }
  };

  const handleExportZip = async () => {
    if (!project || !latestArtifact) return;
    setSaving(true);
    setError(null);
    try {
      const blob = await museApi.exportPackageBlob(project.id, latestArtifact.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `muse_export_${project.id}.zip`;
      a.click();
      URL.revokeObjectURL(url);
      setNotice("Đã tải xuống gói xuất bản kỹ thuật Gate G2 (.zip gồm video.mp4 + thumbnail.png + metadata.json + provenance.json).");
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <p role="status" className="text-sm text-slate-400">
        Đang tải trình xem video 9:16 và báo cáo QA...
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

      {!latestArtifact ? (
        <div className="rounded-xl border border-dashed border-slate-700 p-6 text-sm text-slate-300 space-y-3">
          <p>Dự án chưa có tệp MP4 nào được render.</p>
          {project ? (
            <Link
              to={`/projects/${project.id}/production`}
              className="inline-block px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-semibold text-white"
            >
              Sang màn hình Production &amp; Render
            </Link>
          ) : null}
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          {/* Left: Vertical 9:16 Video Player */}
          <div className="lg:col-span-5 space-y-3">
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 flex flex-col items-center space-y-3">
              <div className="w-full max-w-[290px] aspect-[9/16] bg-black rounded-xl overflow-hidden border border-slate-700 shadow-xl">
                <video
                  aria-label="Trình xem trước Shorts 9:16"
                  controls
                  preload="metadata"
                  poster={latestArtifact.thumbnail_url ? museApi.resolveStreamUrl(latestArtifact.thumbnail_url) : undefined}
                  src={museApi.resolveStreamUrl(latestArtifact.stream_url)}
                  className="w-full h-full object-contain"
                />
              </div>
              {latestArtifact.thumbnail_url ? (
                <div className="w-full flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs text-slate-300">
                  <span>Cover Thumbnail 9:16 (PNG 1080×1920):</span>
                  <a
                    href={museApi.resolveStreamUrl(latestArtifact.thumbnail_url)}
                    target="_blank"
                    rel="noreferrer"
                    className="text-indigo-400 hover:text-indigo-300 font-medium"
                  >
                    Xem / Tải Thumbnail
                  </a>
                </div>
              ) : null}
              <div className="w-full text-xs text-slate-400 space-y-1">
                <p>
                  Artifact: <code>{latestArtifact.id}</code> · QA:{" "}
                  <strong className={latestArtifact.qa_status === "passed" ? "text-emerald-400" : "text-rose-400"}>
                    {latestArtifact.qa_status.toUpperCase()}
                  </strong>
                </p>
                <p className="break-all">
                  SHA-256 (render_hash): <code>{latestArtifact.render_hash}</code>
                </p>
              </div>
              <button
                type="button"
                disabled={saving || latestArtifact.qa_status !== "passed"}
                onClick={() => void handleExportZip()}
                className="w-full py-2 rounded-lg border border-indigo-600 text-indigo-200 hover:bg-indigo-950/60 disabled:opacity-40 text-xs font-semibold"
              >
                Tải Gói Xuất Bản Gate G2 (.zip: MP4 + Metadata + Provenance)
              </button>
            </div>
          </div>

          {/* Right: 3-Pillar QA + Metadata + Final Approval Gate */}
          <div className="lg:col-span-7 space-y-5">
            {latestArtifact.qa_report ? (
              <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
                <h1 className="text-base font-semibold text-white">Báo cáo Kiểm định 3 Trụ cột (Automated QA Gate)</h1>
                <div className="grid sm:grid-cols-3 gap-3 text-xs">
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 space-y-1">
                    <p className="font-semibold text-indigo-300">1. Kỹ thuật (ffprobe)</p>
                    <p>
                      Khung hình: {latestArtifact.qa_report.technical.width}x{latestArtifact.qa_report.technical.height}
                    </p>
                    <p>
                      Codec: {latestArtifact.qa_report.technical.video_codec} /{" "}
                      {latestArtifact.qa_report.technical.audio_codec}
                    </p>
                    <p>Độ lệch A/V: {latestArtifact.qa_report.technical.drift_ms} ms</p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 space-y-1">
                    <p className="font-semibold text-emerald-300">2. Bản quyền Media</p>
                    <p>
                      Trạng thái:{" "}
                      {latestArtifact.qa_report.rights.all_rights_verified ? "Hợp lệ 100%" : "Thiếu chứng cứ quyền"}
                    </p>
                    <p>Tổng số asset kiểm tra: {latestArtifact.qa_report.rights.assets.length}</p>
                  </div>
                  <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 space-y-1">
                    <p className="font-semibold text-amber-300">3. Nội dung &amp; Chi phí</p>
                    <p>Claims đã xác minh: {latestArtifact.qa_report.content.verified_claims_count}</p>
                    <p>Claims treo: {latestArtifact.qa_report.content.unverified_claims_count}</p>
                    <p>Chi phí lũy kế: {latestArtifact.qa_report.content.spent_minor} minor</p>
                  </div>
                </div>
              </section>
            ) : null}

            <form
              onSubmit={(e) => void handleSaveMetadata(e)}
              className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3 text-xs"
            >
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-white">
                  Metadata Đăng bài (Revision #{project?.metadata_revision ?? 1})
                </h2>
                <span className="text-slate-400">Tối đa 5 tags theo wf-06</span>
              </div>
              <div>
                <label htmlFor="rv-title" className="block text-slate-300 mb-1">
                  Tiêu đề YouTube Shorts (&lt;= 100 ký tự)
                </label>
                <input
                  id="rv-title"
                  maxLength={100}
                  required
                  value={metaTitle}
                  onChange={(e) => setMetaTitle(e.target.value)}
                  className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
              <div>
                <label htmlFor="rv-desc" className="block text-slate-300 mb-1">
                  Mô tả video
                </label>
                <textarea
                  id="rv-desc"
                  rows={2}
                  value={metaDescription}
                  onChange={(e) => setMetaDescription(e.target.value)}
                  className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-white"
                />
              </div>
              <div>
                <label htmlFor="rv-tags" className="block text-slate-300 mb-1">
                  Tags (phân cách bằng dấu phẩy)
                </label>
                <input
                  id="rv-tags"
                  value={metaTagsText}
                  onChange={(e) => setMetaTagsText(e.target.value)}
                  className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-white"
                />
              </div>
              <button
                type="submit"
                disabled={saving}
                className="px-4 py-2 rounded-lg border border-slate-700 hover:bg-slate-800 text-white font-medium"
              >
                Lưu Metadata Revision Mới (Sẽ hủy Final Approval cũ nếu có)
              </button>
            </form>

            <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-base font-semibold text-white">Cổng Phê Duyệt Cuối (Final Human Approval)</h2>
                {isFinalApproved ? (
                  <span className="px-2.5 py-0.5 rounded-full bg-emerald-950 border border-emerald-700 text-emerald-300 font-semibold">
                    Đã khóa Final Approval (Khớp SHA-256 &amp; Metadata Rev #{project?.metadata_revision})
                  </span>
                ) : finalAp?.status === "invalidated" ? (
                  <span className="px-2.5 py-0.5 rounded-full bg-amber-950 border border-amber-700 text-amber-200 font-semibold">
                    Final Approval Bị Vô Hiệu (Invalidated — cần duyệt lại)
                  </span>
                ) : null}
              </div>

              <label className="flex items-start gap-2 text-slate-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={qaConfirmed}
                  onChange={(e) => setQaConfirmed(e.target.checked)}
                  className="mt-0.5"
                />
                <span>
                  Tôi đã xem trực tiếp video 9:16, kiểm tra phụ đề không tràn lề UI Shorts, âm thanh khớp khẩu hình/nhịp
                  đọc và đồng ý khóa chính xác <code>render_hash</code> + <code>Metadata Rev #{project?.metadata_revision}</code>.
                </span>
              </label>

              <input
                aria-label="Ghi chú duyệt video cuối"
                value={approvalNote}
                onChange={(e) => setApprovalNote(e.target.value)}
                placeholder="Ghi chú kiểm toán phê duyệt cuối (tùy chọn)..."
                className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-white"
              />

              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={saving || !qaConfirmed || latestArtifact.qa_status !== "passed" || Boolean(isFinalApproved)}
                  onClick={() => void handleFinalDecision("approve")}
                  className="flex-1 py-2.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-sm font-semibold text-white"
                >
                  {isFinalApproved ? "Đã Phê Duyệt Final Video" : "Approve Final Video"}
                </button>
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => void handleFinalDecision("reject")}
                  className="px-4 py-2.5 rounded-lg border border-rose-800 text-rose-300 hover:bg-rose-950 font-medium"
                >
                  Từ chối Render
                </button>
              </div>

              {isFinalApproved && project ? (
                <Link
                  to={`/projects/${project.id}/publish`}
                  className="block text-center py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-semibold"
                >
                  Tiếp tục sang Cổng Đăng YouTube Chính Thức (SPEC_04) →
                </Link>
              ) : null}
            </section>
          </div>
        </div>
      )}
    </div>
  );
}
