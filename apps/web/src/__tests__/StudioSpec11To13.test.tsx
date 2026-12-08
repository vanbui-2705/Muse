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

describe("Muse Studio SPEC_11..13 UI Journeys", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("SPEC_11: renders /projects Pipeline Hub with stage actions and AI Topic/Hook Ideation proposals", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJson({ db_ok: true, media_root_ok: true, worker_recent_heartbeat: true, llm_backend: "fake" });
      }
      if (url.endsWith("/channels")) {
        return mockJson({
          channels: [{ id: "ch_hub_1", name: "Kênh Năng Suất VN", platform: "youtube", profile: {}, created_at: "" }],
        });
      }
      if (url.includes("/projects")) {
        return mockJson({
          projects: [
            {
              id: "prj_review_01",
              channel_id: "ch_hub_1",
              channel_name: "Kênh Năng Suất VN",
              skill_version_id: "sk_1",
              skill_version: 1,
              skill_rules: null,
              topic: "Quy tắc hai phút mỗi sáng",
              reference_notes: "",
              status: "final_review",
              current_script_revision_id: "sr_1",
              current_script_revision: null,
              metadata_revision: 1,
              current_metadata: null,
              script_approval: null,
              spent_minor: 5,
              created_at: "2026-12-07T00:00:00Z",
              updated_at: "2026-12-07T00:00:00Z",
            },
          ],
        });
      }
      if (url.includes("/idea-proposals")) {
        return mockJson({
          proposals: [
            {
              id: "idea_01",
              channel_id: "ch_hub_1",
              skill_version_id: "sk_1",
              strategy_version_id: null,
              title: "Sai lầm thầm lặng khi rèn thói quen buổi sáng",
              hook_opening: "Bạn có đang làm điều này ngay khi vừa mở mắt dậy không?",
              content_pillar: "Năng suất cá nhân",
              rationale: "Bám sát trụ cột kênh",
              estimated_fit_score: 91.5,
              created_project_id: null,
              created_at: "2026-12-07T00:00:00Z",
            },
          ],
        });
      }
      return mockJson({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/projects"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText(/Quy tắc hai phút mỗi sáng/i)).toBeInTheDocument();
    expect(await screen.findByText(/Sai lầm thầm lặng khi rèn thói quen buổi sáng/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Duyệt Final \(G2\)/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /1-Click Tạo Dự Án/i })).toBeEnabled();
  });

  it("SPEC_13: renders Operator Notification settings and delivery history on /operations", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJson({ db_ok: true, media_root_ok: true, worker_recent_heartbeat: true, llm_backend: "fake" });
      }
      if (url.endsWith("/operations/usage")) {
        return mockJson({ total_estimated_minor: 0, total_billed_minor: 0, by_provider: [], by_project: [], recent_calls: [] });
      }
      if (url.endsWith("/operations/jobs")) {
        return mockJson({ jobs: [] });
      }
      if (url.endsWith("/operations/backups")) {
        return mockJson({ backups: [] });
      }
      if (url.includes("/operations/audit-events")) {
        return mockJson({ events: [] });
      }
      if (url.endsWith("/operations/notifications/settings")) {
        return mockJson({
          enabled: true,
          channel_type: "telegram",
          telegram_chat_id: "-100999",
          events: ["final_review_ready"],
          secret_configured: true,
          secret_source: "secret_store",
          secret_writable: true,
        });
      }
      if (url.includes("/operations/notifications/deliveries")) {
        return mockJson({
          deliveries: [
            {
              id: "ntf_1",
              event_kind: "final_review_ready",
              channel_type: "telegram",
              status: "sent",
              entity_id: "prj_1",
              summary: "Video 9:16 đã render xong",
              error_message: null,
              created_at: "2026-12-07T00:00:00Z",
            },
          ],
        });
      }
      return mockJson({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/operations"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText(/Đã cấu hình \(secret_store\)/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Gửi Thử Ping/i })).toBeEnabled();
    expect(screen.getByText(/Video 9:16 đã render xong/i)).toBeInTheDocument();
  });

  it("Plug-and-Play Acceptance: renders hot-swappable Runtime Backends & YouTube Client ID controls on /settings", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJson({ db_ok: true, media_root_ok: true, worker_recent_heartbeat: true, llm_backend: "gemini" });
      }
      if (url.endsWith("/settings/providers")) {
        return mockJson({ providers: [] });
      }
      if (url.endsWith("/settings/budgets")) {
        return mockJson({ per_project_minor: 500, per_run_minor: 150, currency: "USD", version: 1, etag: "v1" });
      }
      if (url.endsWith("/settings/runtime-backends")) {
        return mockJson({
          llm_backend: "gemini",
          llm_model: "gemini-2.5-flash",
          image_backend: "gemini",
          tts_backend: "google_cloud_tts",
          tts_voice_name: "vi-VN-Neural2-D",
          youtube_backend: "official",
          youtube_client_id: "mock_yt_client_id_ui_test",
          oauth_redirect_uri: "http://127.0.0.1:8000/api/v1/channels/oauth/callback",
        });
      }
      return mockJson({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/settings"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByLabelText(/Chế độ LLM Backend/i)).toHaveValue("gemini");
    expect(screen.getByLabelText(/Chế độ TTS Backend/i)).toHaveValue("google_cloud_tts");
    expect(screen.getByLabelText(/Chế độ YouTube Backend/i)).toHaveValue("official");
    expect(screen.getByRole("button", { name: /Kích hoạt Chế độ Chạy/i })).toBeEnabled();
  });
});
