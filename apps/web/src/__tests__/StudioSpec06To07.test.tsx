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

describe("Muse Studio SPEC_06..07 UI Journeys", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("SPEC_06: renders /operations telemetry, backup snapshot list, usage ledger, and retryable failed jobs", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJson({
          db_ok: true,
          media_root_ok: true,
          worker_recent_heartbeat: true,
          disk_free_bytes: 53687091200,
          storage_used_bytes: 10485760,
          llm_backend: "fake",
          image_backend: "fake",
          tts_backend: "google_cloud_tts",
          youtube_backend: "fake",
        });
      }
      if (url.endsWith("/operations/usage")) {
        return mockJson({
          total_estimated_minor: 18,
          total_billed_minor: 0,
          by_provider: [{ provider: "tts", model: "vi-VN-Neural2-D", unit: "characters", calls_count: 4, total_minor: 4 }],
          by_project: [],
          recent_calls: [],
        });
      }
      if (url.endsWith("/operations/jobs")) {
        return mockJson({
          jobs: [
            {
              id: "job_failed_1",
              run_id: "r_1",
              step_id: "st_1",
              step: "synthesize_assets",
              kind: "manifest_preparation",
              status: "failed",
              progress: 40,
              attempt: 3,
              max_attempts: 3,
              available_at: "2026-12-06T00:00:00Z",
              error_code: "timeout",
              error_message: "Provider timed out",
              output_refs: [],
              workflow_id: "wf-04",
              workflow_version: "1.0.0",
              channel_id: "ch_1",
              created_at: "2026-12-06T00:00:00Z",
              updated_at: "2026-12-06T00:00:00Z",
            },
          ],
        });
      }
      if (url.endsWith("/operations/backups")) {
        return mockJson({
          backups: [
            {
              backup_id: "bkp_test_01",
              label: "Daily Snapshot",
              created_at: "2026-12-06T00:00:00Z",
              db_bytes: 65536,
              media_files_count: 8,
              manifest_sha256: "f".repeat(64),
            },
          ],
        });
      }
      if (url.includes("/operations/audit-events")) {
        return mockJson({
          events: [
            {
              id: "ev_1",
              entity_type: "backup",
              entity_id: "bkp_test_01",
              action: "workspace_backup_created",
              actor_id: "local_operator",
              correlation_id: "corr_1",
              details: {},
              created_at: "2026-12-06T00:00:00Z",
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

    expect(await screen.findByText(/vi-VN-Neural2-D/i)).toBeInTheDocument();
    expect(screen.getAllByText(/bkp_test_01/i).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByRole("button", { name: /Verify Checksum/i })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Retry/i })).toBeEnabled();
  });

  it("SPEC_07: renders dedicated P1 routes (/research, /strategy, /calendar, /analytics, /recommendations)", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return mockJson({ db_ok: true, media_root_ok: true, worker_recent_heartbeat: true, llm_backend: "fake" });
      }
      if (url.endsWith("/channels")) {
        return mockJson({ channels: [] });
      }
      return mockJson({}, 404);
    });

    render(
      <MemoryRouter initialEntries={["/calendar"]}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByRole("link", { name: /Calendar \(\/calendar\)/i })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Analytics \(\/analytics\)/i })).toBeInTheDocument();
  });
});
