"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { ChevronDown, Film, Plus, Search } from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";

const STATUS_META: Record<string, { label: string; dot: string; badge: string }> = {
  DRAFT: {
    label: "Nháp",
    dot: "bg-slate-400",
    badge: "border-slate-500/40 bg-slate-500/15 text-slate-300",
  },
  STORYBOARDING: {
    label: "Phân cảnh",
    dot: "bg-violet-400",
    badge: "border-violet-500/40 bg-violet-500/15 text-violet-200",
  },
  GATE1_KEYFRAME: {
    label: "Chờ duyệt ảnh",
    dot: "bg-sky-400",
    badge: "border-sky-500/40 bg-sky-500/15 text-sky-200",
  },
  GATE2_VIDEO: {
    label: "Chờ duyệt video",
    dot: "bg-amber-400",
    badge: "border-amber-500/40 bg-amber-500/15 text-amber-200",
  },
  EXPORTED: {
    label: "Hoàn tất",
    dot: "bg-emerald-400",
    badge: "border-emerald-500/40 bg-emerald-500/15 text-emerald-200",
  },
};

export function EpisodeSwitcher() {
  const router = useRouter();
  const {
    episodes,
    seriesList,
    themes,
    stylePacks,
    activeEpisodeId,
    selectEpisode,
  } = useStudioStore();

  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onKey);
    };
  }, []);

  const activeEp = episodes.find((e) => e.id === activeEpisodeId) ?? null;
  const activeMeta = STATUS_META[activeEp?.status ?? "DRAFT"] ?? STATUS_META.DRAFT;

  const packNameByVerId = useMemo(() => {
    const map = new Map<string, string>();
    for (const pack of stylePacks) {
      for (const ver of pack.versions) {
        map.set(ver.id, `${pack.name_vi} (${ver.version_tag})`);
      }
    }
    return map;
  }, [stylePacks]);

  const groupedEpisodes = useMemo(() => {
    const q = query.trim().toLowerCase();
    const groups = new Map<
      string,
      { label: string; durationSec: number; items: typeof episodes }
    >();

    for (const ep of episodes) {
      const series = seriesList.find((s) => s.id === ep.series_id);
      const theme = series ? themes.find((t) => t.id === series.theme_id) : undefined;
      const packLabel = packNameByVerId.get(ep.style_pack_version_id) ?? "";
      if (q) {
        const hay = `${ep.episode_number} ${ep.title_vi} ${theme?.name_vi ?? ""} ${packLabel}`.toLowerCase();
        if (!hay.includes(q)) continue;
      }
      const key = series?.id ?? "default";
      const label = theme
        ? `${theme.name_vi} — ${series?.title_vi ?? ""}`
        : series?.title_vi ?? "Chưa phân nhóm";
      const existing = groups.get(key) ?? {
        label,
        durationSec: series?.target_duration_sec ?? 20,
        items: [],
      };
      existing.items.push(ep);
      groups.set(key, existing);
    }
    return Array.from(groups.values());
  }, [episodes, seriesList, themes, packNameByVerId, query]);

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex max-w-[320px] items-center gap-2.5 rounded-xl border border-[#2a3444] bg-[#131820] px-3 py-1.5 text-left transition hover:border-[#e5a04b]/60"
        aria-expanded={open}
        aria-label="Chọn tập phim"
      >
        <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${activeMeta.dot}`} />
        <div className="min-w-0 flex-1">
          {activeEp ? (
            <div className="flex items-center gap-1.5 text-xs">
              <span className="font-mono-tech shrink-0 font-bold text-[#e5a04b]">
                Tập {activeEp.episode_number}
              </span>
              <span className="truncate font-medium text-[#eceef2]">
                {activeEp.title_vi}
              </span>
            </div>
          ) : (
            <span className="text-xs text-[#93a0b4]">Chưa có tập phim nào</span>
          )}
        </div>
        <ChevronDown
          className={`h-4 w-4 shrink-0 text-[#8d9cb0] transition-transform ${
            open ? "rotate-180" : ""
          }`}
        />
      </button>

      {open && (
        <div className="absolute top-full left-0 z-50 mt-2 w-[380px] overflow-hidden rounded-2xl border border-[#2d3849] bg-[#11161d] shadow-2xl shadow-black/65">
          {/* Tìm kiếm nhanh */}
          <div className="border-b border-[#202936] p-2.5">
            <div className="relative">
              <Search className="pointer-events-none absolute top-2.5 left-2.5 h-3.5 w-3.5 text-[#7f8ea3]" />
              <input
                type="text"
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Tìm theo tên tập, chủ đề hoặc gói phong cách..."
                className="w-full rounded-lg border border-[#283241] bg-[#0b0f14] py-2 pr-3 pl-8 text-xs text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
              />
            </div>
          </div>

          {/* Danh sách tập gom theo Chủ đề / Bộ phim */}
          <div className="max-h-[340px] space-y-2 overflow-y-auto p-2">
            {groupedEpisodes.length === 0 ? (
              <div className="py-8 text-center text-xs text-[#8d9cb0]">
                Không tìm thấy tập phim nào phù hợp.
              </div>
            ) : (
              groupedEpisodes.map((group) => (
                <div key={group.label} className="space-y-1">
                  <div className="flex items-center gap-1.5 px-2 pt-1 text-[11px] font-semibold uppercase tracking-wide text-[#8d9cb0]">
                    <Film className="h-3 w-3 text-[#e5a04b]" />
                    <span className="truncate">{group.label}</span>
                  </div>
                  {group.items.map((ep) => {
                    const meta = STATUS_META[ep.status] ?? STATUS_META.DRAFT;
                    const isSelected = ep.id === activeEpisodeId;
                    const packLabel = packNameByVerId.get(ep.style_pack_version_id) ?? "—";
                    return (
                      <button
                        key={ep.id}
                        type="button"
                        onClick={() => {
                          void selectEpisode(ep.id);
                          setOpen(false);
                        }}
                        className={`flex w-full items-start justify-between gap-2 rounded-xl border px-3 py-2 text-left transition ${
                          isSelected
                            ? "border-[#e5a04b]/60 bg-[#e5a04b]/10"
                            : "border-transparent bg-[#151b24] hover:border-[#2e3a4d]"
                        }`}
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 text-xs">
                            <span className="font-mono-tech font-bold text-[#e5a04b]">
                              #{ep.episode_number}
                            </span>
                            <span className="truncate font-semibold text-[#eceef2]">
                              {ep.title_vi}
                            </span>
                          </div>
                          <div className="mt-0.5 truncate text-[11px] text-[#8d9cb0]">
                            {packLabel} · {group.durationSec}s
                          </div>
                        </div>
                        <span
                          className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-medium ${meta.badge}`}
                        >
                          {meta.label}
                        </span>
                      </button>
                    );
                  })}
                </div>
              ))
            )}
          </div>

          {/* Nút Tạo tập phim mới ghim ở đáy */}
          <div className="border-t border-[#202936] bg-[#0e1217] p-2">
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                router.push("/brief?mode=new");
              }}
              className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-[#e5a04b] px-3 py-2 text-xs font-semibold text-[#0b0d10] transition hover:bg-[#f0b15f]"
            >
              <Plus className="h-4 w-4" />
              <span>Tạo tập phim mới</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
