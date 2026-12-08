import { useEffect, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";
import { museApi } from "../api/client";
import type { HealthStatus } from "../api/types";

export function Layout() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [healthOffline, setHealthOffline] = useState(false);

  useEffect(() => {
    let active = true;
    const check = async () => {
      try {
        const res = await museApi.getHealth();
        if (active) {
          setHealth(res);
          setHealthOffline(false);
        }
      } catch {
        if (active) setHealthOffline(true);
      }
    };
    void check();
    const timer = window.setInterval(() => void check(), 10000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      <header className="border-b border-slate-800 bg-slate-900/80 backdrop-blur">
        <div className="max-w-6xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-6">
            <Link to="/channels" className="text-lg font-semibold tracking-tight text-white">
              Muse Studio <span className="text-xs font-normal text-indigo-400 ml-1">SPEC 00–14</span>
            </Link>
            <nav aria-label="Điều hướng chính" className="flex flex-wrap items-center gap-1.5 text-sm">
              <NavLink
                to="/channels"
                className={({ isActive }) =>
                  `px-3 py-1.5 rounded-md transition ${
                    isActive ? "bg-indigo-600 text-white" : "text-slate-300 hover:bg-slate-800"
                  }`
                }
              >
                Kênh sở hữu
              </NavLink>
              <NavLink
                to="/projects"
                className={({ isActive }) =>
                  `px-3 py-1.5 rounded-md transition ${
                    isActive ? "bg-indigo-600 text-white" : "text-slate-300 hover:bg-slate-800"
                  }`
                }
              >
                Dự án Video
              </NavLink>
              <NavLink
                to="/smart-edit"
                className={({ isActive }) =>
                  `px-3 py-1.5 rounded-md transition ${
                    isActive ? "bg-indigo-600 text-white" : "text-slate-300 hover:bg-slate-800"
                  }`
                }
              >
                Cắt ghép 0-Token
              </NavLink>
              <NavLink
                to="/research"
                className={({ isActive }) =>
                  `px-3 py-1.5 rounded-md transition ${
                    isActive ? "bg-indigo-600 text-white" : "text-slate-300 hover:bg-slate-800"
                  }`
                }
              >
                P1 Growth Loop
              </NavLink>
              <NavLink
                to="/workflows"
                className={({ isActive }) =>
                  `px-3 py-1.5 rounded-md transition ${
                    isActive ? "bg-indigo-600 text-white" : "text-slate-300 hover:bg-slate-800"
                  }`
                }
              >
                Workflows &amp; Eval
              </NavLink>
              <NavLink
                to="/assets"
                className={({ isActive }) =>
                  `px-3 py-1.5 rounded-md transition ${
                    isActive ? "bg-indigo-600 text-white" : "text-slate-300 hover:bg-slate-800"
                  }`
                }
              >
                Kho Assets
              </NavLink>
              <NavLink
                to="/operations"
                className={({ isActive }) =>
                  `px-3 py-1.5 rounded-md transition ${
                    isActive ? "bg-indigo-600 text-white" : "text-slate-300 hover:bg-slate-800"
                  }`
                }
              >
                Vận hành &amp; Backup
              </NavLink>
              <NavLink
                to="/settings"
                className={({ isActive }) =>
                  `px-3 py-1.5 rounded-md transition ${
                    isActive ? "bg-indigo-600 text-white" : "text-slate-300 hover:bg-slate-800"
                  }`
                }
              >
                Cấu hình &amp; Ngân sách
              </NavLink>
            </nav>
          </div>

          <div role="status" aria-live="polite" className="text-xs flex items-center gap-2">
            {healthOffline ? (
              <span className="px-2.5 py-1 rounded-full bg-rose-950/80 border border-rose-700 text-rose-200">
                API Offline (:8000)
              </span>
            ) : health ? (
              <>
                <span
                  className={`px-2.5 py-1 rounded-full border ${
                    health.db_ok && health.media_root_ok
                      ? "bg-emerald-950/70 border-emerald-700 text-emerald-200"
                      : "bg-amber-950/70 border-amber-700 text-amber-200"
                  }`}
                >
                  SQLite WAL: {health.db_ok ? "OK" : "Lỗi"} · LLM: {health.llm_backend}
                </span>
              </>
            ) : (
              <span className="text-slate-400">Đang kiểm tra kết nối...</span>
            )}
          </div>
        </div>
      </header>

      <main className="flex-1 max-w-6xl w-full mx-auto px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}

export function ErrorBanner({
  error,
  onRetry,
}: {
  error: { code?: string; message: string; correlationId?: string; retryable?: boolean } | null;
  onRetry?: () => void;
}) {
  if (!error) return null;
  return (
    <div
      role="alert"
      className="mb-4 rounded-lg border border-rose-700/80 bg-rose-950/50 px-4 py-3 text-sm text-rose-100 flex flex-wrap items-center justify-between gap-3"
    >
      <div>
        <p className="font-medium">{error.message}</p>
        <p className="text-xs text-rose-300 mt-0.5">
          Mã lỗi: <code>{error.code || "error"}</code>
          {error.correlationId ? (
            <>
              {" "}
              · Correlation ID: <code>{error.correlationId}</code>
            </>
          ) : null}
        </p>
      </div>
      {error.retryable && onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="px-3 py-1.5 rounded bg-rose-800 hover:bg-rose-700 text-xs font-medium text-white"
        >
          Thử lại
        </button>
      ) : null}
    </div>
  );
}
