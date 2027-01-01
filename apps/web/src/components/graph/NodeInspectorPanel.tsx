"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  ArrowDownToLine,
  ArrowUpFromLine,
  CheckCircle2,
  ExternalLink,
  FolderOpen,
  Maximize2,
  Minimize2,
  PanelRightClose,
  PanelRightOpen,
  Play,
  RotateCcw,
  Save,
  Sliders,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import {
  fetchEpisodeAssets,
  getNodeMediaUrl,
  resolveApiUrl,
  uploadEpisodeAsset,
} from "@/lib/api";
import { useStudioStore } from "@/store/useStudioStore";
import { PORT_HEX_FALLBACK } from "@/components/graph/StudioNodeCard";
import type { EpisodeAssetItem } from "@/types/studio";

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const res = String(reader.result ?? "");
      const idx = res.indexOf(",");
      resolve(idx >= 0 ? res.slice(idx + 1) : res);
    };
    reader.onerror = () => reject(new Error("Không thể đọc tệp đã chọn."));
    reader.readAsDataURL(file);
  });
}

function getRefThumb(episodeId: string, rawKey: string): string | null {
  const clean = rawKey.trim();
  if (!clean) return null;
  if (clean.startsWith("http://") || clean.startsWith("https://")) return clean;
  const marker = "/uploads/ref/";
  const idx = clean.indexOf(marker);
  if (idx >= 0) {
    const filename = clean.slice(idx + marker.length).split("/")[0];
    if (filename) {
      return resolveApiUrl(
        `/episodes/${episodeId}/assets/files/ref/${encodeURIComponent(filename)}`
      );
    }
  }
  return null;
}

export function NodeInspectorPanel({
  onDeleteNode,
  collapsed = false,
  onToggleCollapse,
}: {
  onDeleteNode: (nodeId: string) => void;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
}) {
  const {
    activeEpisode,
    dagCatalog,
    stylePacks,
    themes,
    selectedNodeId,
    technicalMode,
    runningGraph,
    persistGraph,
    refreshActiveEpisode,
    runNode,
    setError,
  } = useStudioStore();

  const node =
    activeEpisode?.dag_graph_json.nodes.find((n) => n.id === selectedNodeId) ??
    null;
  const catalogItem = node && dagCatalog ? dagCatalog.nodes[node.type] : null;
  const outState =
    node && activeEpisode
      ? activeEpisode.dag_node_outputs_json[node.id]
      : undefined;

  const [labelVi, setLabelVi] = useState("");
  const [configDraft, setConfigDraft] = useState<Record<string, unknown>>({});
  const [rawJsonDraft, setRawJsonDraft] = useState("{}");
  const [jsonErrorVi, setJsonErrorVi] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [activeClipIdx, setActiveClipIdx] = useState(0);
  const [scriptExpanded, setScriptExpanded] = useState(false);

  const [uploadingRef, setUploadingRef] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [hubRefs, setHubRefs] = useState<EpisodeAssetItem[]>([]);
  const refFileInput = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    setActiveClipIdx(0);
    setPickerOpen(false);
    setScriptExpanded(false);
    if (!node) return;
    setLabelVi(node.label_vi ?? catalogItem?.label_vi ?? "");
    const cfg = node.config ?? {};
    setConfigDraft({ ...cfg });
    setRawJsonDraft(JSON.stringify(cfg, null, 2));
    setJsonErrorVi(null);
  }, [node?.id, node?.label_vi, node?.config, catalogItem?.label_vi]);

  if (collapsed) {
    return (
      <aside className="flex h-full flex-col items-center border-l border-[#202936] bg-[#10141a] py-3">
        <button
          type="button"
          onClick={onToggleCollapse}
          className="rounded-lg border border-[#2a3444] bg-[#141922] p-2 text-[#e5a04b] transition hover:bg-[#1d2532]"
          title="Mở rộng cột cấu hình"
        >
          <PanelRightOpen className="h-4 w-4" />
        </button>
      </aside>
    );
  }

  if (!activeEpisode || !node || !catalogItem) {
    return (
      <aside className="flex h-full flex-col border-l border-[#202936] bg-[#10141a] p-5">
        <div className="mb-4 flex justify-end">
          {onToggleCollapse && (
            <button
              type="button"
              onClick={onToggleCollapse}
              className="rounded-lg border border-[#2a3444] bg-[#141922] p-1.5 text-[#93a0b4] hover:text-[#eceef2]"
              title="Thu gọn cột cấu hình"
            >
              <PanelRightClose className="h-4 w-4" />
            </button>
          )}
        </div>
        <div className="my-auto text-center text-[13px] leading-relaxed text-[#8d9cb0]">
          Bấm chọn một khối trên Bảng Luồng để xem 3 tầng:<br />
          <strong className="text-[#cbd5e1]">Input đang nhận → Cấu hình → Output sinh ra</strong>.
        </div>
      </aside>
    );
  }

  const incomingEdges = activeEpisode.dag_graph_json.edges.filter(
    (e) => e.target === node.id
  );

  const handleSaveConfig = async () => {
    let nextConfig = configDraft;
    if (technicalMode) {
      try {
        nextConfig = JSON.parse(rawJsonDraft) as Record<string, unknown>;
        setJsonErrorVi(null);
      } catch {
        setJsonErrorVi("JSON cấu hình không hợp lệ, vui lòng kiểm tra lại cú pháp.");
        return;
      }
    }

    setSaving(true);
    const updatedGraph = {
      ...activeEpisode.dag_graph_json,
      nodes: activeEpisode.dag_graph_json.nodes.map((n) =>
        n.id === node.id ? { ...n, label_vi: labelVi, config: nextConfig } : n
      ),
    };
    await persistGraph(updatedGraph);
    setSaving(false);
  };

  const setField = (key: string, value: unknown) => {
    const next = { ...configDraft, [key]: value };
    setConfigDraft(next);
    setRawJsonDraft(JSON.stringify(next, null, 2));
  };

  const refKeys = Array.isArray(configDraft.ref_r2_keys)
    ? (configDraft.ref_r2_keys as string[]).map(String).filter(Boolean)
    : [];

  const handleUploadRefFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadingRef(true);
    try {
      const b64 = await fileToBase64(file);
      await uploadEpisodeAsset(activeEpisode.id, {
        category: "ref",
        filename: file.name,
        content_base64: b64,
        attach_to_ref_node: true,
      });
      await refreshActiveEpisode();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Tải ảnh mẫu thất bại.");
    } finally {
      setUploadingRef(false);
      if (refFileInput.current) refFileInput.current.value = "";
    }
  };

  const handleOpenRefPicker = async () => {
    const nextOpen = !pickerOpen;
    setPickerOpen(nextOpen);
    if (nextOpen) {
      try {
        const assets = await fetchEpisodeAssets(activeEpisode.id);
        setHubRefs(
          assets.items.filter((i) => i.category === "ref" || i.category === "image")
        );
      } catch {
        setHubRefs([]);
      }
    }
  };

  const addRefKey = (val: string) => {
    if (!val.trim() || refKeys.includes(val.trim())) return;
    setField("ref_r2_keys", [...refKeys, val.trim()]);
  };

  const removeRefKey = (idx: number) => {
    setField(
      "ref_r2_keys",
      refKeys.filter((_, i) => i !== idx)
    );
  };

  const allVersions = stylePacks.flatMap((pack) => {
    const theme = themes.find((t) => t.id === pack.theme_id);
    return pack.versions.map((ver) => ({
      id: ver.id,
      packName: pack.name_vi,
      packDesc: pack.description_vi,
      themeName: theme?.name_vi ?? "Chủ đề",
      versionTag: ver.version_tag,
      status: ver.status,
      label: `${pack.name_vi} — ${ver.version_tag} (${ver.status})`,
    }));
  });

  const selectedStyleMeta =
    node.type === "stylepack"
      ? allVersions.find((v) => v.id === String(configDraft.style_pack_version_id ?? "")) ??
        null
      : null;

  const scriptText = String(configDraft.raw_script_vi ?? "");
  const scriptWordCount = scriptText.trim().split(/\s+/).filter(Boolean).length;
  const scriptPacingLabel =
    scriptWordCount === 0
      ? "Chưa có lời dẫn"
      : scriptWordCount < 30
      ? "Hơi ngắn (~<15s)"
      : scriptWordCount <= 52
      ? "Lý tưởng 15–20 giây"
      : "Hơi dài (>20s)";
  const scriptPacingCls =
    scriptWordCount === 0
      ? "text-[#93a0b4]"
      : scriptWordCount < 30
      ? "text-amber-300"
      : scriptWordCount <= 52
      ? "text-emerald-300"
      : "text-orange-300";

  return (
    <aside className="flex h-full flex-col overflow-hidden border-l border-[#202936] bg-[#10141a]">
      {/* Header */}
      <div className="flex items-center justify-between gap-2 border-b border-[#202936] px-4 py-3">
        <div className="min-w-0">
          <div className="truncate text-[15px] font-bold text-[#eceef2]">
            {node.label_vi || catalogItem.label_vi}
          </div>
          <div className="text-[12px] text-[#93a0b4]">
            {catalogItem.category_vi}
            {technicalMode ? ` · ${node.id}` : ""}
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          <button
            type="button"
            onClick={() => onDeleteNode(node.id)}
            className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-1.5 text-rose-300 transition hover:bg-rose-500/20"
            title="Xóa khối này khỏi Bảng Luồng"
          >
            <Trash2 className="h-4 w-4" />
          </button>
          {onToggleCollapse && (
            <button
              type="button"
              onClick={onToggleCollapse}
              className="rounded-lg border border-[#2a3444] bg-[#141922] p-1.5 text-[#93a0b4] hover:text-[#eceef2]"
              title="Thu gọn cột cấu hình"
            >
              <PanelRightClose className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      {/* 3 tầng Inspector */}
      <div className="flex-1 space-y-5 overflow-y-auto p-4 text-[13px]">
        {/* TẦNG 1: INPUT ĐANG NHẬN */}
        <section className="space-y-2.5">
          <div className="flex items-center gap-1.5 text-[12px] font-bold uppercase tracking-wide text-[#e5a04b]">
            <ArrowDownToLine className="h-4 w-4" />
            <span>1. Đầu Vào Đang Nhận</span>
          </div>

          {catalogItem.inputs.length === 0 ? (
            <div className="rounded-xl border border-[#222c3b] bg-[#141922] px-3.5 py-2.5 text-[13px] text-[#94a3b8]">
              Đây là khối đầu vào (không nhận dây nối từ khối trước).
            </div>
          ) : (
            <div className="space-y-2">
              {catalogItem.inputs.map((port) => {
                const matched = incomingEdges.filter(
                  (e) => e.targetHandle === port.handle
                );
                const missingRequired = port.required && matched.length === 0;
                return (
                  <div
                    key={port.handle}
                    className={`rounded-xl border px-3 py-2.5 ${
                      missingRequired
                        ? "border-rose-500/45 bg-rose-950/25"
                        : "border-[#222c3b] bg-[#141922]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span
                          className="h-3 w-3 rounded-full"
                          style={{ background: PORT_HEX_FALLBACK[port.port_type] }}
                        />
                        <span className="font-semibold text-[#eceef2]">
                          {port.label_vi}
                          {port.required ? <span className="text-rose-400"> *</span> : null}
                        </span>
                      </div>
                      <span
                        className={`text-[11px] font-medium ${
                          matched.length > 0
                            ? "text-emerald-300"
                            : missingRequired
                            ? "text-rose-300"
                            : "text-[#8d9cb0]"
                        }`}
                      >
                        {matched.length > 0
                          ? `Đã nối (${matched.length})`
                          : missingRequired
                          ? "Thiếu dây"
                          : "Tùy chọn"}
                      </span>
                    </div>
                    {matched.length > 0 && (
                      <div className="mt-1 space-y-0.5 text-[12px] text-[#9fb0c7]">
                        {matched.map((edge) => {
                          const srcNode = activeEpisode.dag_graph_json.nodes.find(
                            (n) => n.id === edge.source
                          );
                          return (
                            <div key={edge.id} className="truncate">
                              ← {srcNode?.label_vi ?? edge.source}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* TẦNG 2: CẤU HÌNH KHỐI */}
        <section className="space-y-3 border-t border-[#202936] pt-4">
          <div className="flex items-center gap-1.5 text-[12px] font-bold uppercase tracking-wide text-[#e5a04b]">
            <Sliders className="h-4 w-4" />
            <span>2. Cấu Hình Khối</span>
          </div>

          <label className="block space-y-1.5">
            <span className="text-[12px] font-medium text-[#9fb0c7]">Tên hiển thị</span>
            <input
              type="text"
              value={labelVi}
              onChange={(e) => setLabelVi(e.target.value)}
              className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
            />
          </label>

          {node.type === "script" && (
            <>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">Tiêu đề tập</span>
                <input
                  type="text"
                  value={String(configDraft.title_vi ?? "")}
                  onChange={(e) => setField("title_vi", e.target.value)}
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                />
              </label>
              <label className="block space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[12px] font-medium text-[#9fb0c7]">
                    Kịch bản & lời dẫn (Tiếng Việt)
                  </span>
                  <button
                    type="button"
                    onClick={() => setScriptExpanded((v) => !v)}
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-[#e5a04b] hover:underline"
                  >
                    {scriptExpanded ? (
                      <>
                        <Minimize2 className="h-3 w-3" /> Thu gọn
                      </>
                    ) : (
                      <>
                        <Maximize2 className="h-3 w-3" /> Mở rộng
                      </>
                    )}
                  </button>
                </div>
                <textarea
                  rows={scriptExpanded ? 14 : 6}
                  value={scriptText}
                  onChange={(e) => setField("raw_script_vi", e.target.value)}
                  placeholder="Mô tả mạch hình ảnh & lời dẫn tiếng Việt 3–4 phân cảnh..."
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2.5 text-[13px] leading-relaxed text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                />
                <div className={`font-mono-tech text-[11px] ${scriptPacingCls}`}>
                  {scriptWordCount} từ · {scriptPacingLabel}
                </div>
              </label>
            </>
          )}

          {node.type === "stylepack" && (
            <>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">
                  Chọn Gói Phong Cách
                </span>
                <select
                  value={String(configDraft.style_pack_version_id ?? "")}
                  onChange={(e) => setField("style_pack_version_id", e.target.value)}
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                >
                  {allVersions.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.label}
                    </option>
                  ))}
                </select>
              </label>

              {selectedStyleMeta && (
                <div className="space-y-2 rounded-xl border border-[#253042] bg-[#121720] p-3 text-[12px]">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[#eceef2]">
                      {selectedStyleMeta.themeName}
                    </span>
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                        selectedStyleMeta.status === "GOLDEN"
                          ? "border-emerald-500/45 bg-emerald-500/15 text-emerald-300"
                          : "border-amber-500/45 bg-amber-500/15 text-amber-200"
                      }`}
                    >
                      {selectedStyleMeta.versionTag} · {selectedStyleMeta.status}
                    </span>
                  </div>
                  {selectedStyleMeta.packDesc && (
                    <p className="text-[12px] leading-snug text-[#94a3b8]">
                      {selectedStyleMeta.packDesc}
                    </p>
                  )}
                  <Link
                    href="/lab"
                    className="inline-flex items-center gap-1 font-semibold text-[#e5a04b] hover:underline"
                  >
                    <span>Mở Phòng Phong Cách &amp; Lab</span>
                    <ExternalLink className="h-3 w-3" />
                  </Link>
                </div>
              )}

              <label className="block space-y-1.5">
                <div className="flex justify-between text-[12px] text-[#9fb0c7]">
                  <span>Độ đậm chất Việt Nam (LoRA)</span>
                  <span className="font-mono-tech font-semibold text-[#eceef2]">
                    {Math.round(Number(configDraft.lora_strength ?? 0.85) * 100)}%
                  </span>
                </div>
                <input
                  type="range"
                  min={0.2}
                  max={1.2}
                  step={0.05}
                  value={Number(configDraft.lora_strength ?? 0.85)}
                  onChange={(e) => setField("lora_strength", Number(e.target.value))}
                  className="w-full accent-[#e5a04b]"
                />
              </label>
            </>
          )}

          {node.type === "prompt_card" && (
            <label className="block space-y-1.5">
              <span className="text-[12px] font-medium text-[#9fb0c7]">
                Mô tả cảnh / Ghi chú đạo diễn
              </span>
              <textarea
                rows={4}
                value={String(configDraft.scene_desc_vi ?? "")}
                onChange={(e) => setField("scene_desc_vi", e.target.value)}
                className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
              />
            </label>
          )}

          {node.type === "ref_image" && (
            <div className="space-y-3">
              <input
                ref={refFileInput}
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(e) => void handleUploadRefFile(e)}
              />
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  disabled={uploadingRef}
                  onClick={() => refFileInput.current?.click()}
                  className="flex items-center justify-center gap-1.5 rounded-xl border border-[#e5a04b]/50 bg-[#e5a04b]/15 px-3 py-2 text-[12px] font-semibold text-[#e5a04b] transition hover:bg-[#e5a04b]/25 disabled:opacity-50"
                >
                  <Upload className="h-3.5 w-3.5" />
                  <span>{uploadingRef ? "Đang tải..." : "Tải ảnh từ máy"}</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleOpenRefPicker()}
                  className="flex items-center justify-center gap-1.5 rounded-xl border border-[#2f3b4d] bg-[#161c26] px-3 py-2 text-[12px] font-medium text-[#cbd5e1] transition hover:border-sky-500/50 hover:text-sky-200"
                >
                  <FolderOpen className="h-3.5 w-3.5" />
                  <span>Từ Kho Tài Nguyên</span>
                </button>
              </div>

              {pickerOpen && (
                <div className="max-h-48 space-y-1.5 overflow-y-auto rounded-xl border border-[#2a3444] bg-[#0d1117] p-2.5">
                  <div className="text-[11px] font-semibold text-[#94a3b8]">
                    Chọn ảnh có sẵn trong Kho:
                  </div>
                  {hubRefs.length === 0 ? (
                    <div className="text-[11px] text-[#7f8ea3]">
                      Chưa có ảnh nào trong Kho Tài Nguyên.
                    </div>
                  ) : (
                    hubRefs.map((item) => {
                      const val = item.local_path ?? item.r2_key ?? "";
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => {
                            addRefKey(val);
                            setPickerOpen(false);
                          }}
                          className="flex w-full items-center gap-2 rounded-lg border border-[#222c3b] bg-[#141922] px-2 py-1.5 text-left text-[12px] text-[#e2e8f0] hover:border-[#e5a04b]/50"
                        >
                          {item.url && (
                            <img
                              src={resolveApiUrl(item.url)}
                              alt={item.name}
                              className="h-8 w-8 rounded object-cover"
                            />
                          )}
                          <span className="truncate">{item.name}</span>
                        </button>
                      );
                    })
                  )}
                </div>
              )}

              {refKeys.length > 0 ? (
                <div className="grid grid-cols-2 gap-2">
                  {refKeys.map((rk, idx) => {
                    const thumb = getRefThumb(activeEpisode.id, rk);
                    return (
                      <div
                        key={`${rk}-${idx}`}
                        className="group relative overflow-hidden rounded-xl border border-[#263142] bg-[#141922]"
                      >
                        {thumb ? (
                          <img
                            src={thumb}
                            alt={`Ảnh mẫu ${idx + 1}`}
                            className="h-24 w-full object-cover"
                          />
                        ) : (
                          <div className="flex h-20 items-center justify-center p-2 text-center text-[11px] text-[#94a3b8]">
                            <span className="break-all">{rk.split("/").pop()}</span>
                          </div>
                        )}
                        <button
                          type="button"
                          onClick={() => removeRefKey(idx)}
                          className="absolute top-1 right-1 rounded-full bg-black/70 p-1 text-rose-300 hover:bg-rose-600 hover:text-white"
                          title="Gỡ ảnh mẫu này"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="rounded-xl border border-dashed border-[#2b374a] bg-[#0e1218] p-3 text-center text-[12px] text-[#8d9cb0]">
                  Chưa gắn ảnh mẫu nào. Bấm <strong>Tải ảnh từ máy</strong> ở trên.
                </div>
              )}
            </div>
          )}

          {node.type === "ai_director" && (
            <>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">
                  Số phân cảnh cần tách
                </span>
                <input
                  type="number"
                  min={1}
                  max={12}
                  step={1}
                  value={Number(configDraft.shot_count ?? 4)}
                  onChange={(e) =>
                    setField("shot_count", Math.max(1, Math.min(12, Number(e.target.value || 4))))
                  }
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                />
              </label>
              <label className="flex items-center justify-between rounded-xl border border-[#222c3b] bg-[#141922] px-3.5 py-2.5">
                <span className="text-[13px] text-[#cbd5e1]">
                  Tinh chỉnh prompt bằng AI trực tuyến
                </span>
                <input
                  type="checkbox"
                  checked={Boolean(configDraft.use_llm)}
                  onChange={(e) => setField("use_llm", e.target.checked)}
                  className="h-4 w-4 accent-[#e5a04b]"
                />
              </label>
            </>
          )}

          {node.type === "gen_keyframe" && (
            <>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">Khung hình ảnh</span>
                <select
                  value={`${Number(configDraft.width ?? 928)}x${Number(configDraft.height ?? 1664)}`}
                  onChange={(e) => {
                    const [w, h] = e.target.value.split("x").map(Number);
                    const next = { ...configDraft, width: w, height: h };
                    setConfigDraft(next);
                    setRawJsonDraft(JSON.stringify(next, null, 2));
                  }}
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                >
                  <option value="928x1664">Dọc 9:16 chuẩn V7 (928×1664)</option>
                  <option value="720x1280">Dọc 9:16 nhanh (720×1280)</option>
                  <option value="1280x720">Ngang 16:9 (1280×720)</option>
                  <option value="1024x1024">Vuông 1:1 (1024×1024)</option>
                </select>
              </label>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">
                  Cách dùng Ảnh Mẫu (Ref)
                </span>
                <select
                  value={String(configDraft.ref_mode ?? "STYLE_COLOR_ANCHOR")}
                  onChange={(e) => setField("ref_mode", e.target.value)}
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                >
                  <option value="STYLE_COLOR_ANCHOR">
                    Neo tông màu &amp; ánh sáng (Khuyên dùng)
                  </option>
                  <option value="EDIT_2511_LOCK">
                    Khóa nhân vật đa ảnh (Qwen-Image-Edit-2511)
                  </option>
                  <option value="IMG2IMG_GUIDED">Bám bố cục ảnh mẫu (Img2Img)</option>
                </select>
              </label>
              <label className="block space-y-1.5">
                <div className="flex justify-between text-[12px] text-[#9fb0c7]">
                  <span>Độ chi tiết ảnh (Steps)</span>
                  <span className="font-mono-tech font-semibold text-[#eceef2]">
                    {Number(configDraft.steps ?? 20)}
                  </span>
                </div>
                <input
                  type="range"
                  min={10}
                  max={40}
                  step={2}
                  value={Number(configDraft.steps ?? 20)}
                  onChange={(e) => setField("steps", Number(e.target.value))}
                  className="w-full accent-[#e5a04b]"
                />
              </label>
              <label className="block space-y-1.5">
                <div className="flex justify-between text-[12px] text-[#9fb0c7]">
                  <span>Ghi đè độ đậm LoRA (tuỳ chọn)</span>
                  <span className="font-mono-tech font-semibold text-[#eceef2]">
                    {configDraft.lora_strength !== undefined
                      ? `${Math.round(Number(configDraft.lora_strength) * 100)}%`
                      : "Theo gói"}
                  </span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={1.2}
                  step={0.05}
                  value={Number(configDraft.lora_strength ?? 0.85)}
                  onChange={(e) => setField("lora_strength", Number(e.target.value))}
                  className="w-full accent-[#e5a04b]"
                />
              </label>
            </>
          )}

          {node.type === "gen_video" && (
            <>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">Khung hình video</span>
                <select
                  value={`${Number(configDraft.width ?? 720)}x${Number(configDraft.height ?? 1280)}`}
                  onChange={(e) => {
                    const [w, h] = e.target.value.split("x").map(Number);
                    const next = { ...configDraft, width: w, height: h };
                    setConfigDraft(next);
                    setRawJsonDraft(JSON.stringify(next, null, 2));
                  }}
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                >
                  <option value="720x1280">Dọc 9:16 chuẩn V7 (720×1280)</option>
                  <option value="480x832">Dọc 9:16 nháp nhanh (480×832)</option>
                  <option value="1280x720">Ngang 16:9 (1280×720)</option>
                  <option value="832x480">Ngang 16:9 nháp nhanh (832×480)</option>
                </select>
              </label>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">
                  Chế độ quay Wan 2.2
                </span>
                <select
                  value={String(configDraft.video_preset ?? "LIGHTX2V_6STEP")}
                  onChange={(e) => setField("video_preset", e.target.value)}
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                >
                  <option value="LIGHTX2V_6STEP">
                    Chuẩn V7 — LightX2V 6 bước (Nét &amp; tiết kiệm)
                  </option>
                  <option value="FAST_4STEP">Siêu nhanh — LightX2V 4 bước</option>
                  <option value="QUALITY_NEGATIVE_GUARD">
                    Chống lỗi mạnh — 8 bước CFG 3.5
                  </option>
                </select>
              </label>
              <div className="grid grid-cols-2 gap-2.5">
                <label className="block space-y-1.5">
                  <span className="text-[12px] font-medium text-[#9fb0c7]">FPS</span>
                  <select
                    value={Number(configDraft.fps ?? 16)}
                    onChange={(e) => setField("fps", Number(e.target.value))}
                    className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                  >
                    <option value={16}>16 fps (Tự nhiên V7)</option>
                    <option value={24}>24 fps</option>
                  </select>
                </label>
                <label className="block space-y-1.5">
                  <span className="text-[12px] font-medium text-[#9fb0c7]">Số frame / cảnh</span>
                  <select
                    value={Number(configDraft.frames ?? 73)}
                    onChange={(e) => setField("frames", Number(e.target.value))}
                    className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                  >
                    <option value={49}>49 (~3.0s)</option>
                    <option value={65}>65 (~4.0s)</option>
                    <option value={73}>73 (~4.5s · V7)</option>
                    <option value={81}>81 (~5.0s)</option>
                  </select>
                </label>
              </div>
              <label className="flex items-center justify-between rounded-xl border border-[#222c3b] bg-[#141922] px-3.5 py-2.5">
                <span className="text-[12px] text-[#cbd5e1]">
                  Tự khớp số frame theo Giọng đọc (Audio-First)
                </span>
                <input
                  type="checkbox"
                  checked={configDraft.audio_first_auto_fit !== false}
                  onChange={(e) => setField("audio_first_auto_fit", e.target.checked)}
                  className="h-4 w-4 accent-[#e5a04b]"
                />
              </label>
            </>
          )}

          {node.type === "gen_audio" && (
            <>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">
                  Giọng đọc tiếng Việt (VieNeu-TTS v3)
                </span>
                <input
                  type="text"
                  placeholder="Để trống để dùng giọng mặc định của Gói Phong Cách"
                  value={String(configDraft.voice_id ?? "")}
                  onChange={(e) => setField("voice_id", e.target.value)}
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                />
              </label>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">
                  Nguồn tiếng động (SFX)
                </span>
                <select
                  value={String(configDraft.sfx_mode ?? "COMMERCIAL_SAFE")}
                  onChange={(e) => setField("sfx_mode", e.target.value)}
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                >
                  <option value="COMMERCIAL_SAFE">
                    Sạch bản quyền thương mại (FFmpeg / Gói SFX)
                  </option>
                  <option value="MMAUDIO_NONCOMMERCIAL">
                    MMAudio AI (Chỉ thử nghiệm phi thương mại)
                  </option>
                </select>
              </label>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">
                  Chuẩn âm lượng (LUFS)
                </span>
                <input
                  type="number"
                  step={0.5}
                  value={Number(configDraft.target_lufs ?? -14)}
                  onChange={(e) => setField("target_lufs", Number(e.target.value))}
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                />
              </label>
            </>
          )}

          {node.type === "lip_sync" && (
            <>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">
                  Model Khớp Khẩu Hình
                </span>
                <select
                  value={String(configDraft.model_name ?? "infinitetalk_480p_lightx2v")}
                  onChange={(e) => setField("model_name", e.target.value)}
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                >
                  <option value="infinitetalk_480p_lightx2v">
                    InfiniteTalk + LightX2V (Chuẩn V7 · Apache-2.0)
                  </option>
                  <option value="latentsync_1_6_512">LatentSync 1.6 (512px)</option>
                </select>
              </label>
              <label className="block space-y-1.5">
                <div className="flex justify-between text-[12px] text-[#9fb0c7]">
                  <span>Độ mở khẩu hình (Audio Scale)</span>
                  <span className="font-mono-tech font-semibold text-[#eceef2]">
                    {Number(configDraft.audio_scale ?? 0.88).toFixed(2)}
                  </span>
                </div>
                <input
                  type="range"
                  min={0.5}
                  max={1.2}
                  step={0.02}
                  value={Number(configDraft.audio_scale ?? 0.88)}
                  onChange={(e) => setField("audio_scale", Number(e.target.value))}
                  className="w-full accent-[#e5a04b]"
                />
              </label>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">
                  Độ trễ mở thoại đầu cảnh (giây)
                </span>
                <input
                  type="number"
                  min={0}
                  max={1}
                  step={0.05}
                  value={Number(configDraft.audio_lead_delay_sec ?? 0.25)}
                  onChange={(e) =>
                    setField("audio_lead_delay_sec", Number(e.target.value))
                  }
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                />
              </label>
            </>
          )}

          {node.type === "shot_qa" && (
            <label className="flex items-center justify-between rounded-xl border border-[#222c3b] bg-[#141922] px-3.5 py-2.5">
              <span className="text-[12px] text-[#cbd5e1]">
                Dừng luồng nếu phát hiện cảnh lỗi đen / bóng ma
              </span>
              <input
                type="checkbox"
                checked={configDraft.fail_on_shot_error !== false}
                onChange={(e) => setField("fail_on_shot_error", e.target.checked)}
                className="h-4 w-4 accent-[#e5a04b]"
              />
            </label>
          )}

          {node.type === "cinematic_edit" && (
            <div className="grid grid-cols-2 gap-2.5">
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">
                  Khoảng thở kết phim (s)
                </span>
                <input
                  type="number"
                  min={0}
                  max={4}
                  step={0.1}
                  value={Number(configDraft.ending_breath_sec ?? 1.6)}
                  onChange={(e) =>
                    setField("ending_breath_sec", Number(e.target.value))
                  }
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                />
              </label>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">
                  Fade tắt cuối phim (s)
                </span>
                <input
                  type="number"
                  min={0}
                  max={1.5}
                  step={0.05}
                  value={Number(configDraft.ending_fade_out_sec ?? 0.6)}
                  onChange={(e) =>
                    setField("ending_fade_out_sec", Number(e.target.value))
                  }
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                />
              </label>
            </div>
          )}

          {node.type === "episode_qa" && (
            <div className="rounded-xl border border-[#222c3b] bg-[#141922] px-3.5 py-2.5 text-[12px] leading-relaxed text-[#9fb0c7]">
              Tự động kiểm tra toàn tập sau xuất MP4: frame đen, chuyển cảnh, độ lệch AV-sync, chồng phụ đề .SRT và độ dịu fade kết phim.
            </div>
          )}

          {node.type === "post_export" && (
            <>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">Chế độ xuất phim</span>
                <select
                  value={String(configDraft.export_mode ?? "MASTER_RENDER")}
                  onChange={(e) => setField("export_mode", e.target.value)}
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                >
                  <option value="LOSSLESS">Xuất Siêu Tốc (-c copy)</option>
                  <option value="MASTER_RENDER">
                    Hoàn Thiện Master (LUT + Phụ đề + -14 LUFS)
                  </option>
                </select>
              </label>
              <label className="block space-y-1.5">
                <span className="text-[12px] font-medium text-[#9fb0c7]">
                  Tự tỉa đuôi clip AI (giây)
                </span>
                <input
                  type="number"
                  min={0}
                  max={1.5}
                  step={0.1}
                  value={Number(configDraft.tail_trim_sec ?? 0.3)}
                  onChange={(e) => setField("tail_trim_sec", Number(e.target.value))}
                  className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                />
              </label>
            </>
          )}

          {technicalMode && (
            <label className="block space-y-1.5">
              <span className="font-mono-tech text-[11px] text-amber-300">
                Cấu hình kỹ thuật (JSON)
              </span>
              <textarea
                rows={7}
                value={rawJsonDraft}
                onChange={(e) => setRawJsonDraft(e.target.value)}
                className="font-mono-tech w-full rounded-xl border border-amber-500/35 bg-[#0c1015] p-2.5 text-[11px] text-[#dbe4f0] focus:border-[#e5a04b] focus:outline-none"
              />
              {jsonErrorVi && (
                <div className="text-[11px] text-rose-300">{jsonErrorVi}</div>
              )}
            </label>
          )}

          <button
            type="button"
            disabled={saving}
            onClick={() => void handleSaveConfig()}
            className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-[#e5a04b] px-3 py-2.5 text-[13px] font-semibold text-[#0b0d10] transition hover:bg-[#f0b15f] disabled:opacity-50"
          >
            <Save className="h-4 w-4" />
            <span>{saving ? "Đang lưu..." : "Lưu cấu hình (tự báo chạy lại nhánh sau)"}</span>
          </button>
        </section>

        {/* TẦNG 3: OUTPUT SINH RA */}
        <section className="space-y-3 border-t border-[#202936] pt-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-1.5 text-[12px] font-bold uppercase tracking-wide text-[#e5a04b]">
              <ArrowUpFromLine className="h-4 w-4" />
              <span>3. Output Sinh Ra</span>
            </div>
            {outState?.status === "DONE" && (
              <span className="inline-flex items-center gap-1 text-[11px] text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Khớp cache
              </span>
            )}
          </div>

          {!outState ? (
            <div className="rounded-xl border border-[#222c3b] bg-[#141922] px-3.5 py-2.5 text-[13px] text-[#8d9cb0]">
              Khối này chưa chạy lần nào. Bấm nút bên dưới để chạy ngay.
            </div>
          ) : (
            <div className="space-y-2.5 rounded-xl border border-[#222c3b] bg-[#141922] p-3.5">
              <div className="flex items-center justify-between text-[12px]">
                <span className="text-[#9fb0c7]">Trạng thái</span>
                <span className="font-semibold text-[#eceef2]">{outState.status}</span>
              </div>
              {outState.duration_ms !== undefined && (
                <div className="flex items-center justify-between text-[12px]">
                  <span className="text-[#9fb0c7]">Thời gian xử lý</span>
                  <span className="font-mono-tech text-[#eceef2]">
                    {outState.duration_ms} ms
                  </span>
                </div>
              )}
              {outState.error_vi && (
                <div className="rounded-lg border border-rose-500/35 bg-rose-950/35 p-2.5 text-[12px] text-rose-200">
                  {outState.error_vi}
                </div>
              )}
              {technicalMode && outState.input_hash && (
                <div className="space-y-0.5 text-[11px]">
                  <span className="text-[#9fb0c7]">Input Hash (SHA-256)</span>
                  <div className="font-mono-tech break-all text-[10px] text-sky-300">
                    {outState.input_hash}
                  </div>
                </div>
              )}
              {outState.preview?.warning_vi ? (
                <div className="rounded-lg border border-amber-500/40 bg-amber-950/35 p-2 text-[11px] text-amber-200">
                  ⚠ {String(outState.preview.warning_vi)}
                </div>
              ) : null}

              {outState.status === "DONE" &&
                node.type === "gen_keyframe" &&
                Number(outState.preview?.frame_count ?? 0) > 0 && (
                  <div className="grid grid-cols-2 gap-2">
                    {Array.from({
                      length: Math.min(8, Number(outState.preview?.frame_count ?? 0)),
                    }).map((_, idx) => (
                      <div key={idx} className="space-y-1">
                        <img
                          src={getNodeMediaUrl(
                            activeEpisode.id,
                            node.id,
                            idx,
                            "image",
                            outState.updated_at
                          )}
                          alt={`Ảnh cảnh ${idx + 1}`}
                          className="h-28 w-full rounded-lg border border-[#202936] bg-[#0b0f14] object-cover"
                        />
                        <div className="text-center text-[11px] text-[#94a3b8]">
                          Cảnh {idx + 1}
                        </div>
                      </div>
                    ))}
                  </div>
                )}

              {outState.status === "DONE" &&
                (node.type === "gen_video" || node.type === "post_export") &&
                Boolean(
                  outState.preview?.local_video_path ||
                    Number(outState.preview?.clip_count ?? 0) > 0
                ) &&
                (() => {
                  const clipCount =
                    node.type === "gen_video"
                      ? Number(outState.preview?.clip_count ?? 1)
                      : 1;
                  const safeIdx = Math.min(activeClipIdx, Math.max(0, clipCount - 1));
                  return (
                    <div className="space-y-2">
                      {node.type === "gen_video" && clipCount > 1 && (
                        <div className="flex flex-wrap gap-1.5">
                          {Array.from({ length: clipCount }).map((_, idx) => (
                            <button
                              key={idx}
                              type="button"
                              onClick={() => setActiveClipIdx(idx)}
                              className={`rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
                                safeIdx === idx
                                  ? "border-[#e5a04b] bg-[#e5a04b]/20 text-[#e5a04b]"
                                  : "border-[#252e3b] bg-[#0f1319] text-[#93a0b4] hover:border-[#3d4c63]"
                              }`}
                            >
                              Cảnh {idx + 1}
                            </button>
                          ))}
                        </div>
                      )}
                      <video
                        key={`${node.id}-${safeIdx}-${outState.updated_at ?? ""}`}
                        src={getNodeMediaUrl(
                          activeEpisode.id,
                          node.id,
                          safeIdx,
                          "video",
                          outState.updated_at
                        )}
                        controls
                        playsInline
                        preload="metadata"
                        className="max-h-60 w-full rounded-lg border border-[#202936] bg-black"
                      />
                    </div>
                  );
                })()}

              {outState.status === "DONE" &&
                node.type === "gen_audio" &&
                Boolean(outState.preview?.voice_r2_key) && (
                  <div className="space-y-2">
                    <div className="text-[11px] text-[#94a3b8]">Giọng đọc (VO)</div>
                    <audio
                      src={getNodeMediaUrl(
                        activeEpisode.id,
                        node.id,
                        0,
                        "audio",
                        outState.updated_at
                      )}
                      controls
                      preload="metadata"
                      className="h-9 w-full"
                    />
                    {Boolean(outState.preview?.sfx_r2_key) && (
                      <>
                        <div className="text-[11px] text-[#94a3b8]">Hiệu ứng âm thanh (SFX)</div>
                        <audio
                          src={getNodeMediaUrl(
                            activeEpisode.id,
                            node.id,
                            0,
                            "sfx",
                            outState.updated_at
                          )}
                          controls
                          preload="metadata"
                          className="h-9 w-full"
                        />
                      </>
                    )}
                  </div>
                )}

              {technicalMode && outState.preview && (
                <pre className="font-mono-tech max-h-44 overflow-auto rounded-lg border border-[#202936] bg-[#0b0f14] p-2.5 text-[10px] text-[#cbd5e1]">
                  {JSON.stringify(outState.preview, null, 2)}
                </pre>
              )}
            </div>
          )}

          <div className="grid grid-cols-2 gap-2.5">
            <button
              type="button"
              disabled={runningGraph}
              onClick={() => void runNode(node.id, false)}
              className="flex items-center justify-center gap-1.5 rounded-xl border border-emerald-500/45 bg-emerald-500/15 px-3 py-2.5 text-[13px] font-semibold text-emerald-200 transition hover:bg-emerald-500/25 disabled:opacity-50"
            >
              <Play className="h-4 w-4" />
              <span>Chạy khối này</span>
            </button>
            <button
              type="button"
              disabled={runningGraph}
              onClick={() => void runNode(node.id, true)}
              className="flex items-center justify-center gap-1.5 rounded-xl border border-[#2f3b4d] bg-[#181e26] px-3 py-2.5 text-[13px] font-medium text-[#cbd5e1] transition hover:border-[#e5a04b]/50 hover:text-[#e5a04b] disabled:opacity-50"
              title="Bỏ qua kết quả lưu sẵn và chạy lại từ đầu"
            >
              <RotateCcw className="h-4 w-4" />
              <span>Chạy lại mới</span>
            </button>
          </div>
        </section>
      </div>
    </aside>
  );
}
