"use client";

import { useEffect, useRef, useState } from "react";
import {
  Camera,
  ChevronLeft,
  ChevronRight,
  Pause,
  Play,
  Scissors,
} from "lucide-react";
import type { EditSegment } from "@/types/studio";

export function SafeZonePreview({
  mediaUrl,
  aspectRatio,
  showSafeZone,
  showSubtitle,
  playheadSec,
  totalDurationSec,
  isPlaying,
  activeSegment,
  safeZoneMarginV,
  onTogglePlay,
  onSeek,
  onSetIn,
  onSetOut,
  onSplit,
  onCaptureSnapshot,
  busy,
}: {
  mediaUrl: string;
  aspectRatio: "9:16" | "16:9" | "1:1";
  showSafeZone: boolean;
  showSubtitle: boolean;
  playheadSec: number;
  totalDurationSec: number;
  isPlaying: boolean;
  activeSegment: EditSegment | null;
  safeZoneMarginV: number;
  onTogglePlay: () => void;
  onSeek: (sec: number) => void;
  onSetIn: () => void;
  onSetOut: () => void;
  onSplit: () => void;
  onCaptureSnapshot: () => void;
  busy: boolean;
}) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [videoLoadFailed, setVideoLoadFailed] = useState(false);

  useEffect(() => {
    setVideoLoadFailed(false);
  }, [mediaUrl]);

  useEffect(() => {
    const vid = videoRef.current;
    if (!vid || videoLoadFailed) return;
    if (isPlaying) {
      void vid.play().catch(() => {
        // Trình duyệt có thể chặn autoplay nếu chưa tương tác
      });
    } else {
      vid.pause();
    }
  }, [isPlaying, videoLoadFailed]);

  useEffect(() => {
    const vid = videoRef.current;
    if (!vid || videoLoadFailed) return;
    if (Math.abs(vid.currentTime - playheadSec) > 0.25) {
      try {
        vid.currentTime = Math.max(0, playheadSec);
      } catch {
        // Video chưa sẵn sàng metadata
      }
    }
  }, [playheadSec, videoLoadFailed]);

  const frameAspectCls =
    aspectRatio === "9:16"
      ? "aspect-[9/16] max-h-[380px]"
      : aspectRatio === "16:9"
      ? "aspect-video max-h-[330px] w-full max-w-[560px]"
      : "aspect-square max-h-[350px]";

  const isDiscarded = activeSegment ? !activeSegment.keep : false;

  return (
    <section className="flex flex-col items-center justify-between gap-3 rounded-2xl border border-[#222b38] bg-[#0e1217] p-4">
      {/* Khung video trung tâm */}
      <div className="flex w-full flex-1 items-center justify-center">
        <div
          className={`relative overflow-hidden rounded-xl border border-[#2d3849] bg-[#07090c] shadow-2xl ${frameAspectCls}`}
        >
          {!videoLoadFailed ? (
            <video
              ref={videoRef}
              src={mediaUrl}
              playsInline
              muted
              onError={() => setVideoLoadFailed(true)}
              onTimeUpdate={(e) => {
                const t = e.currentTarget.currentTime;
                if (isPlaying) onSeek(Number(t.toFixed(2)));
              }}
              className="h-full w-full object-contain"
            />
          ) : (
            <div className="flex h-full min-h-[240px] min-w-[200px] flex-col items-center justify-center bg-gradient-to-b from-[#171d26] to-[#0c0f14] px-4 text-center">
              <span className="font-mono-tech text-lg font-semibold text-[#e5a04b]">
                {playheadSec.toFixed(2)}s
              </span>
              <span className="mt-1 text-[11px] text-[#8d9cb0]">
                {activeSegment ? activeSegment.label : "Chưa có video preview cục bộ"}
              </span>
            </div>
          )}

          {/* Nhãn cảnh báo nếu playhead đang nằm trên đoạn đã đánh dấu Bỏ */}
          {isDiscarded && (
            <div className="pointer-events-none absolute top-3 left-1/2 -translate-x-1/2 rounded-full border border-rose-400/60 bg-rose-950/85 px-3 py-0.5 text-[11px] font-semibold text-rose-200">
              Đoạn bị loại bỏ
            </div>
          )}

          {/* Lưới An Toàn TikTok / Reels 9:16 */}
          {showSafeZone && (
            <div className="pointer-events-none absolute inset-0">
              {/* 15% vùng đáy bị caption che */}
              <div className="absolute right-0 bottom-0 left-0 h-[15%] border-t border-dashed border-amber-400/70 bg-amber-500/15">
                <span className="absolute top-1 left-2 text-[9px] font-semibold uppercase tracking-wide text-amber-300">
                  Vùng Caption TikTok (15%)
                </span>
              </div>
              {/* 15% mép phải dưới bị nút tim/bình luận che */}
              <div className="absolute top-[42%] right-0 bottom-[15%] w-[15%] border-l border-dashed border-rose-400/70 bg-rose-500/15" />
            </div>
          )}

          {/* Phụ đề tiếng Việt xem trước trực tiếp */}
          {showSubtitle && activeSegment?.subtitle_vi && (
            <div
              className="pointer-events-none absolute right-[16%] left-[6%] text-center"
              style={{ bottom: `${Math.min(34, Math.max(12, Math.round(safeZoneMarginV / 4.2)))}%` }}
            >
              <span className="inline rounded bg-black/70 px-2 py-0.5 text-[12px] font-medium leading-snug text-white shadow">
                {activeSegment.subtitle_vi}
              </span>
            </div>
          )}

          <div className="pointer-events-none absolute top-2 right-2 rounded bg-black/65 px-2 py-0.5 font-mono-tech text-[10px] text-[#e5a04b]">
            {playheadSec.toFixed(2)}s / {totalDurationSec.toFixed(2)}s
          </div>
        </div>
      </div>

      {/* Thanh điều khiển LosslessCut */}
      <div className="flex w-full flex-wrap items-center justify-center gap-1.5 border-t border-[#1e2733] pt-3 text-xs">
        <button
          type="button"
          onClick={() => onSeek(Math.max(0, Number((playheadSec - 0.2).toFixed(2))))}
          className="flex items-center gap-1 rounded-lg border border-[#2a3444] bg-[#151b24] px-2.5 py-1.5 text-[#dce4f0] hover:border-[#e5a04b]/50"
          title="Lùi 0.2 giây (phím ←)"
        >
          <ChevronLeft className="h-3.5 w-3.5" />
          <span>-0.2s</span>
        </button>

        <button
          type="button"
          onClick={onTogglePlay}
          className="flex items-center gap-1.5 rounded-lg bg-[#e5a04b] px-3.5 py-1.5 font-semibold text-[#0b0d10] hover:bg-[#f0b15f]"
          title="Phát / Dừng (phím Space)"
        >
          {isPlaying ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5 fill-current" />}
          <span>{isPlaying ? "Dừng" : "Phát"}</span>
        </button>

        <button
          type="button"
          onClick={() =>
            onSeek(Math.min(totalDurationSec, Number((playheadSec + 0.2).toFixed(2))))
          }
          className="flex items-center gap-1 rounded-lg border border-[#2a3444] bg-[#151b24] px-2.5 py-1.5 text-[#dce4f0] hover:border-[#e5a04b]/50"
          title="Tiến 0.2 giây (phím →)"
        >
          <span>+0.2s</span>
          <ChevronRight className="h-3.5 w-3.5" />
        </button>

        <span className="mx-1 h-5 w-px bg-[#252e3b]" />

        <button
          type="button"
          onClick={onSetIn}
          className="rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1.5 font-medium text-emerald-200 hover:bg-emerald-500/25"
          title="Đặt điểm Vào tại Playhead (phím I)"
        >
          [ Vào (I)
        </button>
        <button
          type="button"
          onClick={onSetOut}
          className="rounded-lg border border-amber-500/40 bg-amber-500/15 px-2.5 py-1.5 font-medium text-amber-200 hover:bg-amber-500/25"
          title="Đặt điểm Ra tại Playhead (phím O)"
        >
          Ra (O) ]
        </button>
        <button
          type="button"
          onClick={onSplit}
          className="flex items-center gap-1 rounded-lg border border-sky-500/40 bg-sky-500/15 px-2.5 py-1.5 font-medium text-sky-200 hover:bg-sky-500/25"
          title="Tách đôi phân đoạn đang chọn tại Playhead"
        >
          <Scissors className="h-3.5 w-3.5" />
          <span>Tách</span>
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={onCaptureSnapshot}
          className="flex items-center gap-1 rounded-lg border border-violet-500/40 bg-violet-500/15 px-2.5 py-1.5 font-medium text-violet-200 hover:bg-violet-500/25 disabled:opacity-50"
          title="Chụp khung hình PNG độ phân giải gốc lưu vào Kho Ảnh Mẫu Style Pack"
        >
          <Camera className="h-3.5 w-3.5" />
          <span>Chụp làm Ref</span>
        </button>
      </div>
    </section>
  );
}
