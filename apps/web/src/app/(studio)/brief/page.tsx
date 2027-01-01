"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  Edit3,
  FilePlus2,
  Plus,
  Save,
  Sparkles,
} from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";
import { DynamicBriefForm } from "@/components/brief/DynamicBriefForm";
import { ScriptStudioPanel } from "@/components/brief/ScriptStudioPanel";

export default function BriefPage() {
  const router = useRouter();
  const {
    themes,
    stylePacks,
    seriesList,
    episodes,
    activeEpisode,
    loading,
    createNewEpisode,
    updateActiveEpisode,
  } = useStudioStore();

  const [workspaceTab, setWorkspaceTab] = useState<"hitl" | "quick">("hitl");
  const [mode, setMode] = useState<"edit" | "create">("edit");
  const [selectedThemeId, setSelectedThemeId] = useState("");
  const [selectedVersionId, setSelectedVersionId] = useState("");
  const [titleVi, setTitleVi] = useState("");
  const [episodeNumber, setEpisodeNumber] = useState(1);
  const [aspectRatio, setAspectRatio] = useState<"9:16" | "16:9" | "1:1">("9:16");
  const [targetDurationSec, setTargetDurationSec] = useState(20);
  const [graphTemplate, setGraphTemplate] = useState<
    "fast_8" | "cinematic_11" | "lipsync_12"
  >("cinematic_11");
  const [rawScriptVi, setRawScriptVi] = useState("");
  const [briefValues, setBriefValues] = useState<Record<string, unknown>>({});
  const [savedNoticeVi, setSavedNoticeVi] = useState<string | null>(null);

  // Đọc ?mode=new an toàn phía client để giữ static prerender Next.js 15
  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    if (params.get("mode") === "new") {
      setMode("create");
    } else if (activeEpisode) {
      setMode("edit");
    } else {
      setMode("create");
    }
  }, [activeEpisode?.id]);

  // Đồng bộ form theo tập đang mở khi ở chế độ Sửa
  useEffect(() => {
    if (mode !== "edit" || !activeEpisode) return;
    const series = seriesList.find((s) => s.id === activeEpisode.series_id);
    if (series) {
      setSelectedThemeId(series.theme_id);
      setAspectRatio(series.aspect_ratio);
      setTargetDurationSec(series.target_duration_sec);
    }
    setSelectedVersionId(activeEpisode.style_pack_version_id);
    setTitleVi(activeEpisode.title_vi);
    setEpisodeNumber(activeEpisode.episode_number);
    setRawScriptVi(activeEpisode.raw_script_vi ?? "");
    setBriefValues({ ...(activeEpisode.dynamic_brief_values ?? {}) });
    setSavedNoticeVi(null);
  }, [mode, activeEpisode, seriesList]);

  // Khởi tạo mặc định khi chuyển sang chế độ Tạo mới
  useEffect(() => {
    if (mode !== "create") return;
    setSavedNoticeVi(null);
    if (!selectedThemeId && themes.length > 0) {
      setSelectedThemeId(themes[0].id);
    }
    setEpisodeNumber(episodes.length + 1);
    setTitleVi("");
    setRawScriptVi("");
  }, [mode, themes, episodes.length, selectedThemeId]);

  const activeTheme = useMemo(
    () => themes.find((t) => t.id === selectedThemeId) ?? null,
    [themes, selectedThemeId]
  );

  const themeVersions = useMemo(() => {
    if (!selectedThemeId) return [];
    return stylePacks
      .filter((p) => p.theme_id === selectedThemeId)
      .flatMap((pack) =>
        pack.versions.map((ver) => ({
          id: ver.id,
          label: `${pack.name_vi} — ${ver.version_tag} (${ver.status})`,
        }))
      );
  }, [stylePacks, selectedThemeId]);

  useEffect(() => {
    if (
      mode === "create" &&
      themeVersions.length > 0 &&
      !themeVersions.some((v) => v.id === selectedVersionId)
    ) {
      setSelectedVersionId(themeVersions[0].id);
    }
  }, [mode, themeVersions, selectedVersionId]);

  useEffect(() => {
    if (mode !== "create" || !activeTheme) return;
    const defaults: Record<string, unknown> = {};
    for (const field of activeTheme.brief_schema_json.fields ?? []) {
      if (field.type === "select" && field.options?.length) {
        defaults[field.key] = field.options[0];
      } else if (field.type === "boolean") {
        defaults[field.key] = false;
      } else if (field.type === "number") {
        defaults[field.key] = 0;
      } else {
        defaults[field.key] = "";
      }
    }
    setBriefValues(defaults);
  }, [mode, activeTheme]);

  const wordCount = rawScriptVi.trim().split(/\s+/).filter(Boolean).length;

  const pacingStatus =
    wordCount === 0
      ? { label: "Nhập kịch bản lời dẫn tiếng Việt", color: "text-[#93a0b4]" }
      : wordCount < 30
      ? { label: "Hơi ngắn so với nhịp 20 giây", color: "text-amber-300" }
      : wordCount <= 52
      ? {
          label: "Nhịp lý tưởng cho phim 15–20 giây (2.4–2.6 từ/giây)",
          color: "text-emerald-300",
        }
      : {
          label: "Hơi dài — có thể rút gọn để giữ khoảng thở âm thanh",
          color: "text-orange-300",
        };

  const handleSubmit = async (e: React.FormEvent, goToGraph = true) => {
    e.preventDefault();
    if (!titleVi.trim() || !selectedVersionId) return;

    if (mode === "edit" && activeEpisode) {
      const ok = await updateActiveEpisode({
        titleVi: titleVi.trim(),
        rawScriptVi: rawScriptVi.trim(),
        stylePackVersionId: selectedVersionId,
        dynamicBriefValues: briefValues,
      });
      if (ok) {
        setSavedNoticeVi(
          "Đã lưu kịch bản & đồng bộ thẳng vào khối Kịch Bản Tập trên Bảng Luồng."
        );
        if (goToGraph) router.push("/graph");
      }
      return;
    }

    if (!selectedThemeId) return;
    const createdId = await createNewEpisode({
      themeId: selectedThemeId,
      stylePackVersionId: selectedVersionId,
      titleVi: titleVi.trim(),
      episodeNumber,
      rawScriptVi: rawScriptVi.trim(),
      aspectRatio,
      targetDurationSec,
      dynamicBriefValues: briefValues,
      graphTemplate,
    });
    if (createdId) {
      router.push("/graph");
    }
  };

  return (
    <div className="mx-auto w-full max-w-[1680px] space-y-6 px-6 py-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#202936] pb-4">
        <div>
          <h1 className="font-editorial text-2xl font-bold text-[#eceef2]">
            {workspaceTab === "hitl"
              ? "Phòng Biên Kịch AI (Human-in-the-Loop G0 → G1 → G2)"
              : mode === "edit" && activeEpisode
              ? `Kịch Bản & Form Động — Tập ${activeEpisode.episode_number}`
              : "Tạo Tập Phim Nhanh"}
          </h1>
          <p className="mt-1 text-xs text-[#93a0b4]">
            {workspaceTab === "hitl"
              ? "Tạo kịch bản hoàn toàn mới (có hoặc không cần Gói Phong Cách), góp ý Revise từng vòng và duyệt khóa SHA-256 trước khi đẩy sang Bảng Luồng."
              : mode === "edit" && activeEpisode
              ? "Chỉnh sửa trực tiếp tập đang mở — mọi thay đổi tự đồng bộ sang khối Kịch Bản Tập trên Bảng Luồng (0% hardcode chủ đề)."
              : "Tạo nhanh tập mới trực tiếp từ Chủ đề & Gói Phong Cách có sẵn."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-xl border border-[#252e3b] bg-[#12161c] p-1 text-xs">
            <button
              type="button"
              onClick={() => setWorkspaceTab("hitl")}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
                workspaceTab === "hitl"
                  ? "bg-[#e5a04b] text-[#0b0d10]"
                  : "text-[#93a0b4] hover:text-[#eceef2]"
              }`}
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span>Biên kịch AI có duyệt (G0→G2)</span>
            </button>
            <button
              type="button"
              onClick={() => setWorkspaceTab("quick")}
              className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
                workspaceTab === "quick"
                  ? "bg-[#e5a04b] text-[#0b0d10]"
                  : "text-[#93a0b4] hover:text-[#eceef2]"
              }`}
            >
              <Edit3 className="h-3.5 w-3.5" />
              <span>Sửa nhanh tập đang mở</span>
            </button>
          </div>

          {workspaceTab === "quick" && activeEpisode && mode === "create" && (
            <button
              type="button"
              onClick={() => setMode("edit")}
              className="flex items-center gap-1.5 rounded-xl border border-[#2c384a] bg-[#131820] px-3.5 py-2 text-xs font-medium text-[#cbd5e1] transition hover:border-[#e5a04b]/60 hover:text-[#eceef2]"
            >
              <Edit3 className="h-3.5 w-3.5" />
              <span>Quay lại sửa Tập {activeEpisode.episode_number}</span>
            </button>
          )}
          {workspaceTab === "quick" && (
            <button
              type="button"
              onClick={() => setMode("create")}
              className={`flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold transition ${
                mode === "create"
                  ? "border border-[#e5a04b]/60 bg-[#e5a04b]/15 text-[#e5a04b]"
                  : "bg-[#e5a04b] text-[#0b0d10] hover:bg-[#f0b15f]"
              }`}
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Tạo tập nhanh</span>
            </button>
          )}
        </div>
      </div>

      {workspaceTab === "hitl" ? (
        <ScriptStudioPanel />
      ) : (
        <>

      {savedNoticeVi && (
        <div className="flex items-center justify-between rounded-xl border border-emerald-500/40 bg-emerald-950/30 px-4 py-2.5 text-xs text-emerald-200">
          <span>{savedNoticeVi}</span>
          <button
            type="button"
            onClick={() => setSavedNoticeVi(null)}
            className="text-emerald-300 hover:underline"
          >
            Ẩn
          </button>
        </div>
      )}

      <form onSubmit={(e) => void handleSubmit(e, true)} className="space-y-6">
        {/* Bước 1: Chủ đề & Gói Phong Cách */}
        <section className="rounded-2xl border border-[#232d3b] bg-[#11151c] p-5">
          <div className="mb-4 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#e5a04b]">
            <Sparkles className="h-4 w-4" />
            <span>1. Chủ Đề & Gói Phong Cách</span>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <label className="block space-y-1.5">
              <span className="text-xs font-medium text-[#cbd5e1]">
                Chủ đề (Theme) <span className="text-rose-400">*</span>
              </span>
              <select
                value={selectedThemeId}
                disabled={mode === "edit"}
                onChange={(e) => setSelectedThemeId(e.target.value)}
                className="w-full rounded-xl border border-[#283241] bg-[#161b23] px-3 py-2.5 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none disabled:opacity-65"
              >
                {themes.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name_vi}
                  </option>
                ))}
              </select>
            </label>

            <label className="block space-y-1.5">
              <span className="text-xs font-medium text-[#cbd5e1]">
                Gói Phong Cách & Phiên bản <span className="text-rose-400">*</span>
              </span>
              <select
                value={selectedVersionId}
                onChange={(e) => setSelectedVersionId(e.target.value)}
                className="w-full rounded-xl border border-[#283241] bg-[#161b23] px-3 py-2.5 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
              >
                {themeVersions.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </section>

        {/* Bước 2: Form Động từ themes.brief_schema_json */}
        {activeTheme && (
          <section className="rounded-2xl border border-[#232d3b] bg-[#11151c] p-5">
            <div className="mb-1 flex items-center justify-between">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-[#e5a04b]">
                2. Thông Số Đặc Trưng Theo Chủ Đề: {activeTheme.name_vi}
              </h2>
              <span className="inline-flex items-center gap-1 text-[11px] text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Tự sinh từ lược đồ động
              </span>
            </div>
            {activeTheme.description_vi && (
              <p className="mb-4 text-xs text-[#8d9cb0]">{activeTheme.description_vi}</p>
            )}

            <DynamicBriefForm
              schema={activeTheme.brief_schema_json}
              values={briefValues}
              onChange={setBriefValues}
            />
          </section>
        )}

        {/* Bước 3: Nội dung kịch bản */}
        <section className="space-y-4 rounded-2xl border border-[#232d3b] bg-[#11151c] p-5">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[#e5a04b]">
            <FilePlus2 className="h-4 w-4" />
            <span>
              3. {mode === "edit" ? "Nội Dung Kịch Bản Tập Đang Mở" : "Nội Dung Tập Phim Mới"}
            </span>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
            <label className="block space-y-1.5 md:col-span-2">
              <span className="text-xs font-medium text-[#cbd5e1]">
                Tiêu đề tập phim <span className="text-rose-400">*</span>
              </span>
              <input
                required
                type="text"
                value={titleVi}
                onChange={(e) => setTitleVi(e.target.value)}
                placeholder="Ví dụ: Buổi sáng đầu tiên..."
                className="w-full rounded-xl border border-[#283241] bg-[#161b23] px-3 py-2.5 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
              />
            </label>

            <label className="block space-y-1.5">
              <span className="text-xs font-medium text-[#cbd5e1]">Số tập</span>
              <input
                type="number"
                min={1}
                disabled={mode === "edit"}
                value={episodeNumber}
                onChange={(e) => setEpisodeNumber(Number(e.target.value) || 1)}
                className="w-full rounded-xl border border-[#283241] bg-[#161b23] px-3 py-2.5 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none disabled:opacity-65"
              />
            </label>

            <label className="block space-y-1.5">
              <span className="text-xs font-medium text-[#cbd5e1]">Tỷ lệ khung hình</span>
              <select
                value={aspectRatio}
                disabled={mode === "edit"}
                onChange={(e) =>
                  setAspectRatio(e.target.value as "9:16" | "16:9" | "1:1")
                }
                className="w-full rounded-xl border border-[#283241] bg-[#161b23] px-3 py-2.5 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none disabled:opacity-65"
              >
                <option value="9:16">9:16 (Dọc TikTok/Reels)</option>
                <option value="16:9">16:9 (Ngang YouTube)</option>
                <option value="1:1">1:1 (Vuông)</option>
              </select>
            </label>
          </div>

          <label className="block space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-medium text-[#cbd5e1]">
                Kịch bản & lời dẫn tiếng Việt
              </span>
              <span className={`font-mono-tech text-[11px] ${pacingStatus.color}`}>
                {wordCount} từ · {pacingStatus.label}
              </span>
            </div>
            <textarea
              rows={7}
              value={rawScriptVi}
              onChange={(e) => setRawScriptVi(e.target.value)}
              placeholder="Mô tả mạch cảm xúc 3–4 phân cảnh (ưu tiên bối cảnh & đạo cụ, hạn chế cận mặt đối thoại)..."
              className="w-full rounded-xl border border-[#283241] bg-[#161b23] px-3.5 py-3 text-[14px] leading-relaxed text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
            />
          </label>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#202936] pt-4">
            <div className="flex flex-wrap items-center gap-3">
              <label className="flex items-center gap-2 text-xs text-[#93a0b4]">
                <span>Thời lượng mục tiêu:</span>
                <input
                  type="number"
                  min={10}
                  max={60}
                  disabled={mode === "edit"}
                  value={targetDurationSec}
                  onChange={(e) => setTargetDurationSec(Number(e.target.value) || 20)}
                  className="font-mono-tech w-16 rounded-lg border border-[#283241] bg-[#161b23] px-2 py-1 text-center text-xs text-[#eceef2] disabled:opacity-65"
                />
                <span>giây</span>
              </label>

              {mode === "create" && (
                <label className="flex items-center gap-2 text-xs text-[#93a0b4]">
                  <span>Mẫu luồng:</span>
                  <select
                    value={graphTemplate}
                    onChange={(e) =>
                      setGraphTemplate(
                        e.target.value as "fast_8" | "cinematic_11" | "lipsync_12"
                      )
                    }
                    className="rounded-lg border border-[#283241] bg-[#161b23] px-2.5 py-1 text-xs text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                  >
                    <option value="cinematic_11">
                      Điện ảnh V7 + Audio-First + QA (11 khối · Khuyên dùng)
                    </option>
                    <option value="lipsync_12">
                      Thoại &amp; Lip-Sync InfiniteTalk V7 (12 khối)
                    </option>
                    <option value="fast_8">Nhanh (8 khối cơ bản)</option>
                  </select>
                </label>
              )}
            </div>

            <div className="flex items-center gap-2">
              {mode === "edit" && activeEpisode && (
                <button
                  type="button"
                  disabled={loading || !titleVi.trim() || !selectedVersionId}
                  onClick={(e) => void handleSubmit(e, false)}
                  className="flex items-center gap-2 rounded-xl border border-[#2e3a4d] bg-[#151b24] px-4 py-2.5 text-xs font-semibold text-[#eceef2] transition hover:border-[#e5a04b]/60 hover:text-[#e5a04b] disabled:opacity-50"
                >
                  <Save className="h-4 w-4" />
                  <span>Lưu thay đổi</span>
                </button>
              )}

              <button
                type="submit"
                disabled={loading || !titleVi.trim() || !selectedVersionId}
                className="flex items-center gap-2 rounded-xl bg-[#e5a04b] px-5 py-2.5 text-xs font-semibold text-[#0b0d10] transition hover:bg-[#f0b15f] disabled:opacity-50"
              >
                <span>
                  {mode === "edit" && activeEpisode
                    ? "Lưu Kịch Bản & Mở Bảng Luồng"
                    : "Tạo Tập Phim & Mở Bảng Luồng"}
                </span>
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        </section>
      </form>
        </>
      )}
    </div>
  );
}
