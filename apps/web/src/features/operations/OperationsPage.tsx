import { type FormEvent, useCallback, useEffect, useState } from "react";
import { MuseApiError, museApi } from "../../api/client";
import type {
  AuditEventRecord,
  BackupRecord,
  BackupVerifyResult,
  HealthStatus,
  JobRecord,
  UsageLedgerSummary,
} from "../../api/types";
import { ErrorBanner } from "../../components/Layout";

function formatBytes(bytes = 0): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export function OperationsPage() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [usage, setUsage] = useState<UsageLedgerSummary | null>(null);
  const [jobs, setJobs] = useState<JobRecord[]>([]);
  const [backups, setBackups] = useState<BackupRecord[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEventRecord[]>([]);
  const [verifyResult, setVerifyResult] = useState<BackupVerifyResult | null>(null);

  const [backupLabel, setBackupLabel] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MuseApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [h, u, jRes, bRes, aRes] = await Promise.all([
        museApi.getHealth(),
        museApi.getOperationsUsage(),
        museApi.listOperationsJobs(),
        museApi.listBackups(),
        museApi.listAuditEvents(50),
      ]);
      setHealth(h);
      setUsage(u);
      setJobs(jRes.jobs);
      setBackups(bRes.backups);
      setAuditEvents(aRes.events);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleCreateBackup = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await museApi.createBackup(backupLabel.trim());
      setBackupLabel("");
      await loadAll();
      setNotice(
        `Đã tạo bản sao lưu nhất quán ${created.backup_id} (${created.media_files_count} tệp media + SQLite Online Backup).`
      );
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyBackup = async (backupId: string) => {
    setBusy(true);
    setError(null);
    try {
      const res = await museApi.verifyBackup(backupId);
      setVerifyResult(res);
      setNotice(
        res.verified
          ? `Xác minh thành công ${backupId}: PRAGMA integrity_check = OK, khớp 100% SHA-256 (${res.verified_files_count} tệp).`
          : `Cảnh báo: Bản sao lưu ${backupId} phát hiện sai lệch (${res.mismatches.join(", ")}).`
      );
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleRunGc = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await museApi.runOperationsGc();
      await loadAll();
      setNotice(
        `Đã dọn ${res.removed_temp_items} tệp tạm mồ côi (bảo vệ ${res.active_leased_jobs_count} job đang giữ lease).`
      );
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  const handleRetryJob = async (jobId: string) => {
    setBusy(true);
    setError(null);
    try {
      await museApi.retryJob(jobId);
      await loadAll();
      setNotice(`Đã xếp hàng chạy lại Job ${jobId}.`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <p role="status" className="text-sm text-slate-400">
        Đang tải Trung tâm Vận hành &amp; Sổ cái Chi phí...
      </p>
    );
  }

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white">Trung tâm Vận hành, Sao lưu &amp; Sổ cái Chi phí (OP-01 · SPEC_06)</h1>
          <p className="text-xs text-slate-400 mt-1">
            SQLite Online Backup + SHA-256 Media Checksum · Lease-Safe Garbage Collection · Sổ cái Provider Usage &amp; Audit Events.
          </p>
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={() => void handleRunGc()}
          className="px-4 py-2 rounded-lg border border-slate-700 hover:bg-slate-800 text-xs font-semibold text-slate-200"
        >
          Dọn Tệp Tạm Mồ Côi (Lease-Safe GC)
        </button>
      </div>

      <ErrorBanner error={error} onRetry={loadAll} />

      {notice ? (
        <div role="status" className="rounded-lg border border-emerald-700/80 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200">
          {notice}
        </div>
      ) : null}

      {/* Telemetry Summary */}
      <div className="grid sm:grid-cols-4 gap-4 text-xs">
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-1">
          <p className="text-slate-400">Dung lượng đĩa trống</p>
          <p className="text-lg font-bold text-emerald-300">{formatBytes(health?.disk_free_bytes)}</p>
          <p className="text-slate-500">Storage đang dùng: {formatBytes(health?.storage_used_bytes)}</p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-1">
          <p className="text-slate-400">Backends kích hoạt</p>
          <p className="font-semibold text-white">
            LLM: <code>{health?.llm_backend}</code> · TTS: <code>{health?.tts_backend || "fake"}</code>
          </p>
          <p className="text-slate-500">
            Img: <code>{health?.image_backend || "fake"}</code> · YT: <code>{health?.youtube_backend || "fake"}</code>
          </p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-1">
          <p className="text-slate-400">Tổng chi phí ước tính (Estimated)</p>
          <p className="text-lg font-bold text-indigo-300">{usage?.total_estimated_minor ?? 0} minor</p>
          <p className="text-slate-500">Thực thu (Billed): {usage?.total_billed_minor ?? 0} minor</p>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-1">
          <p className="text-slate-400">Bản sao lưu nhất quán</p>
          <p className="text-lg font-bold text-white">{backups.length} snapshots</p>
          <p className="text-slate-500">SQLite WAL + Media SHA-256</p>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* 1. Consistent Backup & Restore Verification */}
        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
          <h2 className="text-base font-semibold text-white">1. Sao lưu Nhất quán &amp; Kiểm tra Khôi phục</h2>
          <form onSubmit={(e) => void handleCreateBackup(e)} className="flex gap-2 text-xs">
            <input
              aria-label="Nhãn bản sao lưu"
              value={backupLabel}
              onChange={(e) => setBackupLabel(e.target.value)}
              placeholder="Ghi chú snapshot (ví dụ: Trước khi nâng cấp Skill v2)..."
              className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-white"
            />
            <button
              type="submit"
              disabled={busy}
              className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 font-semibold text-white"
            >
              Tạo Snapshot Backup
            </button>
          </form>

          {verifyResult ? (
            <div className="rounded-lg border border-slate-700 bg-slate-950/80 p-3 text-xs space-y-1">
              <p className={verifyResult.verified ? "text-emerald-300 font-semibold" : "text-rose-300 font-semibold"}>
                Kết quả kiểm tra {verifyResult.backup_id}: {verifyResult.verified ? "HỢP LỆ 100%" : "PHÁT HIỆN LỖI"}
              </p>
              <p className="text-slate-400">
                SQLite Integrity: {String(verifyResult.sqlite_integrity_ok)} · Tệp khớp SHA-256:{" "}
                {verifyResult.verified_files_count}
              </p>
            </div>
          ) : null}

          <div className="space-y-2 max-h-56 overflow-y-auto text-xs">
            {backups.map((b) => (
              <div key={b.backup_id} className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                <div>
                  <p className="font-semibold text-slate-200">
                    <code>{b.backup_id}</code> {b.label ? `— ${b.label}` : ""}
                  </p>
                  <p className="text-slate-400">
                    DB: {formatBytes(b.db_bytes)} · Media: {b.media_files_count} tệp
                  </p>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleVerifyBackup(b.backup_id)}
                  className="px-3 py-1.5 rounded border border-emerald-700 text-emerald-300 hover:bg-emerald-950/60 font-medium"
                >
                  Verify Checksum
                </button>
              </div>
            ))}
          </div>
        </section>

        {/* 2. Usage & Cost Ledger */}
        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
          <h2 className="text-base font-semibold text-white">2. Sổ cái Sử dụng Provider (Usage Ledger)</h2>
          {usage && usage.by_provider.length > 0 ? (
            <div className="space-y-2 text-xs">
              {usage.by_provider.map((row, idx) => (
                <div key={idx} className="flex items-center justify-between rounded border border-slate-800 bg-slate-950/70 px-3 py-2">
                  <span>
                    <strong>{row.provider}</strong> / <code>{row.model}</code> ({row.calls_count} calls · {row.unit})
                  </span>
                  <strong className="text-indigo-300">{row.total_minor} minor</strong>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-slate-400">Chưa phát sinh lời gọi provider nào.</p>
          )}
        </section>

        {/* 3. Global Job Queue & Safe Retry */}
        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
          <h2 className="text-base font-semibold text-white">3. Hàng đợi Job Toàn hệ thống ({jobs.length})</h2>
          <div className="space-y-2 max-h-64 overflow-y-auto text-xs">
            {jobs.map((j) => (
              <div key={j.id} className="flex items-center justify-between rounded border border-slate-800 bg-slate-950/70 p-2.5">
                <div>
                  <p className="text-slate-200">
                    <code>{j.id}</code> · <strong>{j.kind}</strong> ({j.status})
                  </p>
                  {j.error_message ? <p className="text-rose-300">{j.error_message}</p> : null}
                </div>
                {(j.status === "failed" || j.status === "cancelled") ? (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleRetryJob(j.id)}
                    className="px-2.5 py-1 rounded bg-indigo-600 hover:bg-indigo-500 text-white font-medium"
                  >
                    Retry
                  </button>
                ) : null}
              </div>
            ))}
          </div>
        </section>

        {/* 4. Append-only Audit Trail */}
        <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-5 space-y-3">
          <h2 className="text-base font-semibold text-white">4. Nhật ký Kiểm toán Bất biến ({auditEvents.length})</h2>
          <div className="space-y-1.5 max-h-64 overflow-y-auto text-xs">
            {auditEvents.map((ev) => (
              <div key={ev.id} className="rounded border border-slate-800 bg-slate-950/70 px-3 py-2">
                <div className="flex items-center justify-between">
                  <strong className="text-slate-200">{ev.action}</strong>
                  <span className="text-slate-500">{ev.entity_type}:{ev.entity_id}</span>
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
