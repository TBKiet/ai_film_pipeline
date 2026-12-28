"use client";

import { useRef } from "react";
import { Magnet, ZoomIn } from "lucide-react";
import type { EditSegment } from "@/types/studio";

export interface TimelineBlock {
  segment: EditSegment;
  startCursor: number;
  endCursor: number;
}

export function LosslessTimeline({
  blocks,
  totalDurationSec,
  playheadSec,
  keyframesIndex,
  waveformPeaks,
  selectedSegmentId,
  zoom,
  snapToKeyframe,
  onZoomChange,
  onSnapChange,
  onSeek,
  onSelectSegment,
}: {
  blocks: TimelineBlock[];
  totalDurationSec: number;
  playheadSec: number;
  keyframesIndex: number[];
  waveformPeaks: number[];
  selectedSegmentId: string | null;
  zoom: number;
  snapToKeyframe: boolean;
  onZoomChange: (z: number) => void;
  onSnapChange: (enabled: boolean) => void;
  onSeek: (sec: number) => void;
  onSelectSegment: (id: string) => void;
}) {
  const trackRef = useRef<HTMLDivElement | null>(null);
  const safeTotal = Math.max(1, totalDurationSec);

  const handleTrackClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const el = trackRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    let targetSec = ratio * safeTotal;

    if (snapToKeyframe && keyframesIndex.length > 0) {
      let nearest = targetSec;
      let minDist = 0.25;
      for (const kf of keyframesIndex) {
        const dist = Math.abs(kf - targetSec);
        if (dist < minDist) {
          minDist = dist;
          nearest = kf;
        }
      }
      targetSec = nearest;
    }

    onSeek(Number(targetSec.toFixed(2)));
  };

  const rulerTicks: number[] = [];
  const tickStep = zoom >= 2.5 ? 1 : 2;
  for (let t = 0; t <= Math.ceil(safeTotal); t += tickStep) {
    rulerTicks.push(t);
  }

  return (
    <section className="rounded-2xl border border-[#222b38] bg-[#10141a] p-3.5">
      {/* Thanh công cụ Timeline */}
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-3">
          <span className="font-semibold uppercase tracking-wide text-[#e5a04b]">
            Timeline Keyframe & Sóng Âm
          </span>
          <span className="font-mono-tech text-[11px] text-[#93a0b4]">
            ◆ {keyframesIndex.length} mốc I-Frame
          </span>
        </div>

        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => onSnapChange(!snapToKeyframe)}
            className={`flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] transition ${
              snapToKeyframe
                ? "border-emerald-500/45 bg-emerald-500/15 text-emerald-300"
                : "border-[#2a3444] bg-[#151b24] text-[#93a0b4]"
            }`}
            title="Hít Playhead vào mốc I-Frame gần nhất khi cắt Lossless"
          >
            <Magnet className="h-3 w-3" />
            <span>Hít I-Frame</span>
          </button>

          <label className="flex items-center gap-2 text-[11px] text-[#93a0b4]">
            <ZoomIn className="h-3.5 w-3.5" />
            <input
              type="range"
              min={1}
              max={4}
              step={0.5}
              value={zoom}
              onChange={(e) => onZoomChange(Number(e.target.value))}
              className="w-24 accent-[#e5a04b]"
            />
            <span className="font-mono-tech w-8 text-[#eceef2]">{zoom.toFixed(1)}x</span>
          </label>
        </div>
      </div>

      {/* Vùng cuộn ngang theo mức Zoom */}
      <div className="overflow-x-auto pb-1">
        <div
          ref={trackRef}
          onClick={handleTrackClick}
          className="relative cursor-pointer select-none space-y-1.5 rounded-xl border border-[#202936] bg-[#0b0e13] p-2"
          style={{ width: `${Math.max(100, zoom * 100)}%`, minWidth: "100%" }}
        >
          {/* Tầng 1: Thước thời gian + Kim cương I-Frame */}
          <div className="relative h-5 border-b border-[#1d2633]">
            {rulerTicks.map((t) => {
              const leftPct = Math.min(100, (t / safeTotal) * 100);
              return (
                <div
                  key={t}
                  className="absolute top-0 bottom-0 flex flex-col justify-between"
                  style={{ left: `${leftPct}%` }}
                >
                  <span className="font-mono-tech -translate-x-1/2 text-[10px] text-[#7f8ea3]">
                    {t}s
                  </span>
                </div>
              );
            })}
            {keyframesIndex.map((kf, idx) => {
              const leftPct = (kf / safeTotal) * 100;
              if (leftPct < 0 || leftPct > 100) return null;
              return (
                <span
                  key={`${kf}-${idx}`}
                  className="pointer-events-none absolute bottom-[-4px] -translate-x-1/2 text-[9px] text-sky-400"
                  style={{ left: `${leftPct}%` }}
                  title={`I-Frame @ ${kf.toFixed(2)}s`}
                >
                  ◆
                </span>
              );
            })}
          </div>

          {/* Tầng 2: Các khối Phân đoạn Giữ / Bỏ */}
          <div className="relative h-10 w-full overflow-hidden rounded-lg bg-[#121720]">
            {blocks.map((block) => {
              const leftPct = (block.startCursor / safeTotal) * 100;
              const widthPct = Math.max(
                0.8,
                ((block.endCursor - block.startCursor) / safeTotal) * 100
              );
              const isSelected = block.segment.id === selectedSegmentId;
              const isKeep = block.segment.keep;

              return (
                <button
                  key={block.segment.id}
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelectSegment(block.segment.id);
                    onSeek(Number(block.startCursor.toFixed(2)));
                  }}
                  style={{
                    left: `${leftPct}%`,
                    width: `${widthPct}%`,
                    backgroundImage: isKeep
                      ? undefined
                      : "repeating-linear-gradient(45deg, rgba(244,63,94,0.28), rgba(244,63,94,0.28) 6px, rgba(15,23,42,0.5) 6px, rgba(15,23,42,0.5) 12px)",
                  }}
                  className={`absolute top-1 bottom-1 flex items-center overflow-hidden rounded-md border px-2 text-left text-[11px] font-medium transition ${
                    isKeep
                      ? "border-emerald-500/45 bg-emerald-500/20 text-emerald-100"
                      : "border-rose-500/40 text-rose-200"
                  } ${isSelected ? "ring-2 ring-[#e5a04b]" : ""}`}
                  title={`${block.segment.label} (${(block.segment.end - block.segment.start).toFixed(2)}s)`}
                >
                  <span className="truncate">{block.segment.label}</span>
                </button>
              );
            })}
          </div>

          {/* Tầng 3: Biểu đồ sóng âm Audio Waveform Peaks */}
          <div className="flex h-12 w-full items-center gap-[1px] rounded-lg bg-[#0f131a] px-1">
            {(waveformPeaks.length > 0 ? waveformPeaks : new Array(60).fill(0.1)).map(
              (peak, idx) => (
                <div
                  key={idx}
                  className="flex-1 rounded-full bg-gradient-to-t from-[#e5a04b]/40 to-[#e5a04b]"
                  style={{
                    height: `${Math.max(8, Math.round(Number(peak) * 95))}%`,
                  }}
                />
              )
            )}
          </div>

          {/* Thanh Playhead đỏ */}
          <div
            className="pointer-events-none absolute top-0 bottom-0 w-[2px] bg-rose-500 shadow-[0_0_8px_rgba(244,63,94,0.85)]"
            style={{ left: `${Math.min(100, Math.max(0, (playheadSec / safeTotal) * 100))}%` }}
          >
            <div className="absolute -top-1 -left-[5px] h-2.5 w-3 rounded-b bg-rose-500" />
          </div>
        </div>
      </div>
    </section>
  );
}
