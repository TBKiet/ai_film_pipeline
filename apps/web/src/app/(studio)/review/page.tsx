"use client";

import { useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  CheckCircle2,
  Circle,
  Clapperboard,
  Image as ImageIcon,
  Scissors,
} from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";

export default function ReviewGatesPage() {
  const { activeEpisode, technicalMode, approveGate } = useStudioStore();
  const [filter, setFilter] = useState<"all" | "pending_kf" | "pending_vid">("all");

  if (!activeEpisode) {
    return (
      <div className="flex flex-1 items-center justify-center p-10 text-sm text-[#8d9cb0]">
        Chưa chọn tập phim nào. Vui lòng chọn hoặc tạo tập phim ở tab 2.
      </div>
    );
  }

  const shots = activeEpisode.shots ?? [];
  const approvedKfCount = shots.filter((s) => s.is_keyframe_approved).length;
  const approvedVidCount = shots.filter((s) => s.is_video_approved).length;

  const filteredShots = shots.filter((s) => {
    if (filter === "pending_kf") return !s.is_keyframe_approved;
    if (filter === "pending_vid") return !s.is_video_approved;
    return true;
  });

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-5 py-6">
      {/* Header & tổng quan tiến độ 2 cổng */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#202936] pb-4">
        <div>
          <h1 className="font-editorial text-2xl font-bold text-[#eceef2]">
            Cổng Duyệt 1 (Ảnh) & Cổng Duyệt 2 (Video)
          </h1>
          <p className="mt-1 text-xs text-[#93a0b4]">
            Duyệt Ảnh Khung Hình Đầu trước khi chạy video để tránh tốn GPU, sau đó duyệt từng Clip Video trước khi vào Phòng Cắt Dựng.
          </p>
        </div>

        <Link
          href="/editor"
          className="flex items-center gap-2 rounded-xl border border-[#e5a04b]/50 bg-[#e5a04b]/15 px-4 py-2 text-xs font-semibold text-[#e5a04b] transition hover:bg-[#e5a04b]/25"
        >
          <Scissors className="h-4 w-4" />
          <span>Chuyển sang Phòng Cắt Dựng</span>
          <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </div>

      {/* Thẻ thống kê & bộ lọc */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-3 text-xs">
          <div className="flex items-center gap-2 rounded-xl border border-blue-500/35 bg-blue-500/10 px-3.5 py-2 text-blue-200">
            <ImageIcon className="h-4 w-4 text-blue-400" />
            <span>
              Cổng 1 — Ảnh: <strong>{approvedKfCount}/{shots.length}</strong> đã duyệt
            </span>
          </div>
          <div className="flex items-center gap-2 rounded-xl border border-orange-500/35 bg-orange-500/10 px-3.5 py-2 text-orange-200">
            <Clapperboard className="h-4 w-4 text-orange-400" />
            <span>
              Cổng 2 — Video: <strong>{approvedVidCount}/{shots.length}</strong> đã duyệt
            </span>
          </div>
        </div>

        <div className="flex items-center gap-1 rounded-lg border border-[#252e3b] bg-[#12161c] p-1 text-xs">
          {[
            { id: "all", label: "Tất cả cảnh" },
            { id: "pending_kf", label: "Chờ duyệt Ảnh" },
            { id: "pending_vid", label: "Chờ duyệt Video" },
          ].map((btn) => (
            <button
              key={btn.id}
              type="button"
              onClick={() => setFilter(btn.id as typeof filter)}
              className={`rounded-md px-2.5 py-1 transition ${
                filter === btn.id
                  ? "bg-[#222c3b] font-medium text-[#eceef2]"
                  : "text-[#8d9cb0] hover:text-[#eceef2]"
              }`}
            >
              {btn.label}
            </button>
          ))}
        </div>
      </div>

      {/* Danh sách phân cảnh */}
      {filteredShots.length === 0 ? (
        <div className="rounded-2xl border border-[#232d3b] bg-[#11151c] p-10 text-center text-sm text-[#8d9cb0]">
          Không có phân cảnh nào khớp bộ lọc. Hãy chạy khối <strong>AI Phân Cảnh</strong> trên Tab 1 trước nếu tập chưa có phân cảnh.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {filteredShots.map((shot) => (
            <article
              key={shot.id}
              className="flex flex-col justify-between rounded-2xl border border-[#252e3b] bg-[#12161c] p-4 transition hover:border-[#37465c]"
            >
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="rounded-md bg-[#1d2532] px-2 py-0.5 font-mono-tech text-[11px] font-semibold text-[#e5a04b]">
                        Cảnh {shot.shot_index}
                      </span>
                      <span className="font-mono-tech text-[11px] text-[#93a0b4]">
                        {shot.duration_sec}s · {shot.shot_type} · {shot.camera_motion}
                      </span>
                    </div>
                  </div>
                </div>

                {shot.scene_desc_vi && (
                  <p className="text-xs leading-relaxed text-[#dce4f0]">
                    {shot.scene_desc_vi}
                  </p>
                )}

                {shot.narration_line_vi && (
                  <div className="rounded-xl border border-[#222c3b] bg-[#0e1217] px-3 py-2 text-xs italic text-[#b9c6d8]">
                    “{shot.narration_line_vi}”
                  </div>
                )}

                {/* Trạng thái bản render Keyframe & Video */}
                <div className="grid grid-cols-2 gap-2 text-[11px]">
                  <div className="rounded-lg border border-[#222c3b] bg-[#151b24] px-2.5 py-2">
                    <div className="text-[#8d9cb0]">Ảnh Khung Hình Đầu</div>
                    <div className="mt-0.5 font-medium text-[#eceef2]">
                      {shot.selected_keyframe_render_id ? "Đã sinh bản render" : "Chưa có ảnh"}
                    </div>
                  </div>
                  <div className="rounded-lg border border-[#222c3b] bg-[#151b24] px-2.5 py-2">
                    <div className="text-[#8d9cb0]">Clip Video 5s</div>
                    <div className="mt-0.5 font-medium text-[#eceef2]">
                      {shot.selected_video_render_id ? "Đã sinh video" : "Chưa có video"}
                    </div>
                  </div>
                </div>

                {technicalMode && shot.compiled_image_prompt && (
                  <div className="space-y-1 rounded-lg border border-amber-500/25 bg-[#0c1015] p-2.5 text-[10px]">
                    <div className="font-semibold text-amber-300">Prompt EN biên dịch</div>
                    <div className="font-mono-tech text-[#b4c1d4]">
                      {shot.compiled_image_prompt}
                    </div>
                  </div>
                )}
              </div>

              <div className="mt-4 grid grid-cols-2 gap-2 border-t border-[#202936] pt-3">
                <button
                  type="button"
                  onClick={() =>
                    void approveGate(shot.id, "keyframe", !shot.is_keyframe_approved)
                  }
                  className={`flex items-center justify-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-medium transition ${
                    shot.is_keyframe_approved
                      ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                      : "border-[#2f3b4d] bg-[#171e28] text-[#cbd5e1] hover:border-blue-400/50"
                  }`}
                >
                  {shot.is_keyframe_approved ? (
                    <CheckCircle2 className="h-3.5 w-3.5" />
                  ) : (
                    <Circle className="h-3.5 w-3.5" />
                  )}
                  <span>{shot.is_keyframe_approved ? "Đã duyệt Ảnh" : "Duyệt Ảnh (C1)"}</span>
                </button>

                <button
                  type="button"
                  onClick={() =>
                    void approveGate(shot.id, "video", !shot.is_video_approved)
                  }
                  className={`flex items-center justify-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-medium transition ${
                    shot.is_video_approved
                      ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                      : "border-[#2f3b4d] bg-[#171e28] text-[#cbd5e1] hover:border-orange-400/50"
                  }`}
                >
                  {shot.is_video_approved ? (
                    <CheckCircle2 className="h-3.5 w-3.5" />
                  ) : (
                    <Circle className="h-3.5 w-3.5" />
                  )}
                  <span>{shot.is_video_approved ? "Đã duyệt Video" : "Duyệt Video (C2)"}</span>
                </button>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
