"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Download,
  Eye,
  EyeOff,
  Grid2x2,
  RefreshCw,
  Save,
  Scissors,
  Zap,
} from "lucide-react";
import {
  captureEditorSnapshot,
  exportEditorVideo,
  fetchEditorProject,
  getEditorMediaUrl,
  initEditorProject,
  previewEditorCommand,
  saveEditorProject,
} from "@/lib/api";
import { useStudioStore } from "@/store/useStudioStore";
import { SafeZonePreview } from "@/components/editor/SafeZonePreview";
import {
  LosslessTimeline,
  type TimelineBlock,
} from "@/components/editor/LosslessTimeline";
import { StreamsAndExportPanel } from "@/components/editor/StreamsAndExportPanel";
import type {
  EditProjectItem,
  EditSegment,
  EditStream,
  ExportResponse,
} from "@/types/studio";

export default function LosslessCutEditorPage() {
  const { activeEpisode, setError } = useStudioStore();
  const [project, setProject] = useState<EditProjectItem | null>(null);
  const [segments, setSegments] = useState<EditSegment[]>([]);
  const [streams, setStreams] = useState<EditStream[]>([]);
  const [keyframesIndex, setKeyframesIndex] = useState<number[]>([]);
  const [waveformPeaks, setWaveformPeaks] = useState<number[]>([]);

  const [selectedSegmentId, setSelectedSegmentId] = useState<string | null>(null);
  const [playheadSec, setPlayheadSec] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [zoom, setZoom] = useState(1.0);
  const [snapToKeyframe, setSnapToKeyframe] = useState(true);
  const [showSafeZone, setShowSafeZone] = useState(true);
  const [aspectRatio, setAspectRatio] = useState<"9:16" | "16:9">("9:16");

  const [applyLut, setApplyLut] = useState(true);
  const [grainStrength, setGrainStrength] = useState(7);
  const [safeZoneMarginV, setSafeZoneMarginV] = useState(75);
  const [jCutEnabled, setJCutEnabled] = useState(false);
  const [ambientBedEnabled, setAmbientBedEnabled] = useState(false);
  const [upscale1080p, setUpscale1080p] = useState(false);
  const [interpolate32fps, setInterpolate32fps] = useState(false);

  const [previewMode, setPreviewMode] = useState<
    "LOSSLESS" | "SMART_CUT" | "MASTER_RENDER"
  >("SMART_CUT");
  const [commandPreview, setCommandPreview] = useState("");
  const [lastExport, setLastExport] = useState<ExportResponse | null>(null);
  const [toastVi, setToastVi] = useState<string | null>(null);
  const [mediaVersion, setMediaVersion] = useState(1);
  const [busy, setBusy] = useState(false);

  const hydrateFromProject = useCallback((proj: EditProjectItem) => {
    setProject(proj);
    const ordered = [...(proj.segments_json ?? [])].sort(
      (a, b) => a.order - b.order
    );
    setSegments(ordered);
    setStreams(proj.streams_json ?? []);
    setKeyframesIndex(proj.keyframes_index_json ?? []);
    setWaveformPeaks(proj.waveform_peaks_json ?? []);
    setSelectedSegmentId((prev) =>
      prev && ordered.some((s) => s.id === prev) ? prev : ordered[0]?.id ?? null
    );
    const vf = proj.visual_filters_json ?? {};
    const sub = proj.subtitle_style_json ?? {};
    setApplyLut(vf.apply_lut !== false);
    setGrainStrength(Number(vf.grain_strength ?? 7));
    setSafeZoneMarginV(Number(sub.safe_zone_margin_v ?? 75));
    setJCutEnabled(Number(vf.j_cut_sec ?? 0) > 0);
    setAmbientBedEnabled(Boolean(vf.enable_ambient_bed));
    setUpscale1080p(String(vf.upscale_mode ?? "NONE") === "LANCZOS_1080P");
    setInterpolate32fps(Number(vf.target_fps ?? 0) >= 24);
  }, []);

  useEffect(() => {
    if (!activeEpisode) return;
    let cancelled = false;
    fetchEditorProject(activeEpisode.id)
      .then((proj) => {
        if (!cancelled) {
          hydrateFromProject(proj);
          void previewEditorCommand(activeEpisode.id, "SMART_CUT")
            .then((p) => {
              if (!cancelled) setCommandPreview(p.ffmpeg_command);
            })
            .catch(() => undefined);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setProject(null);
          setSegments([]);
          setStreams([]);
          setKeyframesIndex([]);
          setWaveformPeaks([]);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [activeEpisode, hydrateFromProject]);

  const timelineBlocks = useMemo<TimelineBlock[]>(() => {
    let cursor = 0;
    return segments.map((seg) => {
      const dur = Math.max(0.1, Number((seg.end - seg.start).toFixed(3)));
      const startCursor = cursor;
      const endCursor = Number((cursor + dur).toFixed(3));
      cursor = endCursor;
      return { segment: seg, startCursor, endCursor };
    });
  }, [segments]);

  const totalDurationSec =
    timelineBlocks[timelineBlocks.length - 1]?.endCursor ?? 0;
  const keptDurationSec = useMemo(
    () =>
      Number(
        segments
          .filter((s) => s.keep)
          .reduce((acc, s) => acc + Math.max(0, s.end - s.start), 0)
          .toFixed(2)
      ),
    [segments]
  );
  const keptCount = segments.filter((s) => s.keep).length;

  const activeBlockAtPlayhead = useMemo(() => {
    return (
      timelineBlocks.find(
        (b) => playheadSec >= b.startCursor && playheadSec <= b.endCursor
      ) ?? timelineBlocks[0] ?? null
    );
  }, [timelineBlocks, playheadSec]);

  const selectedSegment =
    segments.find((s) => s.id === selectedSegmentId) ??
    activeBlockAtPlayhead?.segment ??
    null;

  const showSubtitle =
    streams.find((st) => st.type === "subtitle")?.enabled ?? true;

  const snapTime = useCallback(
    (sec: number) => {
      if (!snapToKeyframe || keyframesIndex.length === 0) return sec;
      let nearest = sec;
      let minDist = 0.25;
      for (const kf of keyframesIndex) {
        const d = Math.abs(kf - sec);
        if (d < minDist) {
          minDist = d;
          nearest = kf;
        }
      }
      return Number(nearest.toFixed(2));
    },
    [snapToKeyframe, keyframesIndex]
  );

  const handleSetIn = useCallback(() => {
    const block =
      timelineBlocks.find((b) => b.segment.id === selectedSegmentId) ??
      activeBlockAtPlayhead;
    if (!block) return;
    const snapped = snapTime(playheadSec);
    const localOffset = Math.max(0, snapped - block.startCursor);
    const nextStart = Number(
      Math.min(block.segment.end - 0.2, block.segment.start + localOffset).toFixed(2)
    );
    setSegments((prev) =>
      prev.map((s) => (s.id === block.segment.id ? { ...s, start: nextStart } : s))
    );
    setToastVi(`Đã đặt điểm Vào (I) cho ${block.segment.label}: ${nextStart}s`);
  }, [timelineBlocks, selectedSegmentId, activeBlockAtPlayhead, playheadSec, snapTime]);

  const handleSetOut = useCallback(() => {
    const block =
      timelineBlocks.find((b) => b.segment.id === selectedSegmentId) ??
      activeBlockAtPlayhead;
    if (!block) return;
    const snapped = snapTime(playheadSec);
    const localOffset = Math.max(0.2, snapped - block.startCursor);
    const nextEnd = Number(
      Math.max(
        block.segment.start + 0.2,
        Math.min(block.segment.end + 10, block.segment.start + localOffset)
      ).toFixed(2)
    );
    setSegments((prev) =>
      prev.map((s) => (s.id === block.segment.id ? { ...s, end: nextEnd } : s))
    );
    setToastVi(`Đã đặt điểm Ra (O) cho ${block.segment.label}: ${nextEnd}s`);
  }, [timelineBlocks, selectedSegmentId, activeBlockAtPlayhead, playheadSec, snapTime]);

  const handleSplit = useCallback(() => {
    const block =
      timelineBlocks.find((b) => b.segment.id === selectedSegmentId) ??
      activeBlockAtPlayhead;
    if (!block) return;
    const localSplit =
      block.segment.start +
      (playheadSec > block.startCursor + 0.2 && playheadSec < block.endCursor - 0.2
        ? playheadSec - block.startCursor
        : (block.segment.end - block.segment.start) / 2);
    const splitPoint = Number(localSplit.toFixed(2));
    if (
      splitPoint <= block.segment.start + 0.15 ||
      splitPoint >= block.segment.end - 0.15
    ) {
      return;
    }

    const firstHalf: EditSegment = {
      ...block.segment,
      id: `${block.segment.id}_a_${Date.now().toString().slice(-3)}`,
      label: `${block.segment.label} (A)`,
      end: splitPoint,
    };
    const secondHalf: EditSegment = {
      ...block.segment,
      id: `${block.segment.id}_b_${Date.now().toString().slice(-3)}`,
      label: `${block.segment.label} (B)`,
      start: splitPoint,
      subtitle_vi: "",
    };

    setSegments((prev) => {
      const idx = prev.findIndex((s) => s.id === block.segment.id);
      if (idx === -1) return prev;
      const next = [...prev];
      next.splice(idx, 1, firstHalf, secondHalf);
      return next.map((s, order) => ({ ...s, order }));
    });
    setSelectedSegmentId(firstHalf.id);
    setToastVi(`Đã tách đôi tại ${splitPoint}s`);
  }, [timelineBlocks, selectedSegmentId, activeBlockAtPlayhead, playheadSec]);

  // Phím tắt chuyên nghiệp kiểu LosslessCut: Space, I, O, ←, →
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement | null)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;

      if (e.code === "Space") {
        e.preventDefault();
        setIsPlaying((p) => !p);
      } else if (e.key === "i" || e.key === "I") {
        e.preventDefault();
        handleSetIn();
      } else if (e.key === "o" || e.key === "O") {
        e.preventDefault();
        handleSetOut();
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        const step = e.shiftKey ? 0.04 : 0.1;
        setPlayheadSec((t) => Math.max(0, Number((t - step).toFixed(2))));
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        const step = e.shiftKey ? 0.04 : 0.1;
        setPlayheadSec((t) =>
          Math.min(totalDurationSec, Number((t + step).toFixed(2)))
        );
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [handleSetIn, handleSetOut, totalDurationSec]);

  // Mô phỏng tiến playhead khi đang Phát
  useEffect(() => {
    if (!isPlaying) return;
    const timer = setInterval(() => {
      setPlayheadSec((t) => {
        if (t + 0.1 >= totalDurationSec) {
          setIsPlaying(false);
          return totalDurationSec;
        }
        return Number((t + 0.1).toFixed(2));
      });
    }, 100);
    return () => clearInterval(timer);
  }, [isPlaying, totalDurationSec]);

  const handleInit = async () => {
    if (!activeEpisode) return;
    setBusy(true);
    try {
      const proj = await initEditorProject(activeEpisode.id, 0.3);
      hydrateFromProject(proj);
      const prev = await previewEditorCommand(activeEpisode.id, previewMode);
      setCommandPreview(prev.ffmpeg_command);
      setMediaVersion((v) => v + 1);
      setToastVi("Đã nạp lại phân đoạn, mốc I-Frame và sóng âm từ Node Graph.");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Không thể khởi tạo Dự án Cắt Dựng."
      );
    } finally {
      setBusy(false);
    }
  };

  const handleSave = async () => {
    if (!activeEpisode) return;
    setBusy(true);
    try {
      await saveEditorProject(activeEpisode.id, {
        segments_json: segments.map((s, order) => ({ ...s, order })),
        streams_json: streams,
        visual_filters_json: {
          apply_lut: applyLut,
          grain_strength: grainStrength,
          j_cut_sec: jCutEnabled ? 0.35 : 0.0,
          enable_ambient_bed: ambientBedEnabled,
          upscale_mode: upscale1080p ? "LANCZOS_1080P" : "NONE",
          target_fps: interpolate32fps ? 32 : null,
          interpolation_mode: "BLEND",
        },
        subtitle_style_json: {
          safe_zone_margin_v: safeZoneMarginV,
          safe_zone_margin_r: 90,
          font_size: 16,
        },
        cut_mode:
          previewMode === "LOSSLESS"
            ? "LOSSLESS_KEYFRAME"
            : previewMode === "SMART_CUT"
            ? "SMART_CUT"
            : "MASTER_FILTER",
      });
      const prev = await previewEditorCommand(activeEpisode.id, previewMode);
      setCommandPreview(prev.ffmpeg_command);
      setToastVi("Đã lưu cấu hình cắt dựng không phá hủy.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể lưu dự án cắt dựng.");
    } finally {
      setBusy(false);
    }
  };

  const handlePreviewMode = async (
    mode: "LOSSLESS" | "SMART_CUT" | "MASTER_RENDER"
  ) => {
    setPreviewMode(mode);
    if (!activeEpisode) return;
    try {
      const prev = await previewEditorCommand(activeEpisode.id, mode);
      setCommandPreview(prev.ffmpeg_command);
    } catch {
      // Bỏ qua nếu chưa init
    }
  };

  const handleExport = async (mode: "LOSSLESS" | "SMART_CUT" | "MASTER_RENDER") => {
    if (!activeEpisode) return;
    setBusy(true);
    setPreviewMode(mode);
    try {
      await saveEditorProject(activeEpisode.id, {
        segments_json: segments.map((s, order) => ({ ...s, order })),
        streams_json: streams,
        visual_filters_json: {
          apply_lut: applyLut,
          grain_strength: grainStrength,
          j_cut_sec: jCutEnabled ? 0.35 : 0.0,
          enable_ambient_bed: ambientBedEnabled,
          upscale_mode: upscale1080p ? "LANCZOS_1080P" : "NONE",
          target_fps: interpolate32fps ? 32 : null,
          interpolation_mode: "BLEND",
        },
        subtitle_style_json: {
          safe_zone_margin_v: safeZoneMarginV,
          safe_zone_margin_r: 90,
          font_size: 16,
        },
        cut_mode:
          mode === "LOSSLESS"
            ? "LOSSLESS_KEYFRAME"
            : mode === "SMART_CUT"
            ? "SMART_CUT"
            : "MASTER_FILTER",
      });
      const res = await exportEditorVideo(activeEpisode.id, mode, aspectRatio);
      setLastExport(res);
      setCommandPreview(res.ffmpeg_command_used);
      setMediaVersion((v) => v + 1);
      setToastVi(
        `Đã xuất xong bản ${res.export_mode} trong ${res.render_time_ms} ms!`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Xuất video thất bại.");
    } finally {
      setBusy(false);
    }
  };

  const handleCaptureSnapshot = async () => {
    if (!activeEpisode) return;
    setBusy(true);
    try {
      const snap = await captureEditorSnapshot(activeEpisode.id, {
        timestamp_sec: playheadSec,
        source_video_path: activeBlockAtPlayhead?.segment.source_path ?? null,
        save_to_style_pack: true,
        asset_name_vi: `Ảnh mẫu tại ${playheadSec.toFixed(1)}s`,
      });
      setToastVi(`Đã chụp & lưu vào Kho Ảnh Mẫu Style Pack: ${snap.r2_key}`);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Không thể chụp khung hình."
      );
    } finally {
      setBusy(false);
    }
  };

  const moveSegment = (index: number, delta: -1 | 1) => {
    setSegments((prev) => {
      const target = index + delta;
      if (target < 0 || target >= prev.length) return prev;
      const next = [...prev];
      const [item] = next.splice(index, 1);
      next.splice(target, 0, item);
      return next.map((s, order) => ({ ...s, order }));
    });
  };

  const toggleKeepSegment = (id: string) => {
    setSegments((prev) =>
      prev.map((s) => (s.id === id ? { ...s, keep: !s.keep } : s))
    );
  };

  if (!activeEpisode) {
    return (
      <div className="flex flex-1 items-center justify-center p-10 text-sm text-[#8d9cb0]">
        Vui lòng chọn một tập phim để mở Phòng Cắt Dựng Kiểu LosslessCut.
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3 p-4">
      {/* Thanh công cụ trên cùng */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[#222b38] bg-[#10141a] px-4 py-2.5 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <span className="font-editorial text-sm font-bold text-[#eceef2]">
            Phòng Cắt Dựng LosslessCut
          </span>
          <span className="rounded-full border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-0.5 font-mono-tech text-[11px] text-emerald-200">
            Giữ {keptCount}/{segments.length} đoạn · {keptDurationSec}s
          </span>
          <span className="hidden xl:inline text-[11px] text-[#7f8ea3]">
            Phím tắt: Space · I · O · ←/→
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setShowSafeZone((v) => !v)}
            className={`flex items-center gap-1 rounded-lg border px-2.5 py-1.5 font-medium transition ${
              showSafeZone
                ? "border-amber-500/50 bg-amber-500/15 text-amber-300"
                : "border-[#2a3444] bg-[#151b24] text-[#93a0b4]"
            }`}
          >
            <Grid2x2 className="h-3.5 w-3.5" />
            <span>Lưới TikTok</span>
          </button>

          <select
            value={aspectRatio}
            onChange={(e) => setAspectRatio(e.target.value as "9:16" | "16:9")}
            className="rounded-lg border border-[#2a3444] bg-[#151b24] px-2 py-1.5 text-xs text-[#eceef2]"
          >
            <option value="9:16">9:16 Dọc</option>
            <option value="16:9">16:9 Ngang (Nền mờ)</option>
          </select>

          <button
            type="button"
            disabled={busy}
            onClick={() => void handleInit()}
            className="flex items-center gap-1 rounded-lg border border-[#2a3444] bg-[#151b24] px-2.5 py-1.5 text-[#dce4f0] hover:border-[#e5a04b]/50 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
            <span>Nạp từ Graph</span>
          </button>

          {project && (
            <>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleSave()}
                className="flex items-center gap-1 rounded-lg border border-[#2f3b4d] bg-[#181e26] px-2.5 py-1.5 text-[#eceef2] hover:border-[#e5a04b]/50 disabled:opacity-50"
              >
                <Save className="h-3.5 w-3.5" />
                <span>Lưu</span>
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleExport("LOSSLESS")}
                className="flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
              >
                <Zap className="h-3.5 w-3.5" />
                <span>Lossless</span>
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleExport("SMART_CUT")}
                className="flex items-center gap-1 rounded-lg bg-sky-600 px-3 py-1.5 font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
              >
                <Scissors className="h-3.5 w-3.5" />
                <span>Smart Cut</span>
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleExport("MASTER_RENDER")}
                className="flex items-center gap-1 rounded-lg bg-[#e5a04b] px-3 py-1.5 font-semibold text-[#0b0d10] hover:bg-[#f0b15f] disabled:opacity-50"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Master -14 LUFS</span>
              </button>
            </>
          )}
        </div>
      </div>

      {toastVi && (
        <div className="flex items-center justify-between rounded-xl border border-emerald-500/35 bg-emerald-500/10 px-3.5 py-2 text-xs text-emerald-100">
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

      {!project ? (
        <div className="rounded-2xl border border-[#232d3b] bg-[#11151c] p-12 text-center text-sm text-[#8d9cb0]">
          Chưa có dự án cắt dựng cho tập này. Hãy chạy Bảng Luồng ở Tab 1 rồi bấm{" "}
          <strong>Nạp từ Graph</strong> ở thanh trên.
        </div>
      ) : (
        <>
          {/* Bố cục 3 cột phía trên: Danh sách Phân đoạn | Khung Xem Trước | Streams & Console */}
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-[270px_1fr_310px]">
            {/* Cột trái: Danh sách phân đoạn không phá hủy */}
            <aside className="flex max-h-[470px] flex-col rounded-2xl border border-[#222b38] bg-[#10141a] p-3">
              <div className="mb-2.5 text-xs font-semibold uppercase tracking-wide text-[#e5a04b]">
                Danh sách Phân đoạn ({segments.length})
              </div>
              <div className="flex-1 space-y-2 overflow-y-auto pr-1">
                {segments.map((seg, idx) => {
                  const selected = seg.id === selectedSegmentId;
                  return (
                    <div
                      key={seg.id}
                      onClick={() => setSelectedSegmentId(seg.id)}
                      className={`cursor-pointer rounded-xl border p-2.5 text-xs transition ${
                        selected
                          ? "border-[#e5a04b] bg-[#e5a04b]/10"
                          : seg.keep
                          ? "border-[#222c3b] bg-[#141922] hover:border-[#344359]"
                          : "border-rose-500/35 bg-rose-950/20 opacity-75"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div
                            className={`truncate font-semibold ${
                              seg.keep ? "text-[#eceef2]" : "line-through text-rose-200"
                            }`}
                          >
                            {seg.label}
                          </div>
                          <div className="font-mono-tech text-[10px] text-[#93a0b4]">
                            {seg.start.toFixed(2)}s → {seg.end.toFixed(2)}s (
                            {(seg.end - seg.start).toFixed(2)}s)
                          </div>
                        </div>

                        <div className="flex items-center gap-0.5">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              moveSegment(idx, -1);
                            }}
                            disabled={idx === 0}
                            className="rounded p-1 text-[#93a0b4] hover:bg-[#1e2733] hover:text-[#eceef2] disabled:opacity-30"
                            title="Đẩy lên trên"
                          >
                            <ArrowUp className="h-3 w-3" />
                          </button>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              moveSegment(idx, 1);
                            }}
                            disabled={idx === segments.length - 1}
                            className="rounded p-1 text-[#93a0b4] hover:bg-[#1e2733] hover:text-[#eceef2] disabled:opacity-30"
                            title="Đẩy xuống dưới"
                          >
                            <ArrowDown className="h-3 w-3" />
                          </button>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              toggleKeepSegment(seg.id);
                            }}
                            className={`rounded p-1 transition ${
                              seg.keep
                                ? "text-emerald-300 hover:bg-emerald-500/20"
                                : "text-rose-300 hover:bg-rose-500/20"
                            }`}
                            title={seg.keep ? "Đánh dấu Bỏ đoạn này" : "Giữ lại đoạn này"}
                          >
                            {seg.keep ? (
                              <Eye className="h-3.5 w-3.5" />
                            ) : (
                              <EyeOff className="h-3.5 w-3.5" />
                            )}
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </aside>

            {/* Cột giữa: Khung xem trước + Safe Zone TikTok */}
            <SafeZonePreview
              mediaUrl={getEditorMediaUrl(activeEpisode.id, mediaVersion)}
              aspectRatio={aspectRatio}
              showSafeZone={showSafeZone}
              showSubtitle={showSubtitle}
              playheadSec={playheadSec}
              totalDurationSec={totalDurationSec}
              isPlaying={isPlaying}
              activeSegment={activeBlockAtPlayhead?.segment ?? null}
              safeZoneMarginV={safeZoneMarginV}
              onTogglePlay={() => setIsPlaying((p) => !p)}
              onSeek={setPlayheadSec}
              onSetIn={handleSetIn}
              onSetOut={handleSetOut}
              onSplit={handleSplit}
              onCaptureSnapshot={() => void handleCaptureSnapshot()}
              busy={busy}
            />

            {/* Cột phải: Quản lý Streams & Lệnh FFmpeg */}
            <StreamsAndExportPanel
              streams={streams}
              selectedSegment={selectedSegment}
              applyLut={applyLut}
              grainStrength={grainStrength}
              safeZoneMarginV={safeZoneMarginV}
              jCutEnabled={jCutEnabled}
              ambientBedEnabled={ambientBedEnabled}
              upscale1080p={upscale1080p}
              interpolate32fps={interpolate32fps}
              commandPreview={commandPreview}
              activePreviewMode={previewMode}
              onToggleStream={(sid) =>
                setStreams((prev) =>
                  prev.map((st) =>
                    st.id === sid ? { ...st, enabled: !st.enabled } : st
                  )
                )
              }
              onUpdateSegmentSubtitle={(segId, subVi) =>
                setSegments((prev) =>
                  prev.map((s) =>
                    s.id === segId ? { ...s, subtitle_vi: subVi } : s
                  )
                )
              }
              onFilterChange={(patch) => {
                if (patch.applyLut !== undefined) setApplyLut(patch.applyLut);
                if (patch.grainStrength !== undefined)
                  setGrainStrength(patch.grainStrength);
                if (patch.safeZoneMarginV !== undefined)
                  setSafeZoneMarginV(patch.safeZoneMarginV);
                if (patch.jCutEnabled !== undefined)
                  setJCutEnabled(patch.jCutEnabled);
                if (patch.ambientBedEnabled !== undefined)
                  setAmbientBedEnabled(patch.ambientBedEnabled);
                if (patch.upscale1080p !== undefined)
                  setUpscale1080p(patch.upscale1080p);
                if (patch.interpolate32fps !== undefined)
                  setInterpolate32fps(patch.interpolate32fps);
              }}
              onPreviewMode={(m) => void handlePreviewMode(m)}
            />
          </div>

          {/* Đáy toàn chiều rộng: Timeline Zoomable 1x-4x + I-Frames + Waveform */}
          <LosslessTimeline
            blocks={timelineBlocks}
            totalDurationSec={totalDurationSec}
            playheadSec={playheadSec}
            keyframesIndex={keyframesIndex}
            waveformPeaks={waveformPeaks}
            selectedSegmentId={selectedSegmentId}
            zoom={zoom}
            snapToKeyframe={snapToKeyframe}
            onZoomChange={setZoom}
            onSnapChange={setSnapToKeyframe}
            onSeek={setPlayheadSec}
            onSelectSegment={setSelectedSegmentId}
          />

          {lastExport && (
            <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-100">
              Bản xuất gần nhất: <strong>{lastExport.export_mode}</strong> ({lastExport.duration_sec}s ·{" "}
              {lastExport.render_time_ms} ms
              {lastExport.measured_lufs !== null
                ? ` · ${lastExport.measured_lufs} LUFS`
                : ""}
              ) — <code className="font-mono-tech text-[11px]">{lastExport.output_video_r2_key}</code>
            </div>
          )}
        </>
      )}
    </div>
  );
}
