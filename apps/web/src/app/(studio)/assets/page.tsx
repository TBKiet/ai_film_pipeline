"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AudioLines,
  Check,
  Copy,
  Download,
  FileText,
  Film,
  FolderOpen,
  Image as ImageIcon,
  Lock,
  Palette,
  RefreshCw,
  Search,
  Trash2,
  Upload,
} from "lucide-react";
import {
  deleteEpisodeAsset,
  fetchEpisodeAssets,
  resolveApiUrl,
  uploadEpisodeAsset,
} from "@/lib/api";
import { useStudioStore } from "@/store/useStudioStore";
import type {
  EpisodeAssetCategory,
  EpisodeAssetItem,
  EpisodeAssetsResponse,
} from "@/types/studio";

type FilterKey = "all" | EpisodeAssetCategory;

const CATEGORY_META: Record<
  EpisodeAssetCategory,
  { label: string; icon: React.ComponentType<{ className?: string }>; badgeCls: string }
> = {
  script: {
    label: "Kịch bản & Phụ đề",
    icon: FileText,
    badgeCls: "border-violet-500/40 bg-violet-500/15 text-violet-200",
  },
  ref: {
    label: "Ảnh Mẫu (Ref)",
    icon: ImageIcon,
    badgeCls: "border-sky-500/40 bg-sky-500/15 text-sky-200",
  },
  audio: {
    label: "Âm thanh",
    icon: AudioLines,
    badgeCls: "border-amber-500/40 bg-amber-500/15 text-amber-200",
  },
  image: {
    label: "Ảnh Khung Hình",
    icon: ImageIcon,
    badgeCls: "border-blue-500/40 bg-blue-500/15 text-blue-200",
  },
  video: {
    label: "Video & Xuất Phim",
    icon: Film,
    badgeCls: "border-orange-500/40 bg-orange-500/15 text-orange-200",
  },
  style_pack: {
    label: "Gói Phong Cách",
    icon: Palette,
    badgeCls: "border-emerald-500/40 bg-emerald-500/15 text-emerald-200",
  },
};

function formatBytes(bytes: number | null): string {
  if (bytes === null || bytes === undefined) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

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

export default function AssetsHubPage() {
  const { activeEpisodeId, activeEpisode, refreshActiveEpisode, setError } =
    useStudioStore();

  const [data, setData] = useState<EpisodeAssetsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [filter, setFilter] = useState<FilterKey>("all");
  const [query, setQuery] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const [uploadCategory, setUploadCategory] = useState<"ref" | "audio" | "script">("ref");
  const [attachToRefNode, setAttachToRefNode] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [noticeVi, setNoticeVi] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const loadAssets = useCallback(async () => {
    if (!activeEpisodeId) {
      setData(null);
      return;
    }
    setLoading(true);
    try {
      const res = await fetchEpisodeAssets(activeEpisodeId);
      setData(res);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Không thể tải Kho Tài Nguyên."
      );
    } finally {
      setLoading(false);
    }
  }, [activeEpisodeId, setError]);

  useEffect(() => {
    void loadAssets();
  }, [loadAssets]);

  const filteredItems = useMemo(() => {
    const list = data?.items ?? [];
    const q = query.trim().toLowerCase();
    return list.filter((item) => {
      if (filter !== "all" && item.category !== filter) return false;
      if (!q) return true;
      return (
        item.name.toLowerCase().includes(q) ||
        item.source.toLowerCase().includes(q) ||
        (item.r2_key ?? "").toLowerCase().includes(q)
      );
    });
  }, [data, filter, query]);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !activeEpisodeId) return;
    setUploading(true);
    setNoticeVi(null);
    try {
      const b64 = await fileToBase64(file);
      const res = await uploadEpisodeAsset(activeEpisodeId, {
        category: uploadCategory,
        filename: file.name,
        content_base64: b64,
        attach_to_ref_node: uploadCategory === "ref" && attachToRefNode,
      });
      await loadAssets();
      if (res.attached_ref_node_id) {
        await refreshActiveEpisode();
        setNoticeVi(
          `Đã tải lên '${res.filename}' và gắn vào khối Ảnh Mẫu (${res.attached_ref_node_id}).`
        );
      } else {
        setNoticeVi(`Đã tải lên '${res.filename}' (${formatBytes(res.size_bytes)}).`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Tải tệp lên thất bại.");
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleDelete = async (item: EpisodeAssetItem) => {
    if (!activeEpisodeId || !item.upload_filename) return;
    if (item.category !== "ref" && item.category !== "audio" && item.category !== "script") {
      return;
    }
    try {
      await deleteEpisodeAsset(activeEpisodeId, item.category, item.upload_filename);
      setNoticeVi(`Đã xóa tệp '${item.upload_filename}'.`);
      await loadAssets();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể xóa tệp.");
    }
  };

  const handleCopyKey = async (item: EpisodeAssetItem) => {
    const val = item.local_path ?? item.r2_key ?? item.name;
    try {
      await navigator.clipboard.writeText(val);
      setCopiedId(item.id);
      setTimeout(() => setCopiedId(null), 1500);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div className="mx-auto w-full max-w-7xl space-y-5 p-4 md:p-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-editorial flex items-center gap-2 text-lg font-bold text-[#eceef2]">
            <FolderOpen className="h-5 w-5 text-[#e5a04b]" />
            <span>Kho Tài Nguyên Tập Phim</span>
          </h1>
          <p className="mt-0.5 text-xs text-[#93a0b4]">
            Quản lý tập trung toàn bộ kịch bản, phụ đề, ảnh mẫu (Ref), âm thanh, ảnh khung hình, video và tài sản Gói Phong Cách của{" "}
            <strong className="text-[#eceef2]">
              {activeEpisode?.title_vi ?? "chưa chọn tập phim"}
            </strong>
            .
          </p>
        </div>

        <button
          type="button"
          onClick={() => void loadAssets()}
          disabled={loading || !activeEpisodeId}
          className="flex items-center gap-1.5 rounded-lg border border-[#2a3444] bg-[#131820] px-3 py-1.5 text-xs text-[#cbd5e1] transition hover:border-[#e5a04b]/60 hover:text-[#e5a04b] disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          <span>Làm mới</span>
        </button>
      </div>

      {/* Thanh Tải Lên Tài Nguyên */}
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-[#222c3b] bg-[#10141a] p-3.5 text-xs">
        <div className="flex items-center gap-2">
          <span className="font-semibold text-[#e5a04b]">Tải tệp mới:</span>
          <select
            value={uploadCategory}
            onChange={(e) =>
              setUploadCategory(e.target.value as "ref" | "audio" | "script")
            }
            className="rounded-lg border border-[#283241] bg-[#141922] px-2.5 py-1.5 text-xs text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
          >
            <option value="ref">Ảnh Mẫu (Ref)</option>
            <option value="audio">Âm thanh (.wav / .mp3 / .flac)</option>
            <option value="script">Kịch bản / Phụ đề (.txt / .srt)</option>
          </select>
        </div>

        {uploadCategory === "ref" && (
          <label className="flex items-center gap-1.5 text-[#cbd5e1]">
            <input
              type="checkbox"
              checked={attachToRefNode}
              onChange={(e) => setAttachToRefNode(e.target.checked)}
              className="h-3.5 w-3.5 accent-[#e5a04b]"
            />
            <span>Tự gắn vào khối Ảnh Mẫu trên Bảng Luồng</span>
          </label>
        )}

        <input
          ref={fileInputRef}
          type="file"
          className="hidden"
          onChange={(e) => void handleUpload(e)}
          accept={
            uploadCategory === "ref"
              ? "image/*"
              : uploadCategory === "audio"
              ? "audio/*"
              : ".txt,.md,.srt,.json"
          }
        />

        <button
          type="button"
          disabled={!activeEpisodeId || uploading}
          onClick={() => fileInputRef.current?.click()}
          className="ml-auto flex items-center gap-1.5 rounded-lg bg-[#e5a04b] px-3.5 py-1.5 text-xs font-semibold text-[#0b0d10] transition hover:bg-[#f0b15f] disabled:opacity-50"
        >
          <Upload className="h-3.5 w-3.5" />
          <span>{uploading ? "Đang tải lên..." : "Chọn tệp từ máy"}</span>
        </button>
      </div>

      {noticeVi && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/30 px-3.5 py-2 text-xs text-emerald-200">
          {noticeVi}
        </div>
      )}

      {/* Bộ lọc danh mục & tìm kiếm */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setFilter("all")}
            className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
              filter === "all"
                ? "border-[#e5a04b] bg-[#e5a04b]/20 text-[#e5a04b]"
                : "border-[#252e3b] bg-[#131820] text-[#93a0b4] hover:text-[#eceef2]"
            }`}
          >
            Tất cả ({data?.total ?? 0})
          </button>
          {(Object.keys(CATEGORY_META) as EpisodeAssetCategory[]).map((cat) => {
            const meta = CATEGORY_META[cat];
            const count = data?.counts?.[cat] ?? 0;
            return (
              <button
                key={cat}
                type="button"
                onClick={() => setFilter(cat)}
                className={`rounded-full border px-3 py-1 text-xs font-medium transition ${
                  filter === cat
                    ? "border-[#e5a04b] bg-[#e5a04b]/20 text-[#e5a04b]"
                    : "border-[#252e3b] bg-[#131820] text-[#93a0b4] hover:text-[#eceef2]"
                }`}
              >
                {meta.label} ({count})
              </button>
            );
          })}
        </div>

        <div className="relative">
          <Search className="pointer-events-none absolute top-2 left-2.5 h-3.5 w-3.5 text-[#7f8ea3]" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Tìm theo tên hoặc đường dẫn..."
            className="w-60 rounded-lg border border-[#252e3b] bg-[#131820] py-1.5 pr-3 pl-8 text-xs text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
          />
        </div>
      </div>

      {/* Lưới tài nguyên */}
      {!activeEpisodeId ? (
        <div className="rounded-xl border border-[#222c3b] bg-[#10141a] p-10 text-center text-xs text-[#8d9cb0]">
          Vui lòng chọn một tập phim ở thanh phía trên để xem Kho Tài Nguyên.
        </div>
      ) : filteredItems.length === 0 ? (
        <div className="rounded-xl border border-[#222c3b] bg-[#10141a] p-10 text-center text-xs text-[#8d9cb0]">
          {loading
            ? "Đang tải danh sách tài nguyên..."
            : "Chưa có tài nguyên nào khớp bộ lọc. Bạn có thể tải tệp lên hoặc chạy các khối ở Tab 1."}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {filteredItems.map((item) => {
            const meta = CATEGORY_META[item.category];
            const Icon = meta.icon;
            const fullUrl = item.url ? resolveApiUrl(item.url) : null;

            return (
              <div
                key={item.id}
                className="flex flex-col overflow-hidden rounded-xl border border-[#222c3b] bg-[#11161d] text-xs"
              >
                {/* Khu vực xem trước trực quan */}
                {fullUrl && (item.category === "ref" || item.category === "image") ? (
                  <img
                    src={fullUrl}
                    alt={item.name}
                    className="h-40 w-full border-b border-[#1d2633] bg-[#0b0d10] object-cover"
                    loading="lazy"
                  />
                ) : fullUrl && item.category === "video" ? (
                  <video
                    src={fullUrl}
                    controls
                    playsInline
                    preload="metadata"
                    className="h-40 w-full border-b border-[#1d2633] bg-black object-cover"
                  />
                ) : fullUrl && item.category === "audio" ? (
                  <div className="flex h-24 items-center border-b border-[#1d2633] bg-[#0d1117] px-3">
                    <audio src={fullUrl} controls preload="metadata" className="w-full" />
                  </div>
                ) : item.text_preview ? (
                  <div className="h-28 overflow-auto border-b border-[#1d2633] bg-[#0d1117] p-3 text-[11px] leading-relaxed text-[#b9c5d6] whitespace-pre-wrap">
                    {item.text_preview}
                  </div>
                ) : (
                  <div className="flex h-20 items-center justify-center border-b border-[#1d2633] bg-[#0d1117] text-[#6d7c91]">
                    <Icon className="h-6 w-6" />
                  </div>
                )}

                {/* Thông tin & hành động */}
                <div className="flex flex-1 flex-col gap-2 p-3">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="truncate font-semibold text-[#eceef2]" title={item.name}>
                        {item.name}
                      </div>
                      <div className="mt-0.5 text-[11px] text-[#8d9cb0]">
                        {item.source} · {formatBytes(item.size_bytes)}
                      </div>
                    </div>
                    <span
                      className={`inline-flex shrink-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-medium ${meta.badgeCls}`}
                    >
                      {item.is_secret_ip ? <Lock className="h-2.5 w-2.5" /> : null}
                      {item.is_secret_ip ? "IP Bảo mật" : meta.label}
                    </span>
                  </div>

                  {item.r2_key && (
                    <div
                      className="font-mono-tech truncate rounded border border-[#1e2734] bg-[#0c1015] px-2 py-1 text-[10px] text-[#8fa1b8]"
                      title={item.r2_key}
                    >
                      {item.r2_key}
                    </div>
                  )}

                  <div className="mt-auto flex items-center justify-end gap-1.5 pt-1">
                    {!item.is_secret_ip && (item.r2_key || item.local_path) && (
                      <button
                        type="button"
                        onClick={() => void handleCopyKey(item)}
                        className="flex items-center gap-1 rounded border border-[#2a3444] bg-[#161c26] px-2 py-1 text-[11px] text-[#cbd5e1] transition hover:border-[#e5a04b]/50 hover:text-[#e5a04b]"
                      >
                        {copiedId === item.id ? (
                          <Check className="h-3 w-3 text-emerald-400" />
                        ) : (
                          <Copy className="h-3 w-3" />
                        )}
                        <span>{copiedId === item.id ? "Đã chép" : "Chép key"}</span>
                      </button>
                    )}

                    {fullUrl && (
                      <a
                        href={fullUrl}
                        download={item.name}
                        className="flex items-center gap-1 rounded border border-[#2a3444] bg-[#161c26] px-2 py-1 text-[11px] text-[#cbd5e1] transition hover:border-sky-500/50 hover:text-sky-200"
                      >
                        <Download className="h-3 w-3" />
                        <span>Tải về</span>
                      </a>
                    )}

                    {item.deletable && (
                      <button
                        type="button"
                        onClick={() => void handleDelete(item)}
                        className="flex items-center gap-1 rounded border border-rose-500/35 bg-rose-500/10 px-2 py-1 text-[11px] text-rose-300 transition hover:bg-rose-500/20"
                        title="Xóa tệp đã tải lên"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
