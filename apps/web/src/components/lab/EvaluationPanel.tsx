"use client";

import { useState } from "react";
import { CheckCircle2, Star } from "lucide-react";
import { createTuningEvaluation } from "@/lib/api";
import type { TuningEvaluationsResponse } from "@/types/studio";

const FAILURE_TAGS = [
  { id: "lai_trung_quoc", label: "Lai ngoại quốc / Kiến trúc sai" },
  { id: "sai_thoi_ky", label: "Sai thời kỳ / Đạo cụ lệch" },
  { id: "mau_khong_dong_nhat", label: "Màu không đồng nhất" },
  { id: "phu_de_sai_dau_vn", label: "Phụ đề sai dấu" },
  { id: "meo_cuoi_clip", label: "Biến dạng cuối clip AI" },
];

export function EvaluationPanel({
  data,
  onReload,
  onError,
}: {
  data: TuningEvaluationsResponse | null;
  onReload: () => Promise<void>;
  onError: (msg: string) => void;
}) {
  const [savingId, setSavingId] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<
    Record<string, { score: number; candidate: boolean; tags: string[]; notes: string }>
  >({});

  const items = data?.items ?? [];
  const summary = data?.summary;

  const getDraft = (renderId: string, existing?: (typeof items)[number]["latest_evaluation"]) => {
    return (
      drafts[renderId] ?? {
        score: existing?.rating_score ?? 4,
        candidate: existing?.is_dataset_candidate ?? false,
        tags: existing?.failure_tags_json ?? [],
        notes: existing?.notes_vi ?? "",
      }
    );
  };

  const updateDraft = (
    renderId: string,
    existing: (typeof items)[number]["latest_evaluation"],
    patch: Partial<{ score: number; candidate: boolean; tags: string[]; notes: string }>
  ) => {
    const base = getDraft(renderId, existing);
    setDrafts((prev) => ({ ...prev, [renderId]: { ...base, ...patch } }));
  };

  const handleSave = async (renderId: string, existing: (typeof items)[number]["latest_evaluation"]) => {
    const d = getDraft(renderId, existing);
    setSavingId(renderId);
    try {
      await createTuningEvaluation({
        shot_render_id: renderId,
        rating_score: d.score,
        is_dataset_candidate: d.candidate,
        failure_tags_json: d.tags,
        notes_vi: d.notes,
      });
      await onReload();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Không thể lưu đánh giá.");
    } finally {
      setSavingId(null);
    }
  };

  return (
    <div className="space-y-4">
      {summary && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4 text-xs">
          <div className="rounded-xl border border-[#252e3b] bg-[#12161c] p-3">
            <div className="text-[#8d9cb0]">Tổng bản render</div>
            <div className="mt-1 font-mono-tech text-lg font-semibold text-[#eceef2]">
              {summary.total_renders}
            </div>
          </div>
          <div className="rounded-xl border border-[#252e3b] bg-[#12161c] p-3">
            <div className="text-[#8d9cb0]">Đã chấm điểm</div>
            <div className="mt-1 font-mono-tech text-lg font-semibold text-sky-300">
              {summary.evaluated_count}
            </div>
          </div>
          <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 p-3">
            <div className="text-emerald-200/80">Ứng viên Dataset LoRA</div>
            <div className="mt-1 font-mono-tech text-lg font-semibold text-emerald-300">
              {summary.dataset_candidate_count}
            </div>
          </div>
          <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-3">
            <div className="text-amber-200/80">Điểm trung bình</div>
            <div className="mt-1 font-mono-tech text-lg font-semibold text-[#e5a04b]">
              {summary.avg_rating !== null ? `${summary.avg_rating}/5` : "—"}
            </div>
          </div>
        </div>
      )}

      {items.length === 0 ? (
        <div className="rounded-2xl border border-[#252e3b] bg-[#12161c] p-10 text-center text-sm text-[#8d9cb0]">
          Chưa có bản render nào (`KEYFRAME` / `VIDEO_FINAL`). Hãy chạy luồng Node ở Tab 1 để có dữ liệu chấm điểm.
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {items.map((item) => {
            const d = getDraft(item.shot_render_id, item.latest_evaluation);
            return (
              <div
                key={item.shot_render_id}
                className="space-y-3 rounded-2xl border border-[#252e3b] bg-[#12161c] p-4 text-xs"
              >
                <div className="flex items-center justify-between">
                  <div>
                    <span className="font-semibold text-[#eceef2]">
                      Cảnh {item.shot_index} · {item.render_stage}
                    </span>
                    {item.seed !== null && (
                      <span className="ml-2 font-mono-tech text-[10px] text-[#8d9cb0]">
                        seed {item.seed}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-0.5">
                    {[1, 2, 3, 4, 5].map((star) => (
                      <button
                        key={star}
                        type="button"
                        onClick={() => updateDraft(item.shot_render_id, item.latest_evaluation, { score: star })}
                        className="p-0.5"
                      >
                        <Star
                          className={`h-4 w-4 ${
                            star <= d.score
                              ? "fill-[#e5a04b] text-[#e5a04b]"
                              : "text-[#425066]"
                          }`}
                        />
                      </button>
                    ))}
                  </div>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {FAILURE_TAGS.map((tag) => {
                    const active = d.tags.includes(tag.id);
                    return (
                      <button
                        key={tag.id}
                        type="button"
                        onClick={() => {
                          const nextTags = active
                            ? d.tags.filter((t) => t !== tag.id)
                            : [...d.tags, tag.id];
                          updateDraft(item.shot_render_id, item.latest_evaluation, { tags: nextTags });
                        }}
                        className={`rounded-full border px-2 py-0.5 text-[10px] transition ${
                          active
                            ? "border-rose-500/55 bg-rose-500/20 text-rose-200"
                            : "border-[#2a3444] bg-[#161b23] text-[#93a0b4]"
                        }`}
                      >
                        {tag.label}
                      </button>
                    );
                  })}
                </div>

                <div className="flex items-center justify-between gap-2">
                  <label className="flex cursor-pointer items-center gap-1.5 text-[11px] text-emerald-200">
                    <input
                      type="checkbox"
                      checked={d.candidate}
                      onChange={(e) =>
                        updateDraft(item.shot_render_id, item.latest_evaluation, {
                          candidate: e.target.checked,
                        })
                      }
                      className="h-3.5 w-3.5 accent-emerald-500"
                    />
                    <span>Đưa vào Dataset LoRA</span>
                  </label>

                  <button
                    type="button"
                    disabled={savingId === item.shot_render_id}
                    onClick={() => void handleSave(item.shot_render_id, item.latest_evaluation)}
                    className="flex items-center gap-1 rounded-lg bg-[#e5a04b] px-3 py-1.5 font-semibold text-[#0b0d10] hover:bg-[#f0b15f] disabled:opacity-50"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    <span>{savingId === item.shot_render_id ? "Đang lưu..." : "Lưu đánh giá"}</span>
                  </button>
                </div>

                <input
                  value={d.notes}
                  onChange={(e) =>
                    updateDraft(item.shot_render_id, item.latest_evaluation, { notes: e.target.value })
                  }
                  placeholder="Ghi chú tinh chỉnh tiếng Việt..."
                  className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-2.5 py-1.5 text-xs text-[#eceef2]"
                />
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
