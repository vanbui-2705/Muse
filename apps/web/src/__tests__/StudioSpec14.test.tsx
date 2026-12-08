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

describe("Muse Studio SPEC_14 Zero-Token Smart Clipper & B-Roll Remix UI", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("SPEC_14: renders /smart-edit 0-Token SRT highlight scanner and layout reframe controls", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJson({ db_ok: true, media_root_ok: true, worker_recent_heartbeat: true, llm_backend: "fake" });
      }
      if (url.endsWith("/projects")) {
        return mockJson({
          projects: [
            {
              id: "prj_clip_1",
              channel_id: "ch_1",
              channel_name: "Kênh Podcast VN",
              skill_version_id: "sk_1",
              skill_version: 1,
              skill_rules: null,
              topic: "Cắt Podcast Năng Suất",
              reference_notes: "",
              status: "draft",
              current_script_revision_id: null,
              current_script_revision: null,
              metadata_revision: 1,
              current_metadata: null,
              script_approval: null,
              spent_minor: 0,
              created_at: "2026-12-08T00:00:00Z",
              updated_at: "2026-12-08T00:00:00Z",
            },
          ],
        });
      }
      if (url.includes("/projects/prj_clip_1/assets")) {
        return mockJson({
          assets: [
            {
              id: "ast_vid_16x9",
              project_id: "prj_clip_1",
              kind: "video",
              relative_path: "assets/prj_clip_1/raw.mp4",
              sha256: "a".repeat(64),
              size_bytes: 512000,
              mime: "video/mp4",
              rights_basis: "owned_channel_original",
              provenance: {},
              created_at: "2026-12-08T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/smart-edit/highlight-scan")) {
        return mockJson({
          ai_tokens_used: 0,
          total_cues_parsed: 6,
          highlights: [
            {
              start_ms: 20000,
              end_ms: 42000,
              duration_seconds: 22.0,
              hook_preview: "Tại sao 80% người mới xây kênh bỏ cuộc?",
              transcript_excerpt: "Tại sao 80% người mới xây kênh bỏ cuộc? Bí quyết nằm ở đây.",
              score: 93.5,
              reasons: ["Mở đầu bằng câu hỏi kích thích tò mò"],
            },
          ],
          cues: [],
        });
      }
      return mockJson({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/smart-edit"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText(/0 AI Token \(\$0\.00\)/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Quét Đoạn Hay Nhất \(0 Token\)/i }));

    expect(await screen.findByText(/Điểm Hook: 93\.5/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Render Smart Short \(0 AI Token\)/i })).toBeEnabled();
  });
});
