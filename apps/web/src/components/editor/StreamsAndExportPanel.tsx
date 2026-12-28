"use client";

import { Layers, Subtitles, Terminal } from "lucide-react";
import type { EditSegment, EditStream } from "@/types/studio";

const STREAM_LABELS: Record<string, string> = {
  video: "Video gốc (H.264)",
  vo: "Lời dẫn Tiếng Việt (VieNeu-TTS)",
  sfx: "Tiếng động hiện trường (MMAudio)",
  bgm: "Nhạc nền (BGM)",
  subtitle: "Phụ đề Tiếng Việt (.SRT)",
};

export function StreamsAndExportPanel({
  streams,
  selectedSegment,
  applyLut,
  grainStrength,
  safeZoneMarginV,
  jCutEnabled,
  ambientBedEnabled,
  upscale1080p,
  interpolate32fps,
  commandPreview,
  activePreviewMode,
  onToggleStream,
  onUpdateSegmentSubtitle,
  onFilterChange,
  onPreviewMode,
}: {
  streams: EditStream[];
  selectedSegment: EditSegment | null;
  applyLut: boolean;
  grainStrength: number;
  safeZoneMarginV: number;
  jCutEnabled: boolean;
  ambientBedEnabled: boolean;
  upscale1080p: boolean;
  interpolate32fps: boolean;
  commandPreview: string;
  activePreviewMode: "LOSSLESS" | "SMART_CUT" | "MASTER_RENDER";
  onToggleStream: (streamId: string) => void;
  onUpdateSegmentSubtitle: (segmentId: string, subtitleVi: string) => void;
  onFilterChange: (patch: {
    applyLut?: boolean;
    grainStrength?: number;
    safeZoneMarginV?: number;
    jCutEnabled?: boolean;
    ambientBedEnabled?: boolean;
    upscale1080p?: boolean;
    interpolate32fps?: boolean;
  }) => void;
  onPreviewMode: (mode: "LOSSLESS" | "SMART_CUT" | "MASTER_RENDER") => void;
}) {
  return (
    <aside className="flex flex-col gap-3 rounded-2xl border border-[#222b38] bg-[#10141a] p-3.5 text-xs">
      {/* Quản lý luồng Tracks */}
      <section className="space-y-2">
        <div className="flex items-center gap-1.5 font-semibold uppercase tracking-wide text-[#e5a04b]">
          <Layers className="h-3.5 w-3.5" />
          <span>Quản lý Luồng (Streams)</span>
        </div>

        <div className="space-y-1.5">
          {streams.map((st) => (
            <label
              key={st.id}
              className="flex cursor-pointer items-center justify-between gap-2 rounded-lg border border-[#222c3b] bg-[#141922] px-2.5 py-2 hover:border-[#344359]"
            >
              <div className="flex min-w-0 items-center gap-2">
                <input
                  type="checkbox"
                  checked={st.enabled}
                  onChange={() => onToggleStream(st.id)}
                  className="h-3.5 w-3.5 accent-[#e5a04b]"
                />
                <span className="truncate text-[#dce4f0]">
                  {STREAM_LABELS[st.type] ?? st.type}
                </span>
              </div>
              {st.ducking && (
                <span className="shrink-0 rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] text-amber-300">
                  Ducking
                </span>
              )}
            </label>
          ))}
        </div>
      </section>

      {/* Sửa phụ đề & LUT / Hạt phim */}
      <section className="space-y-2.5 border-t border-[#1e2733] pt-3">
        <div className="flex items-center gap-1.5 font-semibold uppercase tracking-wide text-[#e5a04b]">
          <Subtitles className="h-3.5 w-3.5" />
          <span>Phụ đề & Màu phim 35mm</span>
        </div>

        {selectedSegment ? (
          <label className="block space-y-1">
            <span className="text-[11px] text-[#93a0b4]">
              Phụ đề của {selectedSegment.label}
            </span>
            <textarea
              rows={2}
              value={selectedSegment.subtitle_vi ?? ""}
              onChange={(e) =>
                onUpdateSegmentSubtitle(selectedSegment.id, e.target.value)
              }
              placeholder="Nhập câu phụ đề tiếng Việt chuẩn dấu..."
              className="w-full rounded-lg border border-[#283241] bg-[#141922] p-2 text-xs text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
            />
          </label>
        ) : (
          <div className="text-[11px] text-[#7f8ea3]">
            Chọn 1 phân đoạn để sửa lời phụ đề.
          </div>
        )}

        <label className="flex cursor-pointer items-center justify-between rounded-lg border border-[#222c3b] bg-[#141922] px-2.5 py-2">
          <span className="text-[#dce4f0]">Áp Color LUT 35mm đồng nhất</span>
          <input
            type="checkbox"
            checked={applyLut}
            onChange={(e) => onFilterChange({ applyLut: e.target.checked })}
            className="h-3.5 w-3.5 accent-[#e5a04b]"
          />
        </label>

        <label className="block space-y-1">
          <div className="flex justify-between text-[11px] text-[#93a0b4]">
            <span>Hạt phim 35mm</span>
            <span className="font-mono-tech text-[#eceef2]">{grainStrength}</span>
          </div>
          <input
            type="range"
            min={0}
            max={15}
            value={grainStrength}
            onChange={(e) =>
              onFilterChange({ grainStrength: Number(e.target.value) })
            }
            className="w-full accent-[#e5a04b]"
          />
        </label>

        <label className="block space-y-1">
          <div className="flex justify-between text-[11px] text-[#93a0b4]">
            <span>Safe Zone MarginV (px)</span>
            <span className="font-mono-tech text-[#eceef2]">{safeZoneMarginV}px</span>
          </div>
          <input
            type="range"
            min={50}
            max={140}
            step={5}
            value={safeZoneMarginV}
            onChange={(e) =>
              onFilterChange({ safeZoneMarginV: Number(e.target.value) })
            }
            className="w-full accent-[#e5a04b]"
          />
        </label>

        <div className="space-y-1.5 border-t border-[#1e2733] pt-2.5">
          <div className="text-[11px] font-semibold uppercase tracking-wide text-[#93a0b4]">
            Hậu Kỳ Điện Ảnh
          </div>
          <label className="flex cursor-pointer items-center justify-between rounded-lg border border-[#222c3b] bg-[#141922] px-2.5 py-2">
            <span className="text-[#dce4f0]">J-cut âm thanh (0.35s)</span>
            <input
              type="checkbox"
              checked={jCutEnabled}
              onChange={(e) => onFilterChange({ jCutEnabled: e.target.checked })}
              className="h-3.5 w-3.5 accent-[#e5a04b]"
            />
          </label>
          <label className="flex cursor-pointer items-center justify-between rounded-lg border border-[#222c3b] bg-[#141922] px-2.5 py-2">
            <span className="text-[#dce4f0]">Lớp nền ambient xuyên suốt</span>
            <input
              type="checkbox"
              checked={ambientBedEnabled}
              onChange={(e) =>
                onFilterChange({ ambientBedEnabled: e.target.checked })
              }
              className="h-3.5 w-3.5 accent-[#e5a04b]"
            />
          </label>
          <label className="flex cursor-pointer items-center justify-between rounded-lg border border-[#222c3b] bg-[#141922] px-2.5 py-2">
            <span className="text-[#dce4f0]">Upscale Full HD 1080p</span>
            <input
              type="checkbox"
              checked={upscale1080p}
              onChange={(e) => onFilterChange({ upscale1080p: e.target.checked })}
              className="h-3.5 w-3.5 accent-[#e5a04b]"
            />
          </label>
          <label className="flex cursor-pointer items-center justify-between rounded-lg border border-[#222c3b] bg-[#141922] px-2.5 py-2">
            <span className="text-[#dce4f0]">Nội suy mượt 32fps</span>
            <input
              type="checkbox"
              checked={interpolate32fps}
              onChange={(e) =>
                onFilterChange({ interpolate32fps: e.target.checked })
              }
              className="h-3.5 w-3.5 accent-[#e5a04b]"
            />
          </label>
        </div>
      </section>

      {/* Hộp Lệnh FFmpeg Trực Tiếp */}
      <section className="space-y-2 border-t border-[#1e2733] pt-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5 font-semibold uppercase tracking-wide text-[#e5a04b]">
            <Terminal className="h-3.5 w-3.5" />
            <span>Lệnh FFmpeg Trực Tiếp</span>
          </div>
        </div>

        <div className="grid grid-cols-3 gap-1 text-[10px]">
          {(
            [
              { id: "LOSSLESS", label: "Lossless" },
              { id: "SMART_CUT", label: "Smart Cut" },
              { id: "MASTER_RENDER", label: "Master" },
            ] as const
          ).map((m) => (
            <button
              key={m.id}
              type="button"
              onClick={() => onPreviewMode(m.id)}
              className={`rounded-md border px-2 py-1 font-medium transition ${
                activePreviewMode === m.id
                  ? "border-[#e5a04b]/60 bg-[#e5a04b]/15 text-[#e5a04b]"
                  : "border-[#252e3b] bg-[#141922] text-[#93a0b4]"
              }`}
            >
              {m.label}
            </button>
          ))}
        </div>

        <pre className="font-mono-tech max-h-28 overflow-auto rounded-lg border border-[#202936] bg-[#0a0d12] p-2 text-[10px] leading-relaxed text-[#9fb2cb]">
          {commandPreview || "Chọn chế độ để xem câu lệnh FFmpeg minh bạch."}
        </pre>
      </section>
    </aside>
  );
}
