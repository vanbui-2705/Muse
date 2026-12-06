import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";

function mockJson(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Muse Studio SPEC_02 UI Journeys", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("blocks /projects/new when channel has only draft skills (no approved skill)", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJson({ db_ok: true, media_root_ok: true, worker_recent_heartbeat: true, llm_backend: "fake" });
      }
      if (url.endsWith("/channels")) {
        return mockJson({
          channels: [
            {
              id: "ch_1",
              name: "Kênh Chưa Duyệt Skill",
              platform: "youtube",
              external_channel_id: null,
              status: "local",
              profile: { niche: "tài chính", language: "vi", goals: "", target_audience_hint: "" },
              examples_count: 1,
              latest_approved_skill: null,
              latest_skill: { id: "sk_draft", version: 1, status: "draft" },
              created_at: "2026-12-06T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/projects")) {
        return mockJson({ projects: [] });
      }
      if (url.endsWith("/settings/budgets")) {
        return mockJson({ per_project_minor: 500, per_run_minor: 150, currency: "USD", version: 1, etag: "budgets-v1" });
      }
      if (url.endsWith("/channels/ch_1/skill-versions")) {
        return mockJson({
          skill_versions: [
            {
              id: "sk_draft",
              channel_id: "ch_1",
              version: 1,
              status: "draft",
              rules: {},
              evidence: {},
              workflow_meta: {},
              approved_by: null,
              approved_at: null,
              created_at: "2026-12-06T00:00:00Z",
              updated_at: "2026-12-06T00:00:00Z",
              etag: "v1",
            },
          ],
        });
      }
      return mockJson({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/projects/new"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText(/chưa có phiên bản/i)).toBeInTheDocument();
    const submitBtn = screen.getByRole("button", { name: /Khởi tạo Dự án/i });
    expect(submitBtn).toBeDisabled();
  });

  it("disables Approve button when claims lack source_ref and shows 409 conflict banner on stale save", async () => {
    const sampleRevision = {
      id: "srev_1",
      project_id: "pr_1",
      revision: 1,
      etag: "srev-1",
      script: {
        schema_version: 1 as const,
        hook_text: "Vì sao 80% ngân sách bị hụt?",
        estimated_total_duration_seconds: 35,
        scenes: [
          {
            sequence: 1,
            section: "hook",
            narration_text: "Vì sao 80% ngân sách bị hụt?",
            on_screen_caption_hint: "Hụt ngân sách",
            estimated_seconds: 5,
          },
        ],
      },
      storyboard: [{ sequence: 1, visual_intent: "Ví tiền trên bàn dọc 9:16", asset_mode: "generate_image" as const }],
      claims: [
        {
          claim_id: "cl_1",
          scene_sequence: 1,
          statement: "80% ngân sách bị hụt",
          requires_source: true,
          source_ref: null,
          operator_verified: false,
          verification_note: "Thiếu nguồn",
        },
      ],
      rubric: { weighted_score: 8.5, passed: true },
      workflow_meta: {},
      created_at: "2026-12-06T00:00:00Z",
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJson({ db_ok: true, media_root_ok: true, worker_recent_heartbeat: true, llm_backend: "fake" });
      }
      if (url.endsWith("/projects/pr_1")) {
        return mockJson({
          id: "pr_1",
          channel_id: "ch_1",
          channel_name: "Kênh A",
          skill_version_id: "sk_1",
          skill_version: 1,
          skill_rules: null,
          topic: "Ngân sách cá nhân",
          reference_notes: "",
          status: "script_review",
          current_script_revision_id: "srev_1",
          current_script_revision: sampleRevision,
          metadata_revision: 1,
          current_metadata: {
            id: "mrev_1",
            revision: 1,
            metadata: { title: "Ngân sách", description: "#Shorts", tags: ["Shorts"] },
            sha256: "abc",
            etag: "mrev-1",
            created_at: "2026-12-06T00:00:00Z",
          },
          script_approval: {
            approval_id: "ap_old",
            script_revision_id: "srev_0",
            status: "invalidated",
            note: "",
            actor_id: "local_operator",
            decided_at: "2026-12-06T00:00:00Z",
          },
          spent_minor: 1,
          created_at: "2026-12-06T00:00:00Z",
          updated_at: "2026-12-06T00:00:00Z",
        });
      }
      if (url.endsWith("/projects/pr_1/script-revisions") && (!init?.method || init.method === "GET")) {
        return mockJson({ script_revisions: [sampleRevision] });
      }
      if (url.endsWith("/projects/pr_1/script-revisions") && init?.method === "POST") {
        return mockJson(
          {
            error: {
              code: "revision_conflict",
              message: "Script revision conflict on server",
              correlation_id: "corr_conflict",
              retryable: false,
            },
          },
          409
        );
      }
      if (url.endsWith("/projects/pr_1/jobs")) {
        return mockJson({ jobs: [] });
      }
      return mockJson({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/projects/pr_1/script"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText(/Approval Invalidated/i)).toBeInTheDocument();
    const approveBtn = screen.getByRole("button", { name: /Approve Script Revision #1/i });
    expect(approveBtn).toBeDisabled();

    // Trigger save -> receives 409 revision_conflict -> displays conflict reload banner
    fireEvent.click(screen.getByRole("button", { name: /Lưu thành Revision #2/i }));
    await waitFor(() => {
      expect(screen.getByText(/Phát hiện xung đột phiên bản/i)).toBeInTheDocument();
    });
  });
});
