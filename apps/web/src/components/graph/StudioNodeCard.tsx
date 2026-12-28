"use client";

import { Handle, Position, type NodeProps, type Node } from "@xyflow/react";
import {
  AlertTriangle,
  AudioLines,
  CheckCircle2,
  Clapperboard,
  Clock,
  Cpu,
  Edit3,
  FileText,
  Film,
  Image as ImageIcon,
  Loader2,
  Palette,
  Play,
  Plus,
  Sparkles,
  Wand2,
  Zap,
} from "lucide-react";
import { getNodeMediaUrl, resolveApiUrl } from "@/lib/api";
import type {
  NodeCatalogItem,
  NodeOutputState,
  NodeStatus,
  NodeType,
  PortType,
} from "@/types/studio";

export const PORT_HEX_FALLBACK: Record<PortType, string> = {
  text: "#a855f7",
  style: "#10b981",
  image: "#3b82f6",
  video: "#f97316",
  audio: "#eab308",
};

export interface StylePackCardInfo {
  packNameVi: string;
  versionTag: string;
  status: "TUNING" | "GOLDEN" | "ARCHIVED";
  themeNameVi: string;
}

export interface StudioNodeData extends Record<string, unknown> {
  episodeId: string;
  nodeId: string;
  nodeType: NodeType;
  labelVi: string;
  catalogItem: NodeCatalogItem;
  nodeConfig?: Record<string, unknown>;
  connectedInputCounts?: Record<string, number>;
  stylePackInfo?: StylePackCardInfo | null;
  outputState?: NodeOutputState;
  isRunningLive: boolean;
  technicalMode: boolean;
  onRunNode: (nodeId: string) => void;
  onSelectNode?: (nodeId: string) => void;
}

export type StudioFlowNode = Node<StudioNodeData, "studioNode">;

const NODE_ICONS: Record<NodeType, React.ComponentType<{ className?: string }>> = {
  script: FileText,
  stylepack: Palette,
  ref_image: ImageIcon,
  prompt_card: Sparkles,
  ai_director: Wand2,
  gen_keyframe: ImageIcon,
  gen_video: Clapperboard,
  gen_audio: AudioLines,
  post_export: Film,
};

const NODE_ROLE_BADGE: Record<
  NodeType,
  { label: string; cls: string; icon: React.ComponentType<{ className?: string }> }
> = {
  script: {
    label: "Tự nhập",
    cls: "border-amber-500/45 bg-amber-500/15 text-amber-200",
    icon: Edit3,
  },
  stylepack: {
    label: "Tự nhập",
    cls: "border-amber-500/45 bg-amber-500/15 text-amber-200",
    icon: Edit3,
  },
  ref_image: {
    label: "Tự nhập",
    cls: "border-amber-500/45 bg-amber-500/15 text-amber-200",
    icon: Edit3,
  },
  prompt_card: {
    label: "Tự nhập",
    cls: "border-amber-500/45 bg-amber-500/15 text-amber-200",
    icon: Edit3,
  },
  ai_director: {
    label: "AI · LLM",
    cls: "border-violet-500/50 bg-violet-500/15 text-violet-200",
    icon: Sparkles,
  },
  gen_keyframe: {
    label: "Chạy GPU",
    cls: "border-sky-500/50 bg-sky-500/15 text-sky-200",
    icon: Zap,
  },
  gen_video: {
    label: "Chạy GPU",
    cls: "border-orange-500/50 bg-orange-500/15 text-orange-200",
    icon: Zap,
  },
  gen_audio: {
    label: "Chạy GPU",
    cls: "border-yellow-500/50 bg-yellow-500/15 text-yellow-200",
    icon: Zap,
  },
  post_export: {
    label: "FFmpeg · CPU",
    cls: "border-emerald-500/50 bg-emerald-500/15 text-emerald-200",
    icon: Cpu,
  },
};

const NODE_DESC_VI: Record<NodeType, string> = {
  script: "Viết nội dung & lời dẫn tiếng Việt cho tập phim",
  stylepack: "Cung cấp bản sắc thị giác, LoRA & giọng đọc VN",
  ref_image: "Nạp ảnh mẫu bối cảnh, đạo cụ hoặc nhân vật",
  prompt_card: "Ghi chú góc máy & ý đồ đạo diễn cho 1 cảnh",
  ai_director: "AI chia 3–5 cảnh & biên dịch prompt chuẩn",
  gen_keyframe: "Chạy GPU tạo ảnh khung hình đầu từng cảnh",
  gen_video: "Chạy GPU biến ảnh khung hình thành video clip",
  gen_audio: "Tổng hợp giọng đọc Việt & tiếng động 3 lớp",
  post_export: "Ghép video, hòa âm -14 LUFS & xuất file MP4",
};

const STATUS_BADGE: Record<
  NodeStatus,
  { label: string; cls: string; icon: React.ComponentType<{ className?: string }> }
> = {
  IDLE: {
    label: "Chờ chạy",
    cls: "border-[#2f3a4c] bg-[#1a212b] text-[#9fb0c7]",
    icon: Clock,
  },
  RUNNING: {
    label: "Đang chạy",
    cls: "border-sky-500/50 bg-sky-500/15 text-sky-300",
    icon: Loader2,
  },
  DONE: {
    label: "Đã xong",
    cls: "border-emerald-500/45 bg-emerald-500/15 text-emerald-300",
    icon: CheckCircle2,
  },
  STALE: {
    label: "Cần chạy lại",
    cls: "border-amber-500/50 bg-amber-500/15 text-amber-300",
    icon: AlertTriangle,
  },
  ERROR: {
    label: "Lỗi",
    cls: "border-rose-500/55 bg-rose-500/15 text-rose-300",
    icon: AlertTriangle,
  },
};

function renderPreviewSummary(
  nodeType: NodeType,
  preview?: Record<string, unknown>
): string[] {
  if (!preview) return [];
  const lines: string[] = [];

  if (nodeType === "prompt_card") {
    lines.push(`Cảnh #${preview.shot_index ?? 1} · ${preview.shot_type ?? "WIDE"}`);
  } else if (nodeType === "ai_director") {
    if (preview.shot_count !== undefined) lines.push(`Đã tách ${preview.shot_count} cảnh`);
    if (preview.total_narration_words !== undefined)
      lines.push(`Lời dẫn: ${preview.total_narration_words} từ`);
  } else if (nodeType === "gen_keyframe") {
    lines.push(`${preview.frame_count ?? 0} ảnh khung hình đầu`);
  } else if (nodeType === "gen_video") {
    lines.push(`${preview.clip_count ?? 0} clip · ${preview.total_sec ?? 0}s`);
  } else if (nodeType === "gen_audio") {
    lines.push(`Thời lượng âm thanh: ${preview.duration_sec ?? 0}s`);
  } else if (nodeType === "post_export") {
    if (preview.duration_sec !== undefined) lines.push(`Video ${preview.duration_sec}s`);
    if (preview.measured_lufs !== undefined && preview.measured_lufs !== null) {
      lines.push(`Âm lượng: ${preview.measured_lufs} LUFS`);
    }
    if (preview.export_mode) lines.push(`Chế độ: ${preview.export_mode}`);
  }
  return lines;
}

function getRefThumbUrl(episodeId: string, rawKey: string): string | null {
  const clean = rawKey.trim();
  if (!clean) return null;
  if (clean.startsWith("http://") || clean.startsWith("https://")) return clean;
  const marker = `/uploads/ref/`;
  const idx = clean.indexOf(marker);
  if (idx >= 0) {
    const filename = clean.slice(idx + marker.length).split("/")[0];
    if (filename) {
      return resolveApiUrl(`/episodes/${episodeId}/assets/files/ref/${encodeURIComponent(filename)}`);
    }
  }
  return null;
}

export function StudioNodeCard({ data, selected }: NodeProps<StudioFlowNode>) {
  const Icon = NODE_ICONS[data.nodeType] ?? Sparkles;
  const roleBadge = NODE_ROLE_BADGE[data.nodeType];
  const RoleIcon = roleBadge.icon;
  const rawStatus: NodeStatus = data.isRunningLive
    ? "RUNNING"
    : data.outputState?.status ?? "IDLE";
  const badge = STATUS_BADGE[rawStatus];
  const BadgeIcon = badge.icon;
  const previewLines = renderPreviewSummary(
    data.nodeType,
    data.outputState?.preview
  );
  const cfg = data.nodeConfig ?? {};
  const connCounts = data.connectedInputCounts ?? {};

  const refKeys = Array.isArray(cfg.ref_r2_keys)
    ? (cfg.ref_r2_keys as string[]).map(String).filter(Boolean)
    : [];
  const scriptExcerpt = String(cfg.raw_script_vi ?? "").trim();
  const loraPct = Math.round(Number(cfg.lora_strength ?? 0.85) * 100);

  const borderCls = selected
    ? "border-[#e5a04b] shadow-[0_0_0_1px_rgba(229,160,75,0.5),0_16px_38px_rgba(0,0,0,0.6)]"
    : rawStatus === "RUNNING"
    ? "border-sky-400/75 shadow-[0_0_24px_rgba(56,189,248,0.22)]"
    : rawStatus === "STALE"
    ? "border-amber-500/60"
    : rawStatus === "ERROR"
    ? "border-rose-500/65"
    : "border-[#2a3444] hover:border-[#42526b]";

  return (
    <div
      className={`min-w-[340px] max-w-[380px] rounded-2xl border bg-[#131820]/96 text-[#eceef2] backdrop-blur transition-all ${borderCls}`}
    >
      {/* Header thẻ khối: Tag vai trò + Tên + Mô tả 1 dòng + Nút Chạy */}
      <div className="border-b border-[#222b38] px-4 py-3">
        <div className="mb-2 flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5">
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${roleBadge.cls}`}
            >
              <RoleIcon className="h-3 w-3" />
              {roleBadge.label}
            </span>
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium ${badge.cls}`}
            >
              <BadgeIcon
                className={`h-3 w-3 ${rawStatus === "RUNNING" ? "animate-spin" : ""}`}
              />
              {badge.label}
            </span>
          </div>

          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              data.onRunNode(data.nodeId);
            }}
            disabled={rawStatus === "RUNNING"}
            className="nodrag flex shrink-0 items-center gap-1.5 rounded-lg border border-[#e5a04b]/50 bg-[#e5a04b]/15 px-2.5 py-1 text-[12px] font-semibold text-[#e5a04b] transition hover:bg-[#e5a04b]/25 disabled:opacity-50"
            title="Chạy riêng khối này (tự kéo chạy khối cha nếu cần)"
          >
            {rawStatus === "RUNNING" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Play className="h-3.5 w-3.5 fill-current" />
            )}
            <span>Chạy</span>
          </button>
        </div>

        <div className="flex items-start gap-2.5">
          <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#1d2633] text-[#e5a04b]">
            <Icon className="h-4 w-4" />
          </span>
          <div className="min-w-0 flex-1">
            <div className="truncate text-[14px] font-bold text-[#f1f5f9]">
              {data.labelVi || data.catalogItem.label_vi}
            </div>
            <div className="mt-0.5 text-[12px] leading-snug text-[#94a3b8]">
              {NODE_DESC_VI[data.nodeType]}
            </div>
            {data.technicalMode && (
              <div className="font-mono-tech mt-1 text-[10px] text-[#6d7c91]">
                {data.catalogItem.phase_group}
                {data.outputState?.input_hash
                  ? ` · #${data.outputState.input_hash.slice(0, 7)}`
                  : ""}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 2 Cột ĐẦU VÀO ↔ ĐẦU RA rõ ràng */}
      <div className="space-y-3 px-4 py-3">
        {(data.catalogItem.inputs.length > 0 ||
          data.catalogItem.outputs.length > 0) && (
          <div className="grid grid-cols-2 gap-3 text-[12px]">
            {/* ĐẦU VÀO */}
            <div className="space-y-2">
              {data.catalogItem.inputs.length > 0 && (
                <div className="text-[10px] font-bold uppercase tracking-wider text-[#7f8ea3]">
                  Đầu vào (Input)
                </div>
              )}
              {data.catalogItem.inputs.map((port) => {
                const color = PORT_HEX_FALLBACK[port.port_type];
                const cnt = connCounts[port.handle] ?? 0;
                const statusText =
                  cnt > 0
                    ? `Đã nối${cnt > 1 ? ` (${cnt})` : ""}`
                    : port.required
                    ? "Cần nối *"
                    : "Tùy chọn";
                const statusCls =
                  cnt > 0
                    ? "text-emerald-300"
                    : port.required
                    ? "text-rose-300"
                    : "text-[#7f8ea3]";
                return (
                  <div
                    key={port.handle}
                    className="relative -ml-4 flex flex-col pl-4"
                  >
                    <Handle
                      type="target"
                      position={Position.Left}
                      id={port.handle}
                      style={{
                        background: color,
                        borderColor: "#0b0d10",
                        borderWidth: 2,
                        width: 14,
                        height: 14,
                        left: -8,
                        top: 10,
                      }}
                      title={`${port.label_vi} (${port.port_type})`}
                    />
                    <span
                      className="truncate text-[12px] font-medium text-[#e2e8f0]"
                      title={port.label_vi}
                    >
                      {port.label_vi}
                    </span>
                    <span className={`text-[10px] font-medium ${statusCls}`}>
                      {statusText}
                    </span>
                  </div>
                );
              })}
            </div>

            {/* ĐẦU RA */}
            <div className="space-y-2 text-right">
              {data.catalogItem.outputs.length > 0 && (
                <div className="text-[10px] font-bold uppercase tracking-wider text-[#7f8ea3]">
                  Đầu ra (Output)
                </div>
              )}
              {data.catalogItem.outputs.map((port) => {
                const color = PORT_HEX_FALLBACK[port.port_type];
                return (
                  <div
                    key={port.handle}
                    className="relative -mr-4 flex flex-col items-end pr-4"
                  >
                    <span
                      className="truncate text-[12px] font-medium text-[#e2e8f0]"
                      title={port.label_vi}
                    >
                      {port.label_vi}
                    </span>
                    <span className="text-[10px] text-[#7f8ea3]">Sẵn sàng kéo</span>
                    <Handle
                      type="source"
                      position={Position.Right}
                      id={port.handle}
                      style={{
                        background: color,
                        borderColor: "#0b0d10",
                        borderWidth: 2,
                        width: 14,
                        height: 14,
                        right: -8,
                        top: 10,
                      }}
                      title={`${port.label_vi} (${port.port_type})`}
                    />
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* Nội dung thực tế ngay trên từng thẻ khối */}
        {data.nodeType === "script" && (
          <div className="rounded-xl border border-[#242f3f] bg-[#0e1218] p-3">
            <div className="line-clamp-3 text-[12px] leading-relaxed text-[#cbd5e1]">
              {scriptExcerpt || "Chưa có nội dung kịch bản. Bấm Sửa nhanh để viết lời dẫn."}
            </div>
            <div className="mt-2 flex items-center justify-between text-[11px] text-[#8d9cb0]">
              <span>
                {scriptExcerpt
                  ? `${scriptExcerpt.split(/\s+/).filter(Boolean).length} từ`
                  : "0 từ"}
              </span>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  data.onSelectNode?.(data.nodeId);
                }}
                className="nodrag font-semibold text-[#e5a04b] hover:underline"
              >
                Sửa nhanh →
              </button>
            </div>
          </div>
        )}

        {data.nodeType === "stylepack" && (
          <div className="rounded-xl border border-[#242f3f] bg-[#0e1218] p-3 text-[12px]">
            <div className="flex items-center justify-between gap-2">
              <span className="truncate font-semibold text-[#f1f5f9]">
                {data.stylePackInfo?.packNameVi ??
                  String(data.outputState?.preview?.style_pack_vi ?? "Chưa chọn gói")}
              </span>
              {data.stylePackInfo && (
                <span
                  className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                    data.stylePackInfo.status === "GOLDEN"
                      ? "border-emerald-500/45 bg-emerald-500/15 text-emerald-300"
                      : "border-amber-500/45 bg-amber-500/15 text-amber-200"
                  }`}
                >
                  {data.stylePackInfo.versionTag} · {data.stylePackInfo.status}
                </span>
              )}
            </div>
            <div className="mt-1.5 flex items-center justify-between text-[11px] text-[#94a3b8]">
              <span>{data.stylePackInfo?.themeNameVi ?? "—"}</span>
              <span className="font-mono-tech text-emerald-300">
                LoRA: {loraPct}%
              </span>
            </div>
          </div>
        )}

        {data.nodeType === "ref_image" && (
          <div className="rounded-xl border border-[#242f3f] bg-[#0e1218] p-3">
            {refKeys.length > 0 ? (
              <div className="grid grid-cols-3 gap-1.5">
                {refKeys.slice(0, 3).map((rk, i) => {
                  const thumb = getRefThumbUrl(data.episodeId, rk);
                  return thumb ? (
                    <img
                      key={i}
                      src={thumb}
                      alt={`Ref ${i + 1}`}
                      className="h-14 w-full rounded border border-[#222c3b] bg-[#0b0f14] object-cover"
                    />
                  ) : (
                    <div
                      key={i}
                      className="flex h-14 items-center justify-center rounded border border-[#222c3b] bg-[#141922] px-1 text-center text-[10px] text-[#94a3b8]"
                      title={rk}
                    >
                      <span className="truncate">{rk.split("/").pop()}</span>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="text-[12px] text-[#8d9cb0]">
                Chưa có ảnh mẫu tham chiếu nào.
              </div>
            )}
            <div className="mt-2 flex items-center justify-between text-[11px]">
              <span className="text-[#94a3b8]">{refKeys.length} ảnh mẫu</span>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  data.onSelectNode?.(data.nodeId);
                }}
                className="nodrag inline-flex items-center gap-1 font-semibold text-[#e5a04b] hover:underline"
              >
                <Plus className="h-3 w-3" />
                <span>Thêm ảnh</span>
              </button>
            </div>
          </div>
        )}

        {/* Preview lỗi hoặc kết quả thực thi */}
        {rawStatus === "ERROR" && data.outputState?.error_vi ? (
          <div className="rounded-xl border border-rose-500/40 bg-rose-950/35 px-3 py-2 text-[12px] leading-snug text-rose-200">
            {data.outputState.error_vi}
          </div>
        ) : (
          <>
            {data.outputState?.preview?.warning_vi ? (
              <div className="rounded-lg border border-amber-500/40 bg-amber-950/35 px-2.5 py-1.5 text-[11px] leading-snug text-amber-200">
                ⚠ {String(data.outputState.preview.warning_vi)}
              </div>
            ) : null}

            {rawStatus === "DONE" &&
              data.nodeType === "gen_keyframe" &&
              Number(data.outputState?.preview?.frame_count ?? 0) > 0 && (
                <div className="nodrag grid grid-cols-2 gap-1.5">
                  {Array.from({
                    length: Math.min(4, Number(data.outputState?.preview?.frame_count ?? 0)),
                  }).map((_, idx) => (
                    <img
                      key={idx}
                      src={getNodeMediaUrl(
                        data.episodeId,
                        data.nodeId,
                        idx,
                        "image",
                        data.outputState?.updated_at
                      )}
                      alt={`Cảnh ${idx + 1}`}
                      className="h-24 w-full rounded-lg border border-[#222c3b] bg-[#0b0f14] object-cover"
                      loading="lazy"
                    />
                  ))}
                </div>
              )}

            {rawStatus === "DONE" &&
              (data.nodeType === "gen_video" || data.nodeType === "post_export") &&
              Boolean(
                data.outputState?.preview?.local_video_path ||
                  Number(data.outputState?.preview?.clip_count ?? 0) > 0
              ) && (
                <video
                  src={getNodeMediaUrl(
                    data.episodeId,
                    data.nodeId,
                    0,
                    "video",
                    data.outputState?.updated_at
                  )}
                  controls
                  muted
                  playsInline
                  preload="metadata"
                  className="nodrag h-36 w-full rounded-lg border border-[#222c3b] bg-black object-cover"
                />
              )}

            {rawStatus === "DONE" &&
              data.nodeType === "gen_audio" &&
              Boolean(data.outputState?.preview?.voice_r2_key) && (
                <audio
                  src={getNodeMediaUrl(
                    data.episodeId,
                    data.nodeId,
                    0,
                    "audio",
                    data.outputState?.updated_at
                  )}
                  controls
                  preload="metadata"
                  className="nodrag h-9 w-full"
                />
              )}

            {previewLines.length > 0 ? (
              <div className="rounded-xl border border-[#222c3b] bg-[#0e1218] px-3 py-2 text-[12px] text-[#cbd5e1]">
                {previewLines.map((line, i) => (
                  <div key={i} className="truncate">
                    • {line}
                  </div>
                ))}
              </div>
            ) : null}
          </>
        )}
      </div>
    </div>
  );
}
