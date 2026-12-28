"use client";

import { useState } from "react";
import { BookOpen, Plus, Trash2 } from "lucide-react";
import { createOntology, deleteOntology, patchOntology } from "@/lib/api";
import type { OntologyItem } from "@/types/studio";

const CATEGORIES = [
  "LANDSCAPE",
  "ARCHITECTURE",
  "PROP",
  "COSTUME",
  "WEATHER",
  "CAMERA",
  "LIGHTING",
  "NEGATIVE_GUARDRAIL",
];

export function OntologyEditorPanel({
  versionId,
  ontologies,
  onReload,
  onError,
}: {
  versionId: string;
  ontologies: OntologyItem[];
  onReload: () => Promise<void>;
  onError: (msg: string) => void;
}) {
  const [category, setCategory] = useState("PROP");
  const [viKeyword, setViKeyword] = useState("");
  const [enExpansion, setEnExpansion] = useState("");
  const [negTerms, setNegTerms] = useState("");
  const [priority, setPriority] = useState(10);
  const [saving, setSaving] = useState(false);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!viKeyword.trim()) return;
    setSaving(true);
    try {
      await createOntology(versionId, {
        category,
        vi_keyword: viKeyword.trim(),
        en_visual_expansion: enExpansion.trim(),
        negative_terms: negTerms.trim(),
        priority,
        is_active: true,
      });
      setViKeyword("");
      setEnExpansion("");
      setNegTerms("");
      await onReload();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Không thể thêm mục Từ điển.");
    } finally {
      setSaving(false);
    }
  };

  const handleToggle = async (item: OntologyItem) => {
    try {
      await patchOntology(versionId, item.id, { is_active: !item.is_active });
      await onReload();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Không thể cập nhật trạng thái.");
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await deleteOntology(versionId, id);
      await onReload();
    } catch (err) {
      onError(err instanceof Error ? err.message : "Không thể xóa mục Từ điển.");
    }
  };

  return (
    <div className="space-y-4">
      <form
        onSubmit={(e) => void handleAdd(e)}
        className="grid grid-cols-1 gap-3 rounded-2xl border border-[#252e3b] bg-[#12161c] p-4 md:grid-cols-12"
      >
        <div className="md:col-span-2">
          <label className="mb-1 block text-[11px] text-[#93a0b4]">Nhóm</label>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-2.5 py-2 text-xs text-[#eceef2]"
          >
            {CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
        </div>

        <div className="md:col-span-2">
          <label className="mb-1 block text-[11px] text-[#93a0b4]">Từ khóa VN *</label>
          <input
            required
            value={viKeyword}
            onChange={(e) => setViKeyword(e.target.value)}
            placeholder="Ví dụ: đèn dầu cổ"
            className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-2.5 py-2 text-xs text-[#eceef2]"
          />
        </div>

        <div className="md:col-span-3">
          <label className="mb-1 block text-[11px] text-[#93a0b4]">Mô tả thị giác EN</label>
          <input
            value={enExpansion}
            onChange={(e) => setEnExpansion(e.target.value)}
            placeholder="brass kerosene lamp, warm flame..."
            className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-2.5 py-2 text-xs text-[#eceef2]"
          />
        </div>

        <div className="md:col-span-3">
          <label className="mb-1 block text-[11px] text-[#93a0b4]">Luật cấm (Negative)</label>
          <input
            value={negTerms}
            onChange={(e) => setNegTerms(e.target.value)}
            placeholder="neon, modern LED..."
            className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-2.5 py-2 text-xs text-[#eceef2]"
          />
        </div>

        <div className="flex items-end gap-2 md:col-span-2">
          <div className="w-16">
            <label className="mb-1 block text-[11px] text-[#93a0b4]">Ưu tiên</label>
            <input
              type="number"
              value={priority}
              onChange={(e) => setPriority(Number(e.target.value) || 10)}
              className="w-full rounded-lg border border-[#283241] bg-[#161b23] px-2 py-2 text-center font-mono-tech text-xs text-[#eceef2]"
            />
          </div>
          <button
            type="submit"
            disabled={saving}
            className="flex flex-1 items-center justify-center gap-1 rounded-lg bg-[#e5a04b] px-3 py-2 text-xs font-semibold text-[#0b0d10] hover:bg-[#f0b15f] disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>Thêm</span>
          </button>
        </div>
      </form>

      <section className="overflow-hidden rounded-2xl border border-[#252e3b] bg-[#12161c]">
        <div className="flex items-center gap-2 border-b border-[#202936] px-5 py-3 text-xs font-semibold uppercase tracking-wider text-[#e5a04b]">
          <BookOpen className="h-4 w-4" />
          <span>Từ Điển Văn Hóa ({ontologies.length} mục)</span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[#202936] bg-[#0f1319] text-[11px] uppercase text-[#8d9cb0]">
              <tr>
                <th className="px-4 py-2.5">Nhóm</th>
                <th className="px-4 py-2.5">Từ khóa VN</th>
                <th className="px-4 py-2.5">Mô tả thị giác EN</th>
                <th className="px-4 py-2.5">Luật cấm</th>
                <th className="px-4 py-2.5 text-center">Ưu tiên</th>
                <th className="px-4 py-2.5 text-center">Bật</th>
                <th className="px-4 py-2.5 text-right">Xóa</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1e2733]">
              {ontologies.map((item) => (
                <tr key={item.id} className={`hover:bg-[#161c25] ${item.is_active ? "" : "opacity-55"}`}>
                  <td className="px-4 py-2.5 font-mono-tech text-[11px] text-sky-300">{item.category}</td>
                  <td className="px-4 py-2.5 font-medium text-[#eceef2]">{item.vi_keyword}</td>
                  <td className="px-4 py-2.5 text-[#cbd5e1]">{item.en_visual_expansion || "—"}</td>
                  <td className="px-4 py-2.5 text-rose-300/90">{item.negative_terms || "—"}</td>
                  <td className="px-4 py-2.5 text-center font-mono-tech text-[#93a0b4]">{item.priority}</td>
                  <td className="px-4 py-2.5 text-center">
                    <input
                      type="checkbox"
                      checked={item.is_active}
                      onChange={() => void handleToggle(item)}
                      className="h-4 w-4 accent-[#e5a04b]"
                    />
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <button
                      type="button"
                      onClick={() => void handleDelete(item.id)}
                      className="rounded p-1 text-rose-300 hover:bg-rose-500/20"
                      title="Xóa mục này"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </td>
                </tr>
              ))}
              {ontologies.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-8 text-center text-[#8d9cb0]">
                    Chưa có mục từ điển nào cho phiên bản phong cách này.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
