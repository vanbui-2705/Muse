import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";

function mockJsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Muse Studio SPEC_01 UI Journeys", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("clears write-only secret input immediately after saving on /settings", async () => {
    const secretMarker = "LLM|777|ui_write_only_secret";
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJsonResponse({
          db_ok: true,
          media_root_ok: true,
          worker_recent_heartbeat: true,
          llm_backend: "fake",
        });
      }
      if (url.endsWith("/settings/providers") && (!init?.method || init.method === "GET")) {
        return mockJsonResponse({
          providers: [
            {
              provider: "meta",
              configured: false,
              source: "none",
              writable: true,
              models: ["muse-spark-1.3"],
              verification_status: "unverified",
              last_verified_at: null,
            },
          ],
        });
      }
      if (url.endsWith("/settings/budgets")) {
        return mockJsonResponse({
          per_project_minor: 500,
          per_run_minor: 150,
          currency: "USD",
          version: 1,
          etag: "budgets-v1",
        });
      }
      if (url.endsWith("/settings/providers/meta/credentials") && init?.method === "PUT") {
        return mockJsonResponse({
          provider: "meta",
          configured: true,
          source: "secret_store",
          writable: true,
          models: ["muse-spark-1.3"],
          verification_status: "unverified",
          last_verified_at: null,
        });
      }
      return mockJsonResponse({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/settings"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    const secretInput = (await screen.findByLabelText("API Key cho meta")) as HTMLInputElement;
    fireEvent.change(secretInput, { target: { value: secretMarker } });
    expect(secretInput.value).toBe(secretMarker);

    fireEvent.click(screen.getByRole("button", { name: "Lưu Secret" }));

    await waitFor(() => {
      expect(secretInput.value).toBe("");
    });
    expect(screen.getByText("Đã cấu hình")).toBeInTheDocument();
    expect(document.body.innerHTML).not.toContain(secretMarker);
    expect(fetchMock).toHaveBeenCalled();
  });

  it("renders Observed vs Inferred columns distinctly and locks Approved ChannelSkill read-only", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJsonResponse({
          db_ok: true,
          media_root_ok: true,
          worker_recent_heartbeat: true,
          llm_backend: "fake",
        });
      }
      if (url.endsWith("/channels/ch_1")) {
        return mockJsonResponse({
          id: "ch_1",
          name: "Kênh Tài Chính A",
          platform: "youtube",
          external_channel_id: null,
          status: "local",
          profile: { niche: "tài chính", language: "vi", goals: "", target_audience_hint: "" },
          examples_count: 2,
          latest_approved_skill: { id: "sk_1", version: 1, status: "approved" },
          latest_skill: { id: "sk_1", version: 1, status: "approved" },
          created_at: "2026-12-06T00:00:00Z",
        });
      }
      if (url.includes("/channels/ch_1/observations")) {
        return mockJsonResponse({
          observations: [],
          observed: [
            {
              id: "obs_1",
              channel_id: "ch_1",
              run_id: "run_1",
              example_id: "ex_1",
              field: "hook_structure",
              kind: "observed",
              confidence: "high",
              value: {
                field: "hook_structure",
                summary: "2/2 ví dụ dùng câu hỏi thực tế đầu video",
                supporting_example_ids: ["ex_1", "ex_2"],
              },
              created_at: "2026-12-06T00:00:00Z",
            },
          ],
          inferred: [
            {
              id: "obs_2",
              channel_id: "ch_1",
              run_id: "run_1",
              example_id: "ex_1",
              field: "audience_persona",
              kind: "inferred",
              confidence: "medium",
              value: {
                field: "audience_persona",
                summary: "Nhân viên văn phòng mới đi làm",
                supporting_example_ids: ["ex_1"],
                uncertainty_note: "Chưa có dữ liệu Analytics thật",
              },
              created_at: "2026-12-06T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/channels/ch_1/jobs")) {
        return mockJsonResponse({ jobs: [] });
      }
      if (url.endsWith("/channels/ch_1/skill-versions")) {
        return mockJsonResponse({
          skill_versions: [
            {
              id: "sk_1",
              channel_id: "ch_1",
              version: 1,
              status: "approved",
              rules: {
                schema_version: 1,
                language: "vi",
                target_format: { aspect_ratio: "9:16", duration_seconds_min: 30, duration_seconds_max: 60 },
                audience_persona: { summary: "Nhân viên văn phòng", basis: "inferred" },
                topic_boundaries: { allowed_pillars: ["tiết kiệm"], forbidden_topics: [] },
                hook_rules: { max_opening_seconds: 3, preferred_patterns: ["câu hỏi"] },
                script_structure: ["hook", "core_points"],
                voice_and_tone: { style: "mình - bạn", forbidden_phrases: [] },
                visual_rules: {
                  style_prompt_prefix: "clean vertical 9:16",
                  subtitle_placement: "safe_center_lower_third",
                },
                claim_and_qa_policy: { require_source_for_numeric_claims: true, require_human_fact_check: true },
              },
              evidence: { observation_ids: ["obs_1"], example_ids: ["ex_1"], operator_authored: false, notes: "" },
              workflow_meta: {},
              approved_by: "local_operator",
              approved_at: "2026-12-06T01:00:00Z",
              created_at: "2026-12-06T00:00:00Z",
              updated_at: "2026-12-06T01:00:00Z",
              etag: "v1-approved",
            },
          ],
        });
      }
      if (url.endsWith("/skill-versions/sk_1")) {
        return mockJsonResponse({
          id: "sk_1",
          channel_id: "ch_1",
          version: 1,
          status: "approved",
          rules: {
            schema_version: 1,
            language: "vi",
            target_format: { aspect_ratio: "9:16", duration_seconds_min: 30, duration_seconds_max: 60 },
            audience_persona: { summary: "Nhân viên văn phòng", basis: "inferred" },
            topic_boundaries: { allowed_pillars: ["tiết kiệm"], forbidden_topics: [] },
            hook_rules: { max_opening_seconds: 3, preferred_patterns: ["câu hỏi"] },
            script_structure: ["hook", "core_points"],
            voice_and_tone: { style: "mình - bạn", forbidden_phrases: [] },
            visual_rules: {
              style_prompt_prefix: "clean vertical 9:16",
              subtitle_placement: "safe_center_lower_third",
            },
            claim_and_qa_policy: { require_source_for_numeric_claims: true, require_human_fact_check: true },
          },
          evidence: { observation_ids: ["obs_1"], example_ids: ["ex_1"], operator_authored: false, notes: "" },
          workflow_meta: {},
          approved_by: "local_operator",
          approved_at: "2026-12-06T01:00:00Z",
          created_at: "2026-12-06T00:00:00Z",
          updated_at: "2026-12-06T01:00:00Z",
          etag: "v1-approved",
        });
      }
      return mockJsonResponse({}, 404);
    });

    const { unmount } = render(
      <MemoryRouter initialEntries={["/channels/ch_1/analysis"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText("2/2 ví dụ dùng câu hỏi thực tế đầu video")).toBeInTheDocument();
    expect(screen.getByText("inferred · độ tự tin: medium")).toBeInTheDocument();
    expect(screen.getByText("Chưa có dữ liệu Analytics thật")).toBeInTheDocument();
    unmount();

    render(
      <MemoryRouter initialEntries={["/channels/ch_1/skills/sk_1"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByText("Tạo bản nháp mới từ v1")).toBeInTheDocument();
    const voiceInput = screen.getByLabelText("Phong cách giọng đọc & Xưng hô") as HTMLInputElement;
    expect(voiceInput).toBeDisabled();
  });
});
