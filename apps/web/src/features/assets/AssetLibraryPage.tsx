import { useCallback, useEffect, useState } from "react";
import { MuseApiError, museApi } from "../../api/client";
import type { Channel, GlobalAssetRecord } from "../../api/types";
import { ErrorBanner } from "../../components/Layout";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function AssetLibraryPage() {
  const [channels, setChannels] = useState<Channel[]>([]);
  const [assets, setAssets] = useState<GlobalAssetRecord[]>([]);

  const [filterChannelId, setFilterChannelId] = useState("");
  const [filterKind, setFilterKind] = useState("");

  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<MuseApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAssets = useCallback(async () => {
    setError(null);
    try {
      const [chRes, astRes] = await Promise.all([
        museApi.listChannels(),
        museApi.listGlobalAssets({
          channel_id: filterChannelId || undefined,
          kind: filterKind || undefined,
          limit: 150,
        }),
      ]);
      setChannels(chRes.channels);
      setAssets(astRes.assets);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setLoading(false);
    }
  }, [filterChannelId, filterKind]);

  useEffect(() => {
    void loadAssets();
  }, [loadAssets]);

  const handleDeleteAsset = async (asset: GlobalAssetRecord) => {
    if (!asset.deletable) return;
    setBusyId(asset.id);
    setError(null);
    setNotice(null);
    try {
      const res = await museApi.deleteGlobalAsset(asset.id);
      await loadAssets();
      setNotice(`Đã xóa an toàn tài nguyên không còn tham chiếu (${res.deleted_asset_id}), giải phóng ${formatBytes(res.freed_bytes)}.`);
    } catch (err) {
      setError(err as MuseApiError);
    } finally {
      setBusyId(null);
    }
  };

  const totalBytes = assets.reduce((acc, a) => acc + (a.size_bytes || 0), 0);
  const deletableCount = assets.filter((a) => a.deletable).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-white">Kho Tài Nguyên Toàn Cục &amp; Cách Ly Đa Kênh</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            Kiểm toán bản quyền (<code>rights_basis</code>), mã băm SHA-256, đếm tham chiếu (<code>ref_count</code>) và dọn tài nguyên thừa an toàn.
          </p>
        </div>
        <div className="flex items-center gap-3 text-xs text-slate-300">
          <span className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800">
            Tổng: <strong>{assets.length}</strong> tệp ({formatBytes(totalBytes)})
          </span>
          <span className="px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-800">
            Có thể xóa an toàn: <strong>{deletableCount}</strong>
          </span>
        </div>
      </div>

      <ErrorBanner error={error} onRetry={loadAssets} />

      {notice ? (
        <div role="status" className="rounded-lg border border-emerald-700/80 bg-emerald-950/40 px-4 py-3 text-sm text-emerald-200">
          {notice}
        </div>
      ) : null}

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-800 bg-slate-900/60 p-3">
        <label className="text-xs text-slate-300 flex items-center gap-2">
          Kênh sở hữu:
          <select
            aria-label="Lọc theo kênh"
            value={filterChannelId}
            onChange={(e) => setFilterChannelId(e.target.value)}
            className="rounded-lg bg-slate-950 border border-slate-700 px-2.5 py-1.5 text-xs text-white"
          >
            <option value="">Tất cả kênh</option>
            {channels.map((ch) => (
              <option key={ch.id} value={ch.id}>
                {ch.name}
              </option>
            ))}
          </select>
        </label>

        <label className="text-xs text-slate-300 flex items-center gap-2">
          Loại tệp:
          <select
            aria-label="Lọc theo loại tài nguyên"
            value={filterKind}
            onChange={(e) => setFilterKind(e.target.value)}
            className="rounded-lg bg-slate-950 border border-slate-700 px-2.5 py-1.5 text-xs text-white"
          >
            <option value="">Tất cả (image / audio / video)</option>
            <option value="image">Image (PNG / JPEG)</option>
            <option value="audio">Audio (WAV / MP3 / BGM)</option>
            <option value="video">Video (MP4 Render)</option>
          </select>
        </label>
      </div>

      {loading ? (
        <p role="status" className="text-sm text-slate-400">
          Đang tải danh mục tài nguyên đa kênh...
        </p>
      ) : assets.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-800 p-6 text-sm text-slate-400">
          Chưa có tài nguyên nào khớp bộ lọc hiện tại.
        </div>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/70">
          <table className="w-full text-left text-xs text-slate-300">
            <thead className="border-b border-slate-800 bg-slate-950/60 text-[11px] uppercase text-slate-400">
              <tr>
                <th className="px-3 py-2.5">Asset ID &amp; Loại</th>
                <th className="px-3 py-2.5">Dự án / Kênh</th>
                <th className="px-3 py-2.5">Rights Basis</th>
                <th className="px-3 py-2.5">Dung lượng &amp; SHA-256</th>
                <th className="px-3 py-2.5">Tham chiếu</th>
                <th className="px-3 py-2.5 text-right">Thao tác</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {assets.map((ast) => (
                <tr key={ast.id} className="hover:bg-slate-800/30">
                  <td className="px-3 py-2.5">
                    <div className="font-mono text-white">{ast.id}</div>
                    <div className="text-[11px] text-slate-400">
                      {ast.kind} · {ast.mime}
                    </div>
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="text-white truncate max-w-[220px]">{ast.project_topic || "Tài nguyên cấp kênh"}</div>
                    <div className="text-[11px] text-slate-400 font-mono">
                      {ast.channel_id || "global"} {ast.project_id ? `· ${ast.project_id}` : ""}
                    </div>
                  </td>
                  <td className="px-3 py-2.5">
                    <span className="px-2 py-0.5 rounded bg-slate-800 text-[11px] text-indigo-200">
                      {ast.rights_basis}
                    </span>
                  </td>
                  <td className="px-3 py-2.5 font-mono text-[11px]">
                    <div>{formatBytes(ast.size_bytes)}</div>
                    <div className="text-slate-500">{ast.sha256.slice(0, 12)}...</div>
                  </td>
                  <td className="px-3 py-2.5">
                    {ast.deletable ? (
                      <span className="px-2 py-0.5 rounded-full bg-amber-950/70 border border-amber-700 text-[11px] text-amber-200">
                        Không dùng (ref: 0)
                      </span>
                    ) : (
                      <span className="px-2 py-0.5 rounded-full bg-emerald-950/70 border border-emerald-700 text-[11px] text-emerald-200">
                        Đang bảo vệ (ref: {ast.ref_count})
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-right">
                    <button
                      type="button"
                      disabled={!ast.deletable || busyId === ast.id}
                      onClick={() => void handleDeleteAsset(ast)}
                      title={
                        ast.deletable
                          ? "Xóa tệp không còn tham chiếu khỏi ổ đĩa"
                          : "Tệp đang gắn với Manifest/Scene/Render nên được bảo vệ không thể xóa"
                      }
                      className="px-2.5 py-1 rounded-lg border border-rose-700/80 bg-rose-950/50 hover:bg-rose-900/70 disabled:opacity-40 disabled:cursor-not-allowed text-[11px] font-medium text-rose-200"
                    >
                      Xóa an toàn
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
