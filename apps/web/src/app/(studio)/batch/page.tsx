"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { DollarSign, Layers3, Moon, Plus, RefreshCw, Sparkles } from "lucide-react";
import {
  batchCreateEpisodes,
  batchRunEpisodes,
  createSeries,
  fetchRenderJobs,
  getCostSummary,
  recoverStaleJobs,
} from "@/lib/api";
import { useStudioStore } from "@/store/useStudioStore";
import { DynamicBriefForm } from "@/components/brief/DynamicBriefForm";
import { ThemePackCreatorModal } from "@/components/batch/ThemePackCreatorModal";
import type {
  BatchRunResponse,
  CostLedgerSummaryResponse,
  RenderJobsResponse,
} from "@/types/studio";

export default function BatchFactoryPage() {
  const { themes, stylePacks, seriesList, episodes, bootstrapStudio, setError } =
    useStudioStore();

  const [creatorOpen, setCreatorOpen] = useState(false);
  const [selectedThemeId, setSelectedThemeId] = useState("");
  const [selectedVersionId, setSelectedVersionId] = useState("");
  const [briefValues, setBriefValues] = useState<Record<string, unknown>>({});
  const [batchTitlesText, setBatchTitlesText] = useState(
    "Tập mở đầu buổi sáng\nKhoảnh khắc giao mùa\nÁnh sáng cuối ngày"
  );
  const [selectedEpisodeIds, setSelectedEpisodeIds] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [lastReport, setLastReport] = useState<BatchRunResponse | null>(null);
  const [costSummary, setCostSummary] = useState<CostLedgerSummaryResponse | null>(null);
  const [jobsSummary, setJobsSummary] = useState<RenderJobsResponse | null>(null);
  const [recoveringJobs, setRecoveringJobs] = useState(false);
  const [toastVi, setToastVi] = useState<string | null>(null);

  const loadCostSummary = useCallback(async () => {
    try {
      const [summary, jobs] = await Promise.all([
        getCostSummary(),
        fetchRenderJobs(),
      ]);
      setCostSummary(summary);
      setJobsSummary(jobs);
    } catch {
      // Giữ UI mượt nếu bảng chi phí/job chưa có dữ liệu
    }
  }, []);

  const handleRecoverJobs = async () => {
    setRecoveringJobs(true);
    try {
      const res = await recoverStaleJobs();
      await loadCostSummary();
      setToastVi(
        `Đã quét ${res.scanned_running_count} job RUNNING: khôi phục ${res.requeued_count}, chuyển DEAD_LETTER ${res.dead_lettered_count}.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể khôi phục job treo.");
    } finally {
      setRecoveringJobs(false);
    }
  };

  useEffect(() => {
    void loadCostSummary();
  }, [loadCostSummary]);

  useEffect(() => {
    if (!selectedThemeId && themes.length > 0) {
      setSelectedThemeId(themes[0].id);
    }
  }, [themes, selectedThemeId]);

  const activeTheme = useMemo(
    () => themes.find((t) => t.id === selectedThemeId) ?? null,
    [themes, selectedThemeId]
  );

  const themeVersions = useMemo(() => {
    if (!selectedThemeId) return [];
    return stylePacks
      .filter((p) => p.theme_id === selectedThemeId)
      .flatMap((pack) =>
        pack.versions.map((ver) => ({
          id: ver.id,
          label: `${pack.name_vi} — ${ver.version_tag} (${ver.status})`,
          status: ver.status,
        }))
      );
  }, [stylePacks, selectedThemeId]);

  useEffect(() => {
    if (
      themeVersions.length > 0 &&
      !themeVersions.some((v) => v.id === selectedVersionId)
    ) {
      const golden = themeVersions.find((v) => v.status === "GOLDEN");
      setSelectedVersionId((golden ?? themeVersions[0]).id);
    }
  }, [themeVersions, selectedVersionId]);

  useEffect(() => {
    if (!activeTheme) return;
    const defaults: Record<string, unknown> = {};
    for (const field of activeTheme.brief_schema_json.fields ?? []) {
      if (field.type === "select" && field.options?.length) {
        defaults[field.key] = field.options[0];
      } else if (field.type === "boolean") {
        defaults[field.key] = false;
      } else if (field.type === "number") {
        defaults[field.key] = 0;
      } else {
        defaults[field.key] = "Mẫu";
      }
    }
    setBriefValues(defaults);
  }, [activeTheme]);

  const handleBatchCreate = async () => {
    if (!selectedThemeId || !selectedVersionId) return;
    const titles = batchTitlesText
      .split("\n")
      .map((l) => l.trim())
      .filter(Boolean);
    if (titles.length === 0) return;

    setBusy(true);
    try {
      let targetSeries = seriesList.find((s) => s.theme_id === selectedThemeId);
      if (!targetSeries) {
        const createdSeries = await createSeries({
          theme_id: selectedThemeId,
          default_pack_version_id: selectedVersionId,
          title_vi: `Lô sản xuất: ${activeTheme?.name_vi ?? "Mới"}`,
          aspect_ratio: "9:16",
          target_duration_sec: 20,
        });
        targetSeries = {
          id: createdSeries.id,
          theme_id: selectedThemeId,
          default_pack_version_id: selectedVersionId,
          title_vi: createdSeries.title_vi,
          aspect_ratio: "9:16",
          target_duration_sec: 20,
        };
      }

      const startNum = episodes.length + 1;
      const res = await batchCreateEpisodes(targetSeries.id, {
        style_pack_version_id: selectedVersionId,
        require_golden: false,
        episodes: titles.slice(0, 20).map((title, i) => ({
          episode_number: startNum + i,
          title_vi: title,
          raw_script_vi: `${title}. Nhịp kể chậm, ưu tiên bối cảnh và ánh sáng tự nhiên.`,
          dynamic_brief_values: briefValues,
        })),
      });

      await bootstrapStudio();
      setSelectedEpisodeIds(res.created_episodes.map((e) => e.id));
      setToastVi(`Đã tạo lô ${res.created_count} tập phim mới và sẵn sàng chạy gom pha GPU!`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tạo lô tập phim.");
    } finally {
      setBusy(false);
    }
  };

  const handleBatchRun = async (mode: "KEYFRAME_ONLY" | "FULL_PIPELINE") => {
    const ids =
      selectedEpisodeIds.length > 0
        ? selectedEpisodeIds
        : episodes.slice(0, 10).map((e) => e.id);
    if (ids.length === 0) return;

    setBusy(true);
    try {
      const report = await batchRunEpisodes({
        episode_ids: ids,
        mode,
        auto_stop_gpu_after: true,
      });
      setLastReport(report);
      await Promise.all([bootstrapStudio(), loadCostSummary()]);
      setToastVi(
        `Hoàn tất lô ${report.succeeded_count}/${report.total_episodes} tập (TB $${report.avg_cost_per_episode_usd.toFixed(4)}/tập).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Chạy lô thất bại.");
    } finally {
      setBusy(false);
    }
  };

  const toggleEpisode = (id: string) => {
    setSelectedEpisodeIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-5 py-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#202936] pb-4">
        <div>
          <h1 className="font-editorial text-2xl font-bold text-[#eceef2]">
            Sản Xuất Hàng Loạt (Batch Factory)
          </h1>
          <p className="mt-1 text-xs text-[#93a0b4]">
            Tạo lô 10–20 tập từ 1 Gói Phong Cách, chạy gom pha GPU qua đêm và tự động kích hoạt Auto-Idle Stop khi hoàn tất.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setCreatorOpen(true)}
          className="flex items-center gap-2 rounded-xl border border-[#e5a04b]/50 bg-[#e5a04b]/15 px-4 py-2 text-xs font-semibold text-[#e5a04b] transition hover:bg-[#e5a04b]/25"
        >
          <Plus className="h-4 w-4" />
          <span>Tạo Chủ Đề & Style Pack Mới</span>
        </button>
      </div>

      {toastVi && (
        <div className="flex items-center justify-between rounded-xl border border-emerald-500/35 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-100">
          <span>{toastVi}</span>
          <button
            type="button"
            onClick={() => setToastVi(null)}
            className="text-emerald-300 hover:underline"
          >
            Ẩn
          </button>
        </div>
      )}

      {/* Sổ Chi Phí Thực (cost_ledger): Biên vs Phát sinh vs Thực chi */}
      {costSummary && (
        <section className="space-y-2.5">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#93a0b4]">
            <DollarSign className="h-3.5 w-3.5 text-[#e5a04b]" />
            <span>Sổ Chi Phí Thực (All-In Cost Ledger)</span>
          </div>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <div className="rounded-2xl border border-[#252e3b] bg-[#12161c] p-3.5">
              <div className="text-[11px] text-[#93a0b4]">Chi phí biên (GPU chạy + LLM)</div>
              <div className="mt-1 font-mono-tech text-lg font-semibold text-[#eceef2]">
                ${costSummary.marginal_cost_usd.toFixed(4)}
              </div>
              <div className="mt-0.5 text-[10px] text-[#7f8ea3]">
                Active GPU + LLM API + CPU
              </div>
            </div>
            <div className="rounded-2xl border border-[#252e3b] bg-[#12161c] p-3.5">
              <div className="text-[11px] text-[#93a0b4]">Chi phí phát sinh (Idle/Startup/Retry)</div>
              <div className="mt-1 font-mono-tech text-lg font-semibold text-amber-300">
                ${costSummary.overhead_cost_usd.toFixed(4)}
              </div>
              <div className="mt-0.5 text-[10px] text-[#7f8ea3]">
                Idle ${costSummary.breakdown_by_category.GPU_IDLE.toFixed(4)} · Startup ${costSummary.breakdown_by_category.GPU_STARTUP.toFixed(4)}
              </div>
            </div>
            <div className="rounded-2xl border border-[#252e3b] bg-[#12161c] p-3.5">
              <div className="text-[11px] text-[#93a0b4]">Tổng thực chi (Provider-billed)</div>
              <div className="mt-1 font-mono-tech text-lg font-semibold text-[#e5a04b]">
                ${costSummary.provider_billed_total_usd.toFixed(4)}
              </div>
              <div className="mt-0.5 text-[10px] text-[#7f8ea3]">
                {costSummary.entry_count} bút toán đã ghi nhận
              </div>
            </div>
            <div className="rounded-2xl border border-[#252e3b] bg-[#12161c] p-3.5">
              <div className="text-[11px] text-[#93a0b4]">Chi phí / Tập thành công</div>
              <div className="mt-1 font-mono-tech text-lg font-semibold text-emerald-300">
                ${costSummary.cost_per_successful_episode_usd.toFixed(4)}
              </div>
              <div className="mt-0.5 text-[10px] text-[#7f8ea3]">
                {costSummary.successful_episodes_count} tập đã xuất bản (EXPORTED)
              </div>
            </div>
          </div>
        </section>
      )}

      {/* Hàng Đợi Bền Bỉ & Phục Hồi Job (Crash Recovery) */}
      {jobsSummary && (
        <section className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#252e3b] bg-[#12161c] px-4 py-3 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <span className="font-semibold uppercase tracking-wider text-[#93a0b4]">
              Hàng Đợi Job:
            </span>
            <span className="font-mono-tech text-sky-300">
              QUEUED: {jobsSummary.summary.queued}
            </span>
            <span className="font-mono-tech text-amber-300">
              RUNNING: {jobsSummary.summary.running}
            </span>
            <span className="font-mono-tech text-emerald-300">
              SUCCEEDED: {jobsSummary.summary.succeeded}
            </span>
            <span className="font-mono-tech text-rose-300">
              DEAD_LETTER: {jobsSummary.summary.dead_letter}
            </span>
          </div>
          <button
            type="button"
            disabled={recoveringJobs}
            onClick={() => void handleRecoverJobs()}
            className="flex items-center gap-1.5 rounded-lg border border-amber-500/45 bg-amber-500/15 px-3 py-1.5 font-medium text-amber-200 transition hover:bg-amber-500/25 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${recoveringJobs ? "animate-spin" : ""}`} />
            <span>
              {recoveringJobs ? "Đang khôi phục..." : "Khôi phục Job treo (Crash Recovery)"}
            </span>
          </button>
        </section>
      )}

      {/* Phần 1: Tạo lô nhanh */}
      <section className="space-y-4 rounded-2xl border border-[#252e3b] bg-[#12161c] p-5 text-xs">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 font-semibold uppercase tracking-wider text-[#e5a04b]">
            <Layers3 className="h-4 w-4" />
            <span>1. Tạo Lô Tập Phim Mới (Tối đa 20 tập/lô)</span>
          </div>
          <button
            type="button"
            onClick={() =>
              setBatchTitlesText(
                Array.from({ length: 10 }, (_, i) => `Tập ngắn lô #${i + 1}`).join("\n")
              )
            }
            className="rounded-lg border border-[#2a3444] bg-[#161b23] px-2.5 py-1 text-[11px] text-[#cbd5e1] hover:border-[#e5a04b]/50"
          >
            Điền nhanh 10 tập mẫu
          </button>
        </div>

        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <label className="space-y-1">
            <span className="text-[#93a0b4]">Chủ đề (Theme)</span>
            <select
              value={selectedThemeId}
              onChange={(e) => setSelectedThemeId(e.target.value)}
              className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-3 py-2 text-[#eceef2]"
            >
              {themes.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name_vi}
                </option>
              ))}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[#93a0b4]">Gói Phong Cách & Phiên bản</span>
            <select
              value={selectedVersionId}
              onChange={(e) => setSelectedVersionId(e.target.value)}
              className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-3 py-2 text-[#eceef2]"
            >
              {themeVersions.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.label}
                </option>
              ))}
            </select>
          </label>
        </div>

        {activeTheme && (
          <DynamicBriefForm
            schema={activeTheme.brief_schema_json}
            values={briefValues}
            onChange={setBriefValues}
          />
        )}

        <label className="block space-y-1">
          <span className="text-[#93a0b4]">Danh sách tiêu đề từng tập (mỗi dòng 1 tập)</span>
          <textarea
            rows={4}
            value={batchTitlesText}
            onChange={(e) => setBatchTitlesText(e.target.value)}
            className="w-full rounded-xl border border-[#283241] bg-[#161b23] p-3 text-xs text-[#eceef2]"
          />
        </label>

        <button
          type="button"
          disabled={busy || !selectedVersionId}
          onClick={() => void handleBatchCreate()}
          className="rounded-xl bg-[#e5a04b] px-4 py-2 font-semibold text-[#0b0d10] hover:bg-[#f0b15f] disabled:opacity-50"
        >
          {busy ? "Đang tạo..." : "Khởi Tạo Lô Tập Phim"}
        </button>
      </section>

      {/* Phần 2: Chạy gom pha GPU & Báo cáo */}
      <section className="space-y-4 rounded-2xl border border-[#252e3b] bg-[#12161c] p-5 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="font-semibold uppercase tracking-wider text-[#e5a04b]">
            2. Chạy Gom Pha GPU ({selectedEpisodeIds.length} tập đã chọn / {episodes.length} tập)
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy || episodes.length === 0}
              onClick={() => void handleBatchRun("KEYFRAME_ONLY")}
              className="flex items-center gap-1.5 rounded-lg border border-blue-500/45 bg-blue-500/15 px-3 py-2 font-medium text-blue-200 hover:bg-blue-500/25 disabled:opacity-50"
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span>Chạy Lô Ảnh Keyframe (Cổng 1)</span>
            </button>
            <button
              type="button"
              disabled={busy || episodes.length === 0}
              onClick={() => void handleBatchRun("FULL_PIPELINE")}
              className="flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
            >
              <Moon className="h-3.5 w-3.5" />
              <span>Chạy Trọn Lô Đêm + Tự Stop GPU</span>
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-2 md:grid-cols-2 lg:grid-cols-3">
          {episodes.map((ep) => {
            const checked = selectedEpisodeIds.includes(ep.id);
            return (
              <label
                key={ep.id}
                className={`flex cursor-pointer items-center justify-between rounded-xl border px-3 py-2.5 transition ${
                  checked
                    ? "border-[#e5a04b] bg-[#e5a04b]/10"
                    : "border-[#222c3b] bg-[#151b24]"
                }`}
              >
                <div className="flex min-w-0 items-center gap-2">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => toggleEpisode(ep.id)}
                    className="h-3.5 w-3.5 accent-[#e5a04b]"
                  />
                  <div className="min-w-0">
                    <div className="truncate font-medium text-[#eceef2]">
                      Tập {ep.episode_number}: {ep.title_vi}
                    </div>
                    <div className="font-mono-tech text-[10px] text-[#93a0b4]">
                      {ep.status} · ${(ep.total_gpu_cost_usd + ep.total_llm_cost_usd).toFixed(4)}
                    </div>
                  </div>
                </div>
              </label>
            );
          })}
        </div>

        {lastReport && (
          <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 p-3.5 text-emerald-100">
            Kết quả lô <strong>{lastReport.mode}</strong>: thành công{" "}
            <strong>
              {lastReport.succeeded_count}/{lastReport.total_episodes}
            </strong>{" "}
            · Chi phí TB:{" "}
            <strong className="font-mono-tech">
              ${lastReport.avg_cost_per_episode_usd.toFixed(4)}/tập
            </strong>{" "}
            · Auto-Idle Stop đã dừng: {lastReport.auto_stopped_gpu_ids.length} máy.
          </div>
        )}
      </section>

      <ThemePackCreatorModal
        open={creatorOpen}
        onClose={() => setCreatorOpen(false)}
        onCreated={async () => {
          await bootstrapStudio();
          setToastVi("Đã tạo thành công Chủ đề & Gói Phong Cách mới (0% sửa code)!");
        }}
        onError={(msg) => setError(msg)}
      />
    </div>
  );
}
