import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { MuseApiError, museApi } from "../../api/client";
import type { Channel, ChannelSkillRulesV1, ChannelSkillVersion } from "../../api/types";
import { ErrorBanner } from "../../components/Layout";

function splitLines(text: string): string[] {
  return text
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);
}

export function ChannelSkillEditorPage() {
  const { id = "", skillId = "" } = useParams();
  const navigate = useNavigate();

  const [channel, setChannel] = useState<Channel | null>(null);
  const [allVersions, setAllVersions] = useState<ChannelSkillVersion[]>([]);
  const [skill, setSkill] = useState<ChannelSkillVersion | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<MuseApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Editable form state synced from skill.rules
  const [durMin, setDurMin] = useState(30);
  const [durMax, setDurMax] = useState(60);
  const [personaSummary, setPersonaSummary] = useState("");
  const [allowedPillarsText, setAllowedPillarsText] = useState("");
  const [forbiddenTopicsText, setForbiddenTopicsText] = useState("");
  const [maxHookSec, setMaxHookSec] = useState(3);
  const [hookPatternsText, setHookPatternsText] = useState("");
  const [scriptStructureText, setScriptStructureText] = useState("");
  const [voiceStyle, setVoiceStyle] = useState("");
  const [forbiddenPhrasesText, setForbiddenPhrasesText] = useState("");
  const [visualPrefix, setVisualPrefix] = useState("");
  const [requireNumericSource, setRequireNumericSource] = useState(true);

  const hydrateForm = (sv: ChannelSkillVersion) => {
    const r = sv.rules;
    setDurMin(r.target_format.duration_seconds_min);
    setDurMax(r.target_format.duration_seconds_max);
    setPersonaSummary(r.audience_persona.summary);
    setAllowedPillarsText(r.topic_boundaries.allowed_pillars.join("\n"));
    setForbiddenTopicsText(r.topic_boundaries.forbidden_topics.join("\n"));
    setMaxHookSec(r.hook_rules.max_opening_seconds);
    setHookPatternsText(r.hook_rules.preferred_patterns.join("\n"));
    setScriptStructureText(r.script_structure.join("\n"));
    setVoiceStyle(r.voice_and_tone.style);
    setForbiddenPhrasesText(r.voice_and_tone.forbidden_phrases.join("\n"));
    setVisualPrefix(r.visual_rules.style_prompt_prefix);
    setRequireNumericSource(r.claim_and_qa_policy.require_source_for_numeric_claims);
  };

  const loadSkillData = useCallback(async () => {
    if (!id || !skillId) return;
    setLoading(true);
    setError(null);
    try {
      const [ch, listRes, current] = await Promise.all([
        museApi.getChannel(id),
        museApi.listSkillVersions(id),
        museApi.getSkillVersion(skillId),
      ]);
      setChannel(ch);
      setAllVersions(listRes.skill_versions);
      setSkill(current);
      hydrateForm(current);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setLoading(false);
    }
  }, [id, skillId]);

  useEffect(() => {
    void loadSkillData();
  }, [loadSkillData]);

  const buildRulesPayload = (): ChannelSkillRulesV1 => ({
    schema_version: 1,
    language: skill?.rules.language || "vi",
    target_format: {
      aspect_ratio: "9:16",
      duration_seconds_min: Number(durMin),
      duration_seconds_max: Number(durMax),
    },
    audience_persona: {
      summary: personaSummary.trim(),
      basis: skill?.rules.audience_persona.basis || "inferred",
    },
    topic_boundaries: {
      allowed_pillars: splitLines(allowedPillarsText),
      forbidden_topics: splitLines(forbiddenTopicsText),
    },
    hook_rules: {
      max_opening_seconds: Number(maxHookSec),
      preferred_patterns: splitLines(hookPatternsText),
    },
    script_structure: splitLines(scriptStructureText),
    voice_and_tone: {
      style: voiceStyle.trim(),
      forbidden_phrases: splitLines(forbiddenPhrasesText),
    },
    visual_rules: {
      style_prompt_prefix: visualPrefix.trim(),
      subtitle_placement: skill?.rules.visual_rules.subtitle_placement || "safe_center_lower_third",
    },
    claim_and_qa_policy: {
      require_source_for_numeric_claims: requireNumericSource,
      require_human_fact_check: true,
    },
  });

  const handleSaveDraft = async (e: FormEvent) => {
    e.preventDefault();
    if (!skill) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await museApi.patchSkillDraft(skill.id, {
        rules: buildRulesPayload(),
        evidence: skill.evidence,
        expected_etag: skill.etag,
      });
      setSkill(updated);
      setNotice(`Đã lưu bản nháp ChannelSkill v${updated.version}.`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setSaving(false);
    }
  };

  const handleApprove = async () => {
    if (!skill) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const approved = await museApi.approveSkillVersion(skill.id, skill.version);
      setSkill(approved);
      setAllVersions((prev) => prev.map((v) => (v.id === approved.id ? approved : v)));
      setNotice(`Đã phê duyệt khóa cứng ChannelSkill v${approved.version} (Immutable).`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setSaving(false);
    }
  };

  const handleCloneNewDraft = async () => {
    if (!skill || !id) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const cloned = await museApi.createSkillDraft(id, { base_version_id: skill.id });
      navigate(`/channels/${id}/skills/${cloned.id}`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <p role="status" className="text-sm text-slate-400">
        Đang tải phiên bản ChannelSkill...
      </p>
    );
  }

  const isReadOnly = skill?.status !== "draft";
  const previousVersion = skill ? allVersions.find((v) => v.version === skill.version - 1) : undefined;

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
        <span className="text-slate-200">ChannelSkill v{skill?.version}</span>
      </nav>

      <ErrorBanner error={error} onRetry={loadSkillData} />

      {notice ? (
        <div
          role="status"
          className="rounded-lg border border-emerald-700/80 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200"
        >
          {notice}
        </div>
      ) : null}

      {skill ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="flex items-center gap-3">
                <h1 className="text-2xl font-bold text-white">ChannelSkill v{skill.version}</h1>
                <span
                  className={`px-3 py-1 rounded-full text-xs font-semibold uppercase ${
                    skill.status === "approved"
                      ? "bg-emerald-950 text-emerald-300 border border-emerald-700"
                      : "bg-amber-950 text-amber-200 border border-amber-700"
                  }`}
                >
                  {skill.status}
                </span>
              </div>
              <p className="text-xs text-slate-400">
                Bằng chứng gắn kèm: {skill.evidence.observation_ids.length} nhận định Channel DNA ·{" "}
                {skill.evidence.example_ids.length} ví dụ mẫu ({skill.evidence.notes || "không ghi chú"})
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {allVersions.map((ver) => (
                <Link
                  key={ver.id}
                  to={`/channels/${id}/skills/${ver.id}`}
                  className={`px-3 py-1.5 rounded text-xs font-medium border ${
                    ver.id === skill.id
                      ? "bg-indigo-600 border-indigo-500 text-white"
                      : "bg-slate-900 border-slate-700 text-slate-300 hover:bg-slate-800"
                  }`}
                >
                  v{ver.version} ({ver.status})
                </Link>
              ))}
            </div>
          </div>

          {skill.status === "draft" ? (
            <div className="rounded-xl border border-amber-700/70 bg-amber-950/40 p-4 text-sm text-amber-200 flex flex-wrap items-center justify-between gap-3">
              <span>
                <strong>Cảnh báo bản nháp (Draft):</strong> Phiên bản này chưa được dùng để tạo video. Hãy rà soát quy
                tắc bên dưới, bấm Lưu thay đổi (nếu sửa) rồi bấm <strong>Approve ChannelSkill</strong>.
              </span>
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleApprove()}
                className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-sm shrink-0"
              >
                Approve ChannelSkill v{skill.version}
              </button>
            </div>
          ) : (
            <div className="rounded-xl border border-emerald-800/70 bg-emerald-950/30 p-4 text-sm text-emerald-200 flex flex-wrap items-center justify-between gap-3">
              <span>
                Phiên bản <strong>v{skill.version}</strong> đã được phê duyệt lúc{" "}
                {skill.approved_at ? new Date(skill.approved_at).toLocaleString("vi-VN") : "—"} và được khóa bất biến để
                bảo toàn lịch sử các video sử dụng nó.
              </span>
              <button
                type="button"
                disabled={saving}
                onClick={() => void handleCloneNewDraft()}
                className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-medium text-sm shrink-0"
              >
                Tạo bản nháp mới từ v{skill.version}
              </button>
              <Link
                to={`/projects/new?channel_id=${id}`}
                className="px-4 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-sm shrink-0"
              >
                Tạo Dự án Video với Skill này →
              </Link>
            </div>
          )}

          {previousVersion ? (
            <details className="rounded-xl border border-slate-800 bg-slate-900/40 p-4 text-xs text-slate-300">
              <summary className="cursor-pointer font-medium text-indigo-300">
                So sánh nhanh với phiên bản trước (v{previousVersion.version})
              </summary>
              <div className="grid md:grid-cols-2 gap-4 mt-3">
                <div>
                  <p className="font-semibold text-slate-400 mb-1">v{previousVersion.version} (Trước)</p>
                  <pre className="bg-slate-950 p-3 rounded overflow-x-auto max-h-48">
                    {JSON.stringify(previousVersion.rules, null, 2)}
                  </pre>
                </div>
                <div>
                  <p className="font-semibold text-slate-200 mb-1">v{skill.version} (Hiện tại)</p>
                  <pre className="bg-slate-950 p-3 rounded overflow-x-auto max-h-48">
                    {JSON.stringify(skill.rules, null, 2)}
                  </pre>
                </div>
              </div>
            </details>
          ) : null}

          <form onSubmit={(e) => void handleSaveDraft(e)} className="space-y-5">
            <div className="grid gap-5 md:grid-cols-2">
              <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
                <h2 className="text-sm font-semibold text-white">1. Khán giả &amp; Khung Thời lượng Shorts (9:16)</h2>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label htmlFor="sk-dur-min" className="block text-xs text-slate-300 mb-1">
                      Thời lượng tối thiểu (giây)
                    </label>
                    <input
                      id="sk-dur-min"
                      type="number"
                      disabled={isReadOnly}
                      value={durMin}
                      onChange={(e) => setDurMin(Number(e.target.value))}
                      className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white disabled:opacity-60"
                    />
                  </div>
                  <div>
                    <label htmlFor="sk-dur-max" className="block text-xs text-slate-300 mb-1">
                      Thời lượng tối đa (giây)
                    </label>
                    <input
                      id="sk-dur-max"
                      type="number"
                      disabled={isReadOnly}
                      value={durMax}
                      onChange={(e) => setDurMax(Number(e.target.value))}
                      className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white disabled:opacity-60"
                    />
                  </div>
                </div>
                <div>
                  <label htmlFor="sk-persona" className="block text-xs text-slate-300 mb-1">
                    Chân dung khán giả ({skill.rules.audience_persona.basis})
                  </label>
                  <textarea
                    id="sk-persona"
                    rows={3}
                    disabled={isReadOnly}
                    value={personaSummary}
                    onChange={(e) => setPersonaSummary(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-60"
                  />
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
                <h2 className="text-sm font-semibold text-white">2. Ranh giới Chủ đề (Mỗi dòng 1 mục)</h2>
                <div>
                  <label htmlFor="sk-pillars" className="block text-xs text-slate-300 mb-1">
                    Trụ cột nội dung được phép (Allowed Pillars)
                  </label>
                  <textarea
                    id="sk-pillars"
                    rows={3}
                    disabled={isReadOnly}
                    value={allowedPillarsText}
                    onChange={(e) => setAllowedPillarsText(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-60"
                  />
                </div>
                <div>
                  <label htmlFor="sk-forbidden-topics" className="block text-xs text-slate-300 mb-1">
                    Chủ đề cấm tuyệt đối (Forbidden Topics)
                  </label>
                  <textarea
                    id="sk-forbidden-topics"
                    rows={2}
                    disabled={isReadOnly}
                    value={forbiddenTopicsText}
                    onChange={(e) => setForbiddenTopicsText(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-60"
                  />
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
                <h2 className="text-sm font-semibold text-white">3. Công thức Hook &amp; Cấu trúc Kịch bản</h2>
                <div>
                  <label htmlFor="sk-hook-sec" className="block text-xs text-slate-300 mb-1">
                    Giới hạn giây mở đầu Hook
                  </label>
                  <input
                    id="sk-hook-sec"
                    type="number"
                    disabled={isReadOnly}
                    value={maxHookSec}
                    onChange={(e) => setMaxHookSec(Number(e.target.value))}
                    className="w-32 rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white disabled:opacity-60"
                  />
                </div>
                <div>
                  <label htmlFor="sk-hook-patterns" className="block text-xs text-slate-300 mb-1">
                    Các mô-típ Hook ưu tiên (Mỗi dòng 1 mô-típ)
                  </label>
                  <textarea
                    id="sk-hook-patterns"
                    rows={3}
                    disabled={isReadOnly}
                    value={hookPatternsText}
                    onChange={(e) => setHookPatternsText(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-60"
                  />
                </div>
                <div>
                  <label htmlFor="sk-structure" className="block text-xs text-slate-300 mb-1">
                    Thứ tự các phần Kịch bản (Mỗi dòng 1 bước)
                  </label>
                  <textarea
                    id="sk-structure"
                    rows={3}
                    disabled={isReadOnly}
                    value={scriptStructureText}
                    onChange={(e) => setScriptStructureText(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-60"
                  />
                </div>
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
                <h2 className="text-sm font-semibold text-white">4. Giọng điệu, Visual &amp; Chính sách Kiểm chứng</h2>
                <div>
                  <label htmlFor="sk-voice" className="block text-xs text-slate-300 mb-1">
                    Phong cách giọng đọc &amp; Xưng hô
                  </label>
                  <input
                    id="sk-voice"
                    disabled={isReadOnly}
                    value={voiceStyle}
                    onChange={(e) => setVoiceStyle(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-white disabled:opacity-60"
                  />
                </div>
                <div>
                  <label htmlFor="sk-forbidden-phrases" className="block text-xs text-slate-300 mb-1">
                    Cụm từ cấm xuất hiện trong lời bình (Mỗi dòng 1 cụm)
                  </label>
                  <textarea
                    id="sk-forbidden-phrases"
                    rows={2}
                    disabled={isReadOnly}
                    value={forbiddenPhrasesText}
                    onChange={(e) => setForbiddenPhrasesText(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-60"
                  />
                </div>
                <div>
                  <label htmlFor="sk-visual" className="block text-xs text-slate-300 mb-1">
                    Visual Style Prompt Prefix (9:16)
                  </label>
                  <textarea
                    id="sk-visual"
                    rows={2}
                    disabled={isReadOnly}
                    value={visualPrefix}
                    onChange={(e) => setVisualPrefix(e.target.value)}
                    className="w-full rounded border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white disabled:opacity-60"
                  />
                </div>
                <label className="flex items-center gap-2 text-xs text-slate-200 pt-1">
                  <input
                    type="checkbox"
                    disabled={isReadOnly}
                    checked={requireNumericSource}
                    onChange={(e) => setRequireNumericSource(e.target.checked)}
                  />
                  Bắt buộc đính kèm nguồn cho các con số / thống kê trong kịch bản
                </label>
              </div>
            </div>

            {!isReadOnly ? (
              <div className="flex justify-end gap-3">
                <button
                  type="submit"
                  disabled={saving}
                  className="px-5 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-sm font-medium text-white"
                >
                  {saving ? "Đang lưu..." : "Lưu thay đổi Bản nháp"}
                </button>
              </div>
            ) : null}
          </form>
        </>
      ) : null}
    </div>
  );
}
