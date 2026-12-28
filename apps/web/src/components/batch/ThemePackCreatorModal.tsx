"use client";

import { useState } from "react";
import { Plus, Trash2, X } from "lucide-react";
import {
  createStylePack,
  createStylePackVersion,
  createTheme,
} from "@/lib/api";
import type { BriefFieldSchema } from "@/types/studio";

export function ThemePackCreatorModal({
  open,
  onClose,
  onCreated,
  onError,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: () => Promise<void>;
  onError: (msg: string) => void;
}) {
  const [slug, setSlug] = useState("");
  const [nameVi, setNameVi] = useState("");
  const [descVi, setDescVi] = useState("");
  const [guardrailsText, setGuardrailsText] = useState("watermark, blurry, modern neon");
  const [packNameVi, setPackNameVi] = useState("");
  const [triggerToken, setTriggerToken] = useState("");
  const [fields, setFields] = useState<
    Array<{ key: string; label_vi: string; type: BriefFieldSchema["type"]; optionsText: string }>
  >([
    {
      key: "boi_canh",
      label_vi: "Bối cảnh không gian",
      type: "select",
      optionsText: "Buổi sáng, Hoàng hôn, Đêm mưa",
    },
  ]);
  const [saving, setSaving] = useState(false);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!slug.trim() || !nameVi.trim()) return;
    setSaving(true);
    try {
      const schemaFields: BriefFieldSchema[] = fields
        .filter((f) => f.key.trim() && f.label_vi.trim())
        .map((f) => ({
          key: f.key.trim(),
          label_vi: f.label_vi.trim(),
          type: f.type,
          required: true,
          options:
            f.type === "select"
              ? f.optionsText
                  .split(",")
                  .map((x) => x.trim())
                  .filter(Boolean)
              : [],
        }));

      const guardrails = guardrailsText
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean);

      const theme = await createTheme({
        slug: slug.trim().toLowerCase().replace(/\s+/g, "-"),
        name_vi: nameVi.trim(),
        description_vi: descVi.trim(),
        brief_schema_json: { fields: schemaFields },
        default_guardrails_json: guardrails,
      });

      const packSlug = `${theme.slug}-pack`;
      const pack = await createStylePack({
        theme_id: theme.id,
        slug: packSlug,
        name_vi: packNameVi.trim() || `Gói Phong Cách ${theme.name_vi}`,
        description_vi: descVi.trim(),
        is_locked_ip: true,
      });

      await createStylePackVersion(pack.id, {
        version_tag: "v0.1-alpha",
        visual_config_json: {
          trigger_token: triggerToken.trim() || `${theme.slug.replace(/-/g, "_")}_style`,
          max_character_focus_pct: 20,
        },
        changelog_vi: "Khởi tạo trực tiếp từ giao diện Web (0% sửa code).",
      });

      await onCreated();
      onClose();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Không thể tạo Chủ đề mới.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm">
      <div className="flex max-h-[86vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-[#2a3444] bg-[#12161c] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[#252e3b] px-5 py-4">
          <div>
            <h2 className="font-editorial text-base font-bold text-[#eceef2]">
              Tạo Chủ Đề & Gói Phong Cách Mới (0% Hardcode)
            </h2>
            <p className="mt-0.5 text-xs text-[#93a0b4]">
              Tự định nghĩa lược đồ Form động ngay trên Web UI mà không cần sửa code hay SQL.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-[#2a3444] bg-[#181e26] p-1.5 text-[#93a0b4] hover:text-[#eceef2]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="flex-1 space-y-4 overflow-y-auto p-5 text-xs">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <label className="space-y-1">
              <span className="text-[#93a0b4]">Mã Chủ đề (slug) *</span>
              <input
                required
                value={slug}
                onChange={(e) => setSlug(e.target.value)}
                placeholder="vi-du-doi-song-pho-co"
                className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-3 py-2 text-[#eceef2]"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[#93a0b4]">Tên Chủ đề Tiếng Việt *</span>
              <input
                required
                value={nameVi}
                onChange={(e) => setNameVi(e.target.value)}
                placeholder="Đời sống phố cổ"
                className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-3 py-2 text-[#eceef2]"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[#93a0b4]">Tên Gói Phong Cách đầu tiên</span>
              <input
                value={packNameVi}
                onChange={(e) => setPackNameVi(e.target.value)}
                placeholder="Tự động đặt nếu để trống"
                className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-3 py-2 text-[#eceef2]"
              />
            </label>
            <label className="space-y-1">
              <span className="text-[#93a0b4]">Trigger Token (LoRA)</span>
              <input
                value={triggerToken}
                onChange={(e) => setTriggerToken(e.target.value)}
                placeholder="vn_custom_style"
                className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-3 py-2 font-mono-tech text-[#eceef2]"
              />
            </label>
          </div>

          <label className="block space-y-1">
            <span className="text-[#93a0b4]">Mô tả ngắn</span>
            <input
              value={descVi}
              onChange={(e) => setDescVi(e.target.value)}
              className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-3 py-2 text-[#eceef2]"
            />
          </label>

          <label className="block space-y-1">
            <span className="text-[#93a0b4]">Luật cấm mặc định (ngăn cách dấu phẩy)</span>
            <input
              value={guardrailsText}
              onChange={(e) => setGuardrailsText(e.target.value)}
              className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-3 py-2 text-[#eceef2]"
            />
          </label>

          {/* Trình dựng trường Form động */}
          <div className="space-y-2 border-t border-[#222c3b] pt-3">
            <div className="flex items-center justify-between">
              <span className="font-semibold uppercase tracking-wide text-[#e5a04b]">
                Các trường Form động (brief_schema_json)
              </span>
              <button
                type="button"
                onClick={() =>
                  setFields((prev) => [
                    ...prev,
                    { key: "", label_vi: "", type: "text", optionsText: "" },
                  ])
                }
                className="flex items-center gap-1 rounded-lg border border-[#e5a04b]/45 bg-[#e5a04b]/15 px-2.5 py-1 text-[11px] text-[#e5a04b]"
              >
                <Plus className="h-3 w-3" />
                <span>Thêm trường</span>
              </button>
            </div>

            {fields.map((f, idx) => (
              <div
                key={idx}
                className="grid grid-cols-1 gap-2 rounded-xl border border-[#222c3b] bg-[#151b24] p-2.5 md:grid-cols-12"
              >
                <input
                  value={f.key}
                  onChange={(e) =>
                    setFields((prev) =>
                      prev.map((x, i) => (i === idx ? { ...x, key: e.target.value } : x))
                    )
                  }
                  placeholder="ma_truong"
                  className="md:col-span-3 rounded border border-[#283241] bg-[#0f1319] px-2 py-1.5 font-mono-tech text-[11px] text-[#eceef2]"
                />
                <input
                  value={f.label_vi}
                  onChange={(e) =>
                    setFields((prev) =>
                      prev.map((x, i) => (i === idx ? { ...x, label_vi: e.target.value } : x))
                    )
                  }
                  placeholder="Nhãn tiếng Việt"
                  className="md:col-span-3 rounded border border-[#283241] bg-[#0f1319] px-2 py-1.5 text-[11px] text-[#eceef2]"
                />
                <select
                  value={f.type}
                  onChange={(e) =>
                    setFields((prev) =>
                      prev.map((x, i) =>
                        i === idx
                          ? { ...x, type: e.target.value as BriefFieldSchema["type"] }
                          : x
                      )
                    )
                  }
                  className="md:col-span-2 rounded border border-[#283241] bg-[#0f1319] px-2 py-1.5 text-[11px] text-[#eceef2]"
                >
                  <option value="select">Danh sách</option>
                  <option value="text">Chữ ngắn</option>
                  <option value="textarea">Đoạn văn</option>
                  <option value="number">Số</option>
                  <option value="boolean">Có/Không</option>
                </select>
                <input
                  value={f.optionsText}
                  disabled={f.type !== "select"}
                  onChange={(e) =>
                    setFields((prev) =>
                      prev.map((x, i) =>
                        i === idx ? { ...x, optionsText: e.target.value } : x
                      )
                    )
                  }
                  placeholder="Tùy chọn A, B, C"
                  className="md:col-span-3 rounded border border-[#283241] bg-[#0f1319] px-2 py-1.5 text-[11px] text-[#eceef2] disabled:opacity-40"
                />
                <button
                  type="button"
                  onClick={() =>
                    setFields((prev) => prev.filter((_, i) => i !== idx))
                  }
                  className="md:col-span-1 flex items-center justify-center rounded p-1 text-rose-300 hover:bg-rose-500/20"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>

          <div className="flex justify-end gap-2 border-t border-[#222c3b] pt-3">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-[#2a3444] bg-[#181e26] px-4 py-2 text-[#cbd5e1]"
            >
              Hủy
            </button>
            <button
              type="submit"
              disabled={saving}
              className="rounded-lg bg-[#e5a04b] px-4 py-2 font-semibold text-[#0b0d10] hover:bg-[#f0b15f] disabled:opacity-50"
            >
              {saving ? "Đang tạo..." : "Lưu Chủ Đề & Gói Phong Cách"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
