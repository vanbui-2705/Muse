import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";

function mockJson(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Muse Studio SPEC_03..05 UI Journeys", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("SPEC_03: displays 9:16 QA report and requires human QA checkbox before enabling Approve Final Video", async () => {
    const artifact = {
      id: "art_1",
      project_id: "pr_3",
      manifest_id: "mf_1",
      asset_id: "ast_1",
      render_hash: "a".repeat(64),
      qa_status: "passed",
      stream_url: "/api/v1/projects/pr_3/artifacts/art_1/stream",
      created_at: "2026-12-06T00:00:00Z",
      qa_report: {
        id: "qar_1",
        status: "passed",
        technical: {
          passed: true,
          width: 1080,
          height: 1920,
          video_codec: "h264",
          audio_codec: "aac",
          expected_duration_ms: 8000,
          actual_duration_ms: 8050,
          drift_ms: 50,
          checks: {},
        },
        rights: { all_rights_verified: true, assets: [{ asset_id: "v1", rights_basis: "ai_generated_muse_image" }] },
        content: { script_approved: true, verified_claims_count: 1, unverified_claims_count: 0, spent_minor: 4 },
        created_at: "2026-12-06T00:00:00Z",
      },
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJson({ db_ok: true, media_root_ok: true, worker_recent_heartbeat: true, llm_backend: "fake" });
      }
      if (url.endsWith("/projects/pr_3")) {
        return mockJson({
          id: "pr_3",
          channel_id: "ch_1",
          channel_name: "Kênh A",
          skill_version_id: "sk_1",
          skill_version: 1,
          skill_rules: null,
          topic: "Mẹo tập trung",
          reference_notes: "",
          status: "final_review",
          current_script_revision_id: "srev_1",
          current_script_revision: null,
          metadata_revision: 1,
          current_metadata: {
            id: "mrev_1",
            revision: 1,
            metadata: { title: "Mẹo tập trung #Shorts", description: "Mô tả", tags: ["Shorts"] },
            sha256: "b".repeat(64),
            etag: "mrev-1",
            created_at: "2026-12-06T00:00:00Z",
          },
          script_approval: null,
          latest_render_artifact: artifact,
          final_approval: null,
          spent_minor: 4,
          created_at: "2026-12-06T00:00:00Z",
          updated_at: "2026-12-06T00:00:00Z",
        });
      }
      if (url.endsWith("/projects/pr_3/artifacts")) {
        return mockJson({ artifacts: [artifact] });
      }
      return mockJson({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/projects/pr_3/review"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText(/1080x1920/i)).toBeInTheDocument();
    const approveBtn = screen.getByRole("button", { name: /Approve Final Video/i });
    expect(approveBtn).toBeDisabled();

    fireEvent.click(screen.getByRole("checkbox"));
    expect(approveBtn).toBeEnabled();
  });

  it("SPEC_04: locks Publish button and displays Reconcile controls when attempt is in publish_unknown state", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJson({ db_ok: true, media_root_ok: true, worker_recent_heartbeat: true, llm_backend: "fake" });
      }
      if (url.endsWith("/projects/pr_4")) {
        return mockJson({
          id: "pr_4",
          channel_id: "ch_1",
          channel_name: "Kênh A",
          skill_version_id: "sk_1",
          skill_version: 1,
          skill_rules: null,
          topic: "Mẹo ghi chú",
          reference_notes: "",
          status: "publish_unknown",
          current_script_revision_id: "srev_1",
          current_script_revision: null,
          metadata_revision: 1,
          current_metadata: null,
          script_approval: null,
          latest_render_artifact: {
            id: "art_1",
            manifest_id: "mf_1",
            asset_id: "ast_1",
            render_hash: "c".repeat(64),
            qa_status: "passed",
            qa_report: null,
            stream_url: "/api/v1/projects/pr_4/artifacts/art_1/stream",
            created_at: "2026-12-06T00:00:00Z",
          },
          final_approval: {
            approval_id: "fapr_1",
            render_artifact_id: "art_1",
            render_hash: "c".repeat(64),
            metadata_revision: 1,
            status: "approved",
            note: "",
            actor_id: "local_operator",
            decided_at: "2026-12-06T00:00:00Z",
          },
          spent_minor: 4,
          created_at: "2026-12-06T00:00:00Z",
          updated_at: "2026-12-06T00:00:00Z",
        });
      }
      if (url.endsWith("/projects/pr_4/publish-attempts")) {
        return mockJson({
          attempts: [
            {
              id: "pub_unk_1",
              approval_id: "fapr_1",
              privacy_status: "private",
              status: "unknown",
              reconciliation_required: true,
              external_id: null,
              remote_url: null,
              error_code: "timeout",
              error_message: "Network timeout while streaming MP4 bytes",
              updated_at: "2026-12-06T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/projects/pr_4/jobs")) {
        return mockJson({ jobs: [] });
      }
      if (url.endsWith("/channels/ch_1")) {
        return mockJson({
          id: "ch_1",
          name: "Kênh A",
          platform: "youtube",
          external_channel_id: "UC_OWNED_A",
          status: "connected",
          profile: { niche: "học tập", language: "vi", goals: "", target_audience_hint: "" },
          examples_count: 1,
          latest_approved_skill: { id: "sk_1", version: 1, status: "approved" },
          latest_skill: { id: "sk_1", version: 1, status: "approved" },
          created_at: "2026-12-06T00:00:00Z",
        });
      }
      return mockJson({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/projects/pr_4/publish"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText(/CẢNH BÁO TRẠNG THÁI MƠ HỒ/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Đang khóa chờ Reconcile/i })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Đối Soát Tự Động & Nối Tiếp Phiên Cũ/i })).toBeEnabled();
  });

  it("SPEC_05: displays missing != 0 explicitly in Analytics and draft-only action in Learning Loop", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJson({ db_ok: true, media_root_ok: true, worker_recent_heartbeat: true, llm_backend: "fake" });
      }
      if (url.endsWith("/channels")) {
        return mockJson({
          channels: [
            {
              id: "ch_5",
              name: "Kênh P1",
              platform: "youtube",
              external_channel_id: null,
              status: "local",
              profile: { niche: "kỹ năng", language: "vi", goals: "", target_audience_hint: "" },
              examples_count: 1,
              latest_approved_skill: { id: "sk_1", version: 1, status: "approved" },
              latest_skill: { id: "sk_1", version: 1, status: "approved" },
              created_at: "2026-12-06T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/channels/ch_5/findings")) return mockJson({ findings: [] });
      if (url.endsWith("/channels/ch_5/strategy-versions")) return mockJson({ strategy_versions: [] });
      if (url.includes("/projects?channel_id=ch_5")) {
        return mockJson({
          projects: [
            {
              id: "pr_5",
              channel_id: "ch_5",
              channel_name: "Kênh P1",
              skill_version_id: "sk_1",
              skill_version: 1,
              skill_rules: null,
              topic: "Bài đo lường 48h",
              reference_notes: "",
              status: "published",
              current_script_revision_id: null,
              current_script_revision: null,
              metadata_revision: 1,
              current_metadata: null,
              script_approval: null,
              spent_minor: 0,
              created_at: "2026-12-06T00:00:00Z",
              updated_at: "2026-12-06T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/projects/pr_5/analytics-snapshots")) {
        return mockJson({
          snapshots: [
            {
              id: "s_1",
              project_id: "pr_5",
              platform: "youtube_shorts",
              external_post_id: "yt_1",
              age_hours: 48,
              metric_name: "impressions_ctr",
              value: null,
              unit: "percent",
              collected_at: "2026-12-06T00:00:00Z",
              source: "manual_import",
              availability: "missing",
              error_code: null,
            },
          ],
          cohort_summary: {},
        });
      }
      if (url.endsWith("/channels/ch_5/recommendations")) {
        return mockJson({
          recommendations: [
            {
              id: "rec_1",
              channel_id: "ch_5",
              confidence: "low",
              status: "draft",
              evidence: {
                cohort_window: "window_24h_72h",
                sample_size_n: 2,
                excluded_immature_posts_under_24h: 1,
                framing: "Giả thuyết thử nghiệm tiếp theo — mẫu nhỏ.",
                metrics_snapshot: {},
              },
              proposed_change: {
                target: "channel_skill_draft",
                summary: "Thử nghiệm tinh chỉnh hook (2s)",
                proposed_skill_rules: {},
              },
              created_skill_draft_id: null,
              created_at: "2026-12-06T00:00:00Z",
            },
          ],
        });
      }
      return mockJson({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/intelligence"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText(/không tính là 0/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Tạo Bản Nháp ChannelSkill Mới/i })).toBeEnabled();
  });
});
