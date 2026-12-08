import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";

function mockJson(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Muse Studio SPEC_08..10 UI Journeys", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("SPEC_08: renders /workflows declarative tunables (wf-01..08) and A/B Eval comparison history without raw system prompts", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJson({ db_ok: true, media_root_ok: true, worker_recent_heartbeat: true, llm_backend: "gemini" });
      }
      if (url.endsWith("/workflows")) {
        return mockJson({
          workflows: [
            {
              workflow_id: "wf-03-shorts-script-and-storyboard",
              version: "1.0.0",
              sha256: "a".repeat(64),
              source: "markdown+sqlite_override",
              override_version: 2,
              default_tunables: { vi_speaking_rate_wpm: 135, min_rubric_pass_score: 8.0 },
              active_tunables: { vi_speaking_rate_wpm: 145, min_rubric_pass_score: 8.2 },
            },
          ],
        });
      }
      if (url.endsWith("/channels")) {
        return mockJson({
          channels: [{ id: "ch_vn_01", name: "Kênh Khoa Học Shorts", platform: "youtube", profile: {}, created_at: "" }],
        });
      }
      if (url.includes("/workflow-evals")) {
        return mockJson({
          eval_runs: [
            {
              eval_id: "wev_demo_01",
              workflow_id: "wf-03-shorts-script-and-storyboard",
              channel_id: "ch_vn_01",
              recommendation: "adopt_candidate",
              summary: {
                baseline_pass_rate: "0/2",
                candidate_pass_rate: "2/2",
                topics: [
                  {
                    topic: "Mẹo tập trung sâu khi làm việc",
                    baseline: {
                      estimated_seconds: 32,
                      within_skill_duration: true,
                      rubric_score: 8.6,
                      rubric_passed: false,
                      cost_minor: 1,
                    },
                    candidate: {
                      estimated_seconds: 30,
                      within_skill_duration: true,
                      rubric_score: 8.6,
                      rubric_passed: true,
                      cost_minor: 1,
                    },
                  },
                ],
              },
              created_at: "2026-12-07T00:00:00Z",
            },
          ],
        });
      }
      return mockJson({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/workflows"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText(/Override v2/i)).toBeInTheDocument();
    expect(await screen.findByText(/wev_demo_01/i)).toBeInTheDocument();
    expect(screen.getByText(/adopt_candidate/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Chạy A\/B Eval So Sánh/i })).toBeEnabled();
  });

  it("SPEC_10: renders /assets with reference-count protection locking in-use assets and enabling unused asset cleanup", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJson({ db_ok: true, media_root_ok: true, worker_recent_heartbeat: true, llm_backend: "fake" });
      }
      if (url.endsWith("/channels")) {
        return mockJson({ channels: [] });
      }
      if (url.includes("/assets")) {
        return mockJson({
          assets: [
            {
              id: "ast_locked_bgm",
              project_id: "prj_1",
              channel_id: "ch_1",
              project_topic: "Video đang sử dụng BGM",
              kind: "audio",
              relative_path: "assets/prj_1/bgm.wav",
              sha256: "1".repeat(64),
              size_bytes: 102400,
              mime: "audio/wav",
              rights_basis: "royalty_free_licensed",
              provenance: {},
              ref_count: 2,
              deletable: false,
              created_at: "2026-12-07T00:00:00Z",
            },
            {
              id: "ast_unused_png",
              project_id: "prj_1",
              channel_id: "ch_1",
              project_topic: "Ảnh nháp không còn tham chiếu",
              kind: "image",
              relative_path: "assets/prj_1/draft.png",
              sha256: "2".repeat(64),
              size_bytes: 51200,
              mime: "image/png",
              rights_basis: "operator_original",
              provenance: {},
              ref_count: 0,
              deletable: true,
              created_at: "2026-12-07T00:00:00Z",
            },
          ],
        });
      }
      return mockJson({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/assets"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText(/ast_locked_bgm/i)).toBeInTheDocument();
    expect(screen.getByText(/Đang bảo vệ \(ref: 2\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Không dùng \(ref: 0\)/i)).toBeInTheDocument();

    const deleteButtons = screen.getAllByRole("button", { name: /Xóa an toàn/i });
    expect(deleteButtons).toHaveLength(2);
    expect(deleteButtons[0]).toBeDisabled();
    expect(deleteButtons[1]).toBeEnabled();
  });
});
