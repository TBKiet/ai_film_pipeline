"use client";

import { useState } from "react";
import { AlertTriangle, CheckCircle2, Cpu, Play, ShieldCheck } from "lucide-react";
import { createLoraJob, updateAssetLifecycle } from "@/lib/api";
import type {
  LoraLifecycleStatus,
  LoraStatusSummary,
  LoraTrainingJobItem,
  LossPoint,
} from "@/types/studio";

const LIFECYCLE_LABELS: Record<LoraLifecycleStatus, { label: string; cls: string }> = {
  planned: { label: "Chờ train (planned)", cls: "border-slate-500/40 bg-slate-500/15 text-slate-300" },
  training: { label: "Đang train (training)", cls: "border-amber-500/40 bg-amber-500/15 text-amber-200" },
  trained: { label: "Đã train (trained)", cls: "border-sky-500/40 bg-sky-500/15 text-sky-200" },
  validated: { label: "Đã kiểm chứng (validated)", cls: "border-emerald-500/40 bg-emerald-500/15 text-emerald-200" },
};

function LossCurveSvg({ points }: { points: LossPoint[] }) {
  if (points.length < 2) {
    return (
      <div className="flex h-20 items-center justify-center rounded-lg border border-[#202936] bg-[#0c1015] text-[11px] text-[#7f8ea3]">
        Chưa có dữ liệu Loss curve
      </div>
    );
  }
  const maxStep = Math.max(...points.map((p) => p.step), 1);
  const maxLoss = Math.max(...points.map((p) => p.loss), 0.1);
  const minLoss = Math.min(...points.map((p) => p.loss), 0);
  const span = Math.max(0.01, maxLoss - minLoss);
  const coords = points
    .map((p) => {
      const x = 10 + (p.step / maxStep) * 260;
      const y = 62 - ((p.loss - minLoss) / span) * 48;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg viewBox="0 0 280 72" className="h-20 w-full rounded-lg border border-[#202936] bg-[#0c1015]">
      <polyline
        fill="none"
        stroke="#e5a04b"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={coords}
      />
      <text x="10" y="13" fill="#93a0b4" fontSize="9">
        loss {maxLoss.toFixed(3)}
      </text>
      <text x="200" y="67" fill="#93a0b4" fontSize="9">
        step {maxStep} ({points[points.length - 1].loss.toFixed(3)})
      </text>
    </svg>
  );
}

export function LoraTrainingPanel({
  packId,
  versionId,
  loraStatusSummary,
  jobs,
  onReload,
  onError,
}: {
  packId: string;
  versionId: string;
  loraStatusSummary?: LoraStatusSummary;
  jobs: LoraTrainingJobItem[];
  onReload: () => Promise<void>;
  onError: (msg: string) => void;
}) {
  const [targetType, setTargetType] = useState<"IMAGE_LORA" | "VIDEO_LORA">("IMAGE_LORA");
  const [rank, setRank] = useState(16);
  const [alpha, setAlpha] = useState(16);
  const [steps, setSteps] = useState(1500);
  const [learningRate, setLearningRate] = useState(0.0001);
  const [submitting, setSubmitting] = useState(false);
  const [validatingId, setValidatingId] = useState<string | null>(null);

  const imageStatus: LoraLifecycleStatus = loraStatusSummary?.image_lora ?? "planned";
  const videoStatus: LoraLifecycleStatus = loraStatusSummary?.video_lora ?? "planned";

  const handleValidateAsset = async (assetId: string) => {
    setValidatingId(assetId);
    try {
      await updateAssetLifecycle(
        packId,
        versionId,
        assetId,
        "validated",
        "Đã kiểm chứng trực quan trên Phòng Lab."
      );
      await onReload();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Không thể cập nhật trạng thái LoRA.");
    } finally {
      setValidatingId(null);
    }
  };

  const handleLaunch = async (simulate: boolean) => {
    setSubmitting(true);
    try {
      await createLoraJob({
        source_pack_version_id: versionId,
        target_type: targetType,
        trainer_engine: targetType === "IMAGE_LORA" ? "ai-toolkit" : "musubi-tuner",
        rank,
        alpha,
        learning_rate: learningRate,
        steps,
        simulate_progress: simulate,
      });
      await onReload();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Không thể tạo Job huấn luyện LoRA.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="rounded-2xl border border-[#252e3b] bg-[#12161c] p-4 space-y-4 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-semibold uppercase tracking-wider text-[#e5a04b]">
            <Cpu className="h-4 w-4" />
            <span>Huấn Luyện LoRA 1-Click Trên Vast.ai A100 80GB</span>
          </div>
          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] text-emerald-200">
            <ShieldCheck className="h-3 w-3" />
            Xuất trực tiếp RAM-Disk & Mã hóa AES-256
          </span>
        </div>

        {/* Trạng thái vòng đời LoRA thực tế */}
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-[#222c3b] bg-[#0e1319] px-3 py-2.5">
          <span className="text-[11px] text-[#93a0b4]">Trạng thái LoRA thực tế:</span>
          <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${LIFECYCLE_LABELS[imageStatus].cls}`}>
            Image LoRA: {LIFECYCLE_LABELS[imageStatus].label}
          </span>
          <span className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${LIFECYCLE_LABELS[videoStatus].cls}`}>
            Video LoRA: {LIFECYCLE_LABELS[videoStatus].label}
          </span>
          {imageStatus === "planned" && (
            <span className="inline-flex items-center gap-1 text-[11px] text-amber-300">
              <AlertTriangle className="h-3.5 w-3.5" />
              Chưa có checkpoint LoRA đã train — đang chạy baseline Prompt + LUT.
            </span>
          )}
        </div>

        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          <label className="space-y-1">
            <span className="text-[#93a0b4]">Loại LoRA</span>
            <select
              value={targetType}
              onChange={(e) => setTargetType(e.target.value as "IMAGE_LORA" | "VIDEO_LORA")}
              className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-2.5 py-1.5 text-xs text-[#eceef2]"
            >
              <option value="IMAGE_LORA">Image LoRA (ai-toolkit)</option>
              <option value="VIDEO_LORA">Video LoRA (musubi-tuner)</option>
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[#93a0b4]">Rank</span>
            <input
              type="number"
              value={rank}
              onChange={(e) => setRank(Number(e.target.value) || 16)}
              className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-2.5 py-1.5 font-mono-tech text-xs text-[#eceef2]"
            />
          </label>
          <label className="space-y-1">
            <span className="text-[#93a0b4]">Alpha</span>
            <input
              type="number"
              value={alpha}
              onChange={(e) => setAlpha(Number(e.target.value) || 16)}
              className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-2.5 py-1.5 font-mono-tech text-xs text-[#eceef2]"
            />
          </label>
          <label className="space-y-1">
            <span className="text-[#93a0b4]">Steps</span>
            <input
              type="number"
              step={100}
              value={steps}
              onChange={(e) => setSteps(Number(e.target.value) || 1500)}
              className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-2.5 py-1.5 font-mono-tech text-xs text-[#eceef2]"
            />
          </label>
          <label className="space-y-1">
            <span className="text-[#93a0b4]">Learning Rate</span>
            <input
              type="number"
              step={0.00005}
              value={learningRate}
              onChange={(e) => setLearningRate(Number(e.target.value) || 0.0001)}
              className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-2.5 py-1.5 font-mono-tech text-xs text-[#eceef2]"
            />
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={submitting}
            onClick={() => void handleLaunch(false)}
            className="flex items-center gap-1.5 rounded-lg bg-[#e5a04b] px-4 py-2 font-semibold text-[#0b0d10] hover:bg-[#f0b15f] disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5 fill-current" />
            <span>Tạo Job Train A100 (Hàng đợi)</span>
          </button>
          <button
            type="button"
            disabled={submitting}
            onClick={() => void handleLaunch(true)}
            className="rounded-lg border border-sky-500/45 bg-sky-500/15 px-3.5 py-2 font-medium text-sky-200 hover:bg-sky-500/25 disabled:opacity-50"
          >
            Chạy thử mô phỏng (0đ GPU)
          </button>
        </div>
      </div>

      {/* Danh sách job */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        {jobs.map((job) => (
          <div
            key={job.id}
            className="space-y-2.5 rounded-2xl border border-[#252e3b] bg-[#12161c] p-4 text-xs"
          >
            <div className="flex items-center justify-between">
              <div>
                <div className="font-semibold text-[#eceef2]">
                  {job.target_type} · {job.trainer_engine}
                </div>
                <div className="font-mono-tech text-[10px] text-[#8d9cb0]">
                  Rank {String(job.hyperparams_json.rank ?? 16)} · Steps {String(job.hyperparams_json.steps ?? 1500)}
                </div>
              </div>
              <span
                className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold ${
                  job.status === "SUCCEEDED"
                    ? "bg-emerald-500/20 text-emerald-300"
                    : "bg-amber-500/20 text-amber-300"
                }`}
              >
                {job.status} · {job.progress_pct}%
              </span>
            </div>

            <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#1d2633]">
              <div
                className="h-full bg-[#e5a04b] transition-all"
                style={{ width: `${job.progress_pct}%` }}
              />
            </div>

            <LossCurveSvg points={job.loss_history_json ?? []} />

            {job.output_asset && (() => {
              const lc: LoraLifecycleStatus = job.output_asset.lifecycle_status ?? "planned";
              const isSim = Boolean(job.output_asset.is_simulated);
              const assetId = typeof job.output_asset.id === "string" ? job.output_asset.id : "";
              return (
                <div className="space-y-1.5 rounded-lg border border-[#222c3b] bg-[#0d1218] p-2.5 text-[11px]">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-emerald-300">
                      Tài sản IP:{" "}
                      <code className="font-mono-tech">{String(job.output_asset.r2_key ?? "")}</code>
                    </span>
                    <span className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${LIFECYCLE_LABELS[lc].cls}`}>
                      {LIFECYCLE_LABELS[lc].label}
                    </span>
                  </div>
                  {isSim && (
                    <div className="text-[10px] text-amber-300">
                      Bản mô phỏng 0đ GPU — không thể đánh dấu &quot;validated&quot; như checkpoint thật.
                    </div>
                  )}
                  {!isSim && lc === "trained" && assetId && (
                    <button
                      type="button"
                      disabled={validatingId === assetId}
                      onClick={() => void handleValidateAsset(assetId)}
                      className="inline-flex items-center gap-1 rounded-md border border-emerald-500/45 bg-emerald-500/15 px-2.5 py-1 text-[10px] font-semibold text-emerald-200 hover:bg-emerald-500/25 disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-3 w-3" />
                      <span>
                        {validatingId === assetId
                          ? "Đang xác nhận..."
                          : "Xác nhận Đã kiểm chứng"}
                      </span>
                    </button>
                  )}
                </div>
              );
            })()}
          </div>
        ))}
        {jobs.length === 0 && (
          <div className="md:col-span-2 rounded-2xl border border-[#252e3b] bg-[#12161c] p-8 text-center text-xs text-[#8d9cb0]">
            Chưa có lượt huấn luyện LoRA nào cho phiên bản phong cách này.
          </div>
        )}
      </div>
    </div>
  );
}
