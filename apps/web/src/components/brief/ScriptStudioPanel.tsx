"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  History,
  Loader2,
  MessageSquarePlus,
  Play,
  Plus,
  RefreshCw,
  Save,
  Sparkles,
  Square,
  Trash2,
  Volume2,
} from "lucide-react";
import {
  createScriptSession,
  decideScriptGate,
  deleteScriptSession,
  fetchScriptSessionDetail,
  fetchScriptSessions,
  fetchScriptVoices,
  promoteScriptToEpisode,
  resolveApiUrl,
  runScriptSession,
  selectOrUpdateScriptConcept,
  updateScriptFacts,
  updateScriptScreenplay,
} from "@/lib/api";
import { useStudioStore } from "@/store/useStudioStore";
import type {
  GraphTemplateId,
  ScriptConcept,
  ScriptFact,
  ScriptScreenplay,
  ScriptSessionDetail,
  ScriptSessionSummary,
  VoicePresetItem,
} from "@/types/studio";

const STATUS_BADGE: Record<string, { label: string; cls: string }> = {
  DRAFT: {
    label: "Nháp",
    cls: "border-slate-500/40 bg-slate-500/15 text-slate-300",
  },
  NEEDS_G0: {
    label: "Chờ duyệt G0",
    cls: "border-amber-500/45 bg-amber-500/15 text-amber-200",
  },
  NEEDS_G1: {
    label: "Chờ duyệt G1",
    cls: "border-sky-500/45 bg-sky-500/15 text-sky-200",
  },
  READY_FOR_SCREENPLAY: {
    label: "Sẵn sàng viết cảnh",
    cls: "border-violet-500/45 bg-violet-500/15 text-violet-200",
  },
  NEEDS_G2: {
    label: "Chờ duyệt G2",
    cls: "border-[#e5a04b]/55 bg-[#e5a04b]/15 text-[#f6c478]",
  },
  APPROVED_G2: {
    label: "Đã duyệt G2",
    cls: "border-emerald-500/45 bg-emerald-500/15 text-emerald-300",
  },
  REJECTED: {
    label: "Đã từ chối",
    cls: "border-rose-500/45 bg-rose-500/15 text-rose-300",
  },
};

export function ScriptStudioPanel() {
  const router = useRouter();
  const { stylePacks, themes, bootstrapStudio, selectEpisode, setError } =
    useStudioStore();

  const [sessions, setSessions] = useState<ScriptSessionSummary[]>([]);
  const [voices, setVoices] = useState<VoicePresetItem[]>([]);
  const [playingVoiceId, setPlayingVoiceId] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ScriptSessionDetail | null>(null);
  const [creatingNew, setCreatingNew] = useState(false);
  const [busy, setBusy] = useState(false);
  const [noticeVi, setNoticeVi] = useState<string | null>(null);

  // Form tạo kịch bản hoàn toàn mới (không cần Style Pack)
  const [topic, setTopic] = useState("");
  const [audience, setAudience] = useState("khán giả Việt");
  const [targetSec, setTargetSec] = useState(20);
  const [defaultVoice, setDefaultVoice] = useState("");
  const [notes, setNotes] = useState("");
  const [needsFacts, setNeedsFacts] = useState(false);

  // Draft chỉnh sửa trực tiếp G0 / G1 / G2
  const [factsDraft, setFactsDraft] = useState<ScriptFact[]>([]);
  const [conceptDraft, setConceptDraft] = useState<ScriptConcept | null>(null);
  const [screenplayDraft, setScreenplayDraft] =
    useState<ScriptScreenplay | null>(null);

  // Góp ý Human-in-the-loop (Revise)
  const [g1Note, setG1Note] = useState("");
  const [g2Note, setG2Note] = useState("");

  // Cấu hình Đẩy sang Bảng Luồng (tùy chọn có hoặc không có Style Pack)
  const [promoteTitle, setPromoteTitle] = useState("");
  const [promotePackVerId, setPromotePackVerId] = useState<string>("");
  const [promoteAspect, setPromoteAspect] = useState<"9:16" | "16:9" | "1:1">(
    "9:16"
  );
  const [promoteTemplate, setPromoteTemplate] =
    useState<GraphTemplateId>("cinematic_11");

  const loadList = async (keepSelected?: string | null) => {
    try {
      const list = await fetchScriptSessions();
      setSessions(list);
      const nextId =
        keepSelected ??
        (selectedId && list.some((s) => s.session_id === selectedId)
          ? selectedId
          : list[0]?.session_id ?? null);
      if (nextId && !creatingNew) {
        setSelectedId(nextId);
      } else if (list.length === 0) {
        setCreatingNew(true);
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Không thể tải danh sách phiên kịch bản."
      );
    }
  };

  useEffect(() => {
    void loadList();
    void fetchScriptVoices()
      .then((list) => setVoices(list))
      .catch(() => setVoices([]));
    return () => {
      if (audioRef.current) {
        audioRef.current.pause();
        audioRef.current = null;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const toggleVoicePreview = (voiceId: string) => {
    if (playingVoiceId === voiceId && audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
      setPlayingVoiceId(null);
      return;
    }
    const found = voices.find(
      (v) => v.voice_id.toLowerCase() === voiceId.trim().toLowerCase()
    );
    if (!found?.preview_url) return;
    if (audioRef.current) {
      audioRef.current.pause();
    }
    const audio = new Audio(resolveApiUrl(found.preview_url));
    audioRef.current = audio;
    setPlayingVoiceId(found.voice_id);
    audio.onended = () => setPlayingVoiceId(null);
    audio.onerror = () => {
      setPlayingVoiceId(null);
      setError(`Không phát được file nghe thử giọng '${found.voice_id}'. Hãy chắc chắn Backend đã restart.`);
    };
    void audio.play().catch((err) => {
      setPlayingVoiceId(null);
      setError(
        `Trình duyệt không phát được audio nghe thử: ${err instanceof Error ? err.message : "lỗi không xác định"}`
      );
    });
  };

  const renderVoiceSelector = (
    value: string,
    onChange: (nextVoice: string) => void,
    allowEmpty = false
  ) => {
    const matched = voices.find(
      (v) => v.voice_id.toLowerCase() === value.trim().toLowerCase()
    );
    const isInvalidLegacy = Boolean(value.trim()) && voices.length > 0 && !matched;
    const isPlaying = Boolean(matched && playingVoiceId === matched.voice_id);

    return (
      <div className="space-y-1">
        <div className="flex items-center gap-1.5">
          <select
            value={matched ? matched.voice_id : allowEmpty ? "" : value}
            onChange={(e) => onChange(e.target.value)}
            className={`min-w-0 flex-1 rounded-lg border bg-[#141922] px-2.5 py-2 text-xs text-[#eceef2] focus:border-[#e5a04b] focus:outline-none ${
              isInvalidLegacy ? "border-amber-500/70" : "border-[#283241]"
            }`}
          >
            {allowEmpty && (
              <option value="">Tự động chọn theo Concept</option>
            )}
            {isInvalidLegacy && (
              <option value={value}>⚠ {value} (chưa khớp preset)</option>
            )}
            {voices.map((v) => (
              <option key={v.voice_id} value={v.voice_id}>
                {v.label}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={!matched?.preview_url}
            onClick={() => matched && toggleVoicePreview(matched.voice_id)}
            className={`flex shrink-0 items-center gap-1 rounded-lg border px-2.5 py-2 text-[11px] font-medium transition disabled:opacity-40 ${
              isPlaying
                ? "border-[#e5a04b] bg-[#e5a04b]/20 text-[#e5a04b]"
                : "border-[#2f3b4d] bg-[#18202c] text-[#cbd5e1] hover:border-[#e5a04b]/60 hover:text-[#e5a04b]"
            }`}
            title="Nghe thử giọng đọc VieNeu-TTS"
          >
            {isPlaying ? (
              <>
                <Square className="h-3 w-3 fill-current" />
                <span>Dừng</span>
              </>
            ) : (
              <>
                <Volume2 className="h-3.5 w-3.5" />
                <span>Nghe thử</span>
              </>
            )}
          </button>
        </div>
        {isInvalidLegacy && (
          <div className="text-[11px] text-amber-300">
            Giọng &ldquo;{value}&rdquo; không có trong preset VieNeu-TTS — hãy chọn lại từ danh sách trên để đo TTS.
          </div>
        )}
      </div>
    );
  };

  useEffect(() => {
    if (!selectedId || creatingNew) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const d = await fetchScriptSessionDetail(selectedId);
        if (cancelled) return;
        setDetail(d);
        setFactsDraft(d.facts ?? []);
        setConceptDraft(d.concept ?? d.concepts[0] ?? null);
        setScreenplayDraft(d.screenplay ?? null);
        setPromoteTitle(d.brief.topic);
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : "Không thể tải chi tiết phiên."
          );
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedId, creatingNew, setError]);

  const syncDetail = (d: ScriptSessionDetail, msg?: string) => {
    setDetail(d);
    setFactsDraft(d.facts ?? []);
    setConceptDraft(d.concept ?? d.concepts[0] ?? null);
    setScreenplayDraft(d.screenplay ?? null);
    setPromoteTitle(d.brief.topic);
    if (msg) setNoticeVi(msg);
    void loadList(d.session_id);
  };

  const handleCreateSession = async (autoRun: boolean) => {
    if (!topic.trim()) return;
    setBusy(true);
    setError(null);
    setNoticeVi(null);
    try {
      const created = await createScriptSession({
        topic: topic.trim(),
        audience: audience.trim() || "khán giả Việt",
        target_duration_sec: targetSec,
        needs_facts: needsFacts,
        default_voice: defaultVoice.trim(),
        notes: notes.trim(),
        auto_run: autoRun,
      });
      setCreatingNew(false);
      setSelectedId(created.session_id);
      syncDetail(
        created,
        autoRun
          ? `Đã tạo phiên '${created.session_id}' và chạy AI tới cổng ${created.paused_at_gate ?? "tiếp theo"}.`
          : `Đã tạo phiên nháp '${created.session_id}'.`
      );
      setTopic("");
      setNotes("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Tạo phiên kịch bản thất bại.");
    } finally {
      setBusy(false);
    }
  };

  const handleRunNext = async () => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    setNoticeVi(null);
    try {
      const next = await runScriptSession(detail.session_id);
      syncDetail(
        next,
        next.paused_at_gate
          ? `AI đã hoàn tất và dừng tại cổng ${next.paused_at_gate}: ${next.reason_vi || "mời bạn duyệt."}`
          : "Đã hoàn tất chạy biên kịch AI."
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lỗi chạy biên kịch AI.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveFacts = async () => {
    if (!detail) return;
    setBusy(true);
    try {
      const next = await updateScriptFacts(detail.session_id, factsDraft);
      syncDetail(next, "Đã lưu danh sách dữ kiện G0.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lưu dữ kiện thất bại.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveConcept = async (conceptToSave: ScriptConcept) => {
    if (!detail) return;
    setBusy(true);
    try {
      const next = await selectOrUpdateScriptConcept(
        detail.session_id,
        conceptToSave
      );
      syncDetail(next, `Đã lưu phương án Concept '${conceptToSave.id}'.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lưu Concept thất bại.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveScreenplay = async () => {
    if (!detail || !screenplayDraft) return;
    setBusy(true);
    try {
      const next = await updateScriptScreenplay(
        detail.session_id,
        screenplayDraft
      );
      syncDetail(next, "Đã lưu chỉnh sửa kịch bản & cập nhật thời lượng từng cảnh.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lưu kịch bản thất bại.");
    } finally {
      setBusy(false);
    }
  };

  const handleDecide = async (
    gate: "G0" | "G1" | "G2",
    action: "approve" | "revise",
    note: string
  ) => {
    if (!detail) return;
    if (action === "revise" && !note.trim()) {
      setError("Vui lòng nhập nhận xét góp ý trước khi yêu cầu AI viết lại.");
      return;
    }
    setBusy(true);
    setError(null);
    setNoticeVi(null);
    try {
      if (gate === "G1" && action === "approve" && conceptDraft) {
        await selectOrUpdateScriptConcept(detail.session_id, conceptDraft);
      }
      if (gate === "G2" && action === "approve" && screenplayDraft) {
        await updateScriptScreenplay(detail.session_id, screenplayDraft);
      }
      const next = await decideScriptGate(detail.session_id, {
        gate,
        action,
        reviewer: "Đạo diễn",
        note: note.trim(),
        auto_run: true,
      });
      if (gate === "G1") setG1Note("");
      if (gate === "G2") setG2Note("");
      syncDetail(
        next,
        action === "approve"
          ? `Đã duyệt ${gate} (khóa SHA-256). ${next.gate_reason}`
          : `Đã gửi góp ý Revise ở ${gate} và AI đã sinh phiên bản mới.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : `Lỗi quyết định cổng ${gate}.`);
    } finally {
      setBusy(false);
    }
  };

  const handlePromote = async () => {
    if (!detail) return;
    setBusy(true);
    setError(null);
    try {
      const res = await promoteScriptToEpisode(detail.session_id, {
        title_vi: promoteTitle.trim() || detail.brief.topic,
        style_pack_version_id: promotePackVerId || null,
        aspect_ratio: promoteAspect,
        graph_template: promoteTemplate,
      });
      await bootstrapStudio();
      await selectEpisode(res.episode_id);
      router.push("/graph");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Không thể đẩy kịch bản sang Bảng Luồng."
      );
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteSession = async (sessionId: string, topicLabel: string) => {
    const ok = window.confirm(
      `Xóa phiên kịch bản "${topicLabel}"? Thao tác này sẽ xóa toàn bộ file nháp của phiên này.`
    );
    if (!ok) return;
    setBusy(true);
    setError(null);
    try {
      await deleteScriptSession(sessionId);
      const remaining = sessions.filter((s) => s.session_id !== sessionId);
      setSessions(remaining);
      if (selectedId === sessionId) {
        if (remaining.length > 0) {
          setSelectedId(remaining[0].session_id);
          setCreatingNew(false);
        } else {
          setSelectedId(null);
          setDetail(null);
          setCreatingNew(true);
        }
      }
      setNoticeVi(`Đã xóa phiên kịch bản '${sessionId}'.`);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Không thể xóa phiên kịch bản."
      );
    } finally {
      setBusy(false);
    }
  };

  const allStyleVersions = stylePacks.flatMap((pack) => {
    const th = themes.find((t) => t.id === pack.theme_id);
    return pack.versions.map((ver) => ({
      id: ver.id,
      label: `${pack.name_vi} — ${ver.version_tag} (${th?.name_vi ?? "Chủ đề"})`,
    }));
  });

  const timingMap = new Map(
    (detail?.timing?.scenes ?? []).map((st) => [st.scene_id, st])
  );

  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-[300px_1fr]">
      {/* Cột trái: Danh sách phiên kịch bản độc lập */}
      <aside className="flex flex-col rounded-2xl border border-[#232d3b] bg-[#11151c] p-4">
        <button
          type="button"
          onClick={() => {
            setCreatingNew(true);
            setNoticeVi(null);
          }}
          className="mb-3.5 flex w-full items-center justify-center gap-1.5 rounded-xl bg-[#e5a04b] px-3.5 py-2.5 text-[13px] font-semibold text-[#0b0d10] transition hover:bg-[#f0b15f]"
        >
          <Plus className="h-4 w-4" />
          <span>Kịch bản hoàn toàn mới</span>
        </button>

        <div className="mb-2.5 flex items-center justify-between px-1">
          <span className="text-xs font-semibold uppercase tracking-wider text-[#8d9cb0]">
            Phiên biên kịch ({sessions.length})
          </span>
          <button
            type="button"
            onClick={() => void loadList()}
            className="text-[#8d9cb0] hover:text-[#eceef2]"
            title="Tải lại danh sách"
          >
            <RefreshCw className="h-4 w-4" />
          </button>
        </div>

        <div className="max-h-[760px] space-y-2.5 overflow-y-auto pr-0.5">
          {sessions.length === 0 ? (
            <div className="rounded-xl border border-dashed border-[#2a3444] p-4 text-center text-[13px] text-[#8d9cb0]">
              Chưa có phiên kịch bản nào. Bấm nút vàng phía trên để tạo mới tự do.
            </div>
          ) : (
            sessions.map((s) => {
              const badge = STATUS_BADGE[s.stage_status] ?? STATUS_BADGE.DRAFT;
              const active = !creatingNew && selectedId === s.session_id;
              return (
                <div
                  key={s.session_id}
                  className={`group flex items-start gap-2 rounded-xl border p-3 transition ${
                    active
                      ? "border-[#e5a04b]/65 bg-[#e5a04b]/10"
                      : "border-[#222c3b] bg-[#141922] hover:border-[#334155]"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => {
                      setCreatingNew(false);
                      setSelectedId(s.session_id);
                      setNoticeVi(null);
                    }}
                    className="min-w-0 flex-1 text-left"
                  >
                    <div className="line-clamp-2 text-[13px] font-semibold leading-snug text-[#eceef2]">
                      {s.topic}
                    </div>
                    <div className="mt-2 flex items-center justify-between gap-2">
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${badge.cls}`}
                      >
                        {badge.label}
                      </span>
                      <span className="font-mono-tech text-[11px] text-[#7f8ea3]">
                        {s.target_duration_sec}s
                      </span>
                    </div>
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDeleteSession(s.session_id, s.topic)}
                    className="shrink-0 rounded-lg border border-transparent p-1.5 text-[#7f8ea3] transition hover:border-rose-500/40 hover:bg-rose-500/15 hover:text-rose-300 disabled:opacity-40"
                    title="Xóa phiên kịch bản này"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              );
            })
          )}
        </div>
      </aside>

      {/* Cột phải: Form tạo mới HOẶC Workspace duyệt G0 -> G1 -> G2 */}
      <div className="space-y-5">
        {noticeVi && (
          <div className="flex items-center justify-between rounded-xl border border-emerald-500/40 bg-emerald-950/30 px-4 py-2.5 text-xs text-emerald-200">
            <span>{noticeVi}</span>
            <button
              type="button"
              onClick={() => setNoticeVi(null)}
              className="text-emerald-300 hover:underline"
            >
              Ẩn
            </button>
          </div>
        )}

        {creatingNew || !detail ? (
          <section className="space-y-4 rounded-2xl border border-[#232d3b] bg-[#11151c] p-5">
            <div>
              <h2 className="font-editorial text-lg font-bold text-[#eceef2]">
                Tạo Kịch Bản Mới (Không cần Style Pack)
              </h2>
              <p className="mt-1 text-xs text-[#93a0b4]">
                Nhập Brief ý tưởng tự do — AI sinh 3 Concept để bạn chọn hoặc Revise (Cổng G1), rồi viết Screenplay &amp; đo thời lượng TTS để duyệt (Cổng G2) trước khi đẩy sang Node Graph.
              </p>
            </div>

            <label className="block space-y-1.5">
              <span className="text-xs font-medium text-[#cbd5e1]">
                Ý tưởng / Plot phim ngắn <span className="text-rose-400">*</span>
              </span>
              <textarea
                rows={4}
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                placeholder="Ví dụ: Quán cà phê nhỏ giữa đêm mưa Sài Gòn và cuộc gặp bất ngờ giữa hai người bạn cũ..."
                className="w-full rounded-xl border border-[#283241] bg-[#161b23] px-3.5 py-2.5 text-[14px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
              />
            </label>

            <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
              <label className="block space-y-1.5">
                <span className="text-xs font-medium text-[#cbd5e1]">
                  Audience (Khán giả mục tiêu)
                </span>
                <input
                  type="text"
                  value={audience}
                  onChange={(e) => setAudience(e.target.value)}
                  className="w-full rounded-xl border border-[#283241] bg-[#161b23] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                />
              </label>

              <label className="block space-y-1.5">
                <span className="text-xs font-medium text-[#cbd5e1]">
                  Duration mục tiêu (giây)
                </span>
                <input
                  type="number"
                  min={10}
                  max={60}
                  value={targetSec}
                  onChange={(e) => setTargetSec(Number(e.target.value) || 20)}
                  className="font-mono-tech w-full rounded-xl border border-[#283241] bg-[#161b23] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                />
              </label>

              <div className="block space-y-1.5">
                <span className="text-xs font-medium text-[#cbd5e1]">
                  Default Voice (VieNeu-TTS · có nghe thử)
                </span>
                {renderVoiceSelector(defaultVoice, setDefaultVoice, true)}
              </div>
            </div>

            <label className="block space-y-1.5">
              <span className="text-xs font-medium text-[#cbd5e1]">
                Director Notes / Mood / Ràng buộc (tùy chọn)
              </span>
              <textarea
                rows={3}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Ví dụ: Tone ấm áp, ít dialogue, có khoảng lặng cuối phim..."
                className="w-full rounded-xl border border-[#283241] bg-[#161b23] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
              />
            </label>

            <label className="flex items-start justify-between gap-3 rounded-xl border border-[#222c3b] bg-[#141922] px-3.5 py-2.5">
              <div className="space-y-0.5">
                <div className="text-xs font-medium text-[#cbd5e1]">
                  Bật Fact-check (Cổng G0)
                </div>
                <div className="text-[11px] text-[#8d9cb0]">
                  Chỉ bật cho phim lịch sử / tài liệu cần khóa nguồn sự thật (facts.json) trước khi AI viết để chống bịa đặt; phim hư cấu / đời thường để tắt.
                </div>
              </div>
              <input
                type="checkbox"
                checked={needsFacts}
                onChange={(e) => setNeedsFacts(e.target.checked)}
                className="mt-0.5 h-4 w-4 shrink-0 accent-[#e5a04b]"
              />
            </label>

            <div className="flex flex-wrap justify-end gap-2.5 pt-2">
              <button
                type="button"
                disabled={busy || !topic.trim()}
                onClick={() => void handleCreateSession(false)}
                className="rounded-xl border border-[#2f3b4d] bg-[#161b23] px-4 py-2.5 text-xs font-medium text-[#cbd5e1] transition hover:border-[#e5a04b]/60 hover:text-[#eceef2] disabled:opacity-50"
              >
                Chỉ lưu Brief nháp
              </button>
              <button
                type="button"
                disabled={busy || !topic.trim()}
                onClick={() => void handleCreateSession(true)}
                className="flex items-center gap-2 rounded-xl bg-[#e5a04b] px-5 py-2.5 text-xs font-semibold text-[#0b0d10] transition hover:bg-[#f0b15f] disabled:opacity-50"
              >
                {busy ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Sparkles className="h-4 w-4" />
                )}
                <span>Tạo &amp; Chạy AI sinh 3 Concept</span>
              </button>
            </div>
          </section>
        ) : (
          <>
            {/* Header & Thanh tiến độ G0 -> G1 -> G2 -> Graph */}
            <section className="space-y-3 rounded-2xl border border-[#232d3b] bg-[#11151c] p-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="font-editorial text-lg font-bold text-[#eceef2]">
                      {detail.brief.topic}
                    </h2>
                    <span
                      className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                        (STATUS_BADGE[detail.stage_status] ?? STATUS_BADGE.DRAFT)
                          .cls
                      }`}
                    >
                      {(STATUS_BADGE[detail.stage_status] ?? STATUS_BADGE.DRAFT)
                        .label}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-[#93a0b4]">
                    {detail.gate_reason}
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  {detail.history_count > 0 && (
                    <span className="inline-flex items-center gap-1 rounded-lg border border-[#263142] bg-[#141922] px-2.5 py-1 text-[11px] text-[#9fb0c7]">
                      <History className="h-3.5 w-3.5" />
                      {detail.history_count} bản lưu lịch sử
                    </span>
                  )}
                  {(detail.stage_status === "DRAFT" ||
                    detail.stage_status === "READY_FOR_SCREENPLAY") && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleRunNext()}
                      className="flex items-center gap-1.5 rounded-xl bg-[#e5a04b] px-4 py-2 text-xs font-semibold text-[#0b0d10] hover:bg-[#f0b15f] disabled:opacity-50"
                    >
                      {busy ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Play className="h-3.5 w-3.5 fill-current" />
                      )}
                      <span>Chạy AI bước tiếp theo</span>
                    </button>
                  )}
                </div>
              </div>

              {detail.validation_errors.length > 0 && (
                <div className="rounded-xl border border-amber-500/40 bg-amber-950/25 p-3 text-xs text-amber-200">
                  <div className="mb-1 flex items-center gap-1.5 font-semibold">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    <span>Cảnh báo kiểm định kịch bản:</span>
                  </div>
                  <ul className="list-disc space-y-0.5 pl-4">
                    {detail.validation_errors.map((err, i) => (
                      <li key={i}>{err}</li>
                    ))}
                  </ul>
                </div>
              )}
            </section>

            {/* CỔNG G0: Dữ kiện thực tế (chỉ hiện khi needs_facts=true) */}
            {detail.brief.needs_facts && (
              <section className="space-y-3 rounded-2xl border border-[#232d3b] bg-[#11151c] p-5">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-bold text-[#e5a04b]">
                    Cổng G0 — Kiểm Chứng Dữ Kiện Thực Tế
                  </h3>
                  <button
                    type="button"
                    onClick={() =>
                      setFactsDraft((prev) => [
                        ...prev,
                        {
                          id: `f_${prev.length + 1}`,
                          claim: "",
                          source_url: "https://",
                          confidence: "high",
                        },
                      ])
                    }
                    className="flex items-center gap-1 rounded-lg border border-[#2f3b4d] bg-[#161b23] px-2.5 py-1 text-xs text-[#cbd5e1] hover:border-[#e5a04b]/60"
                  >
                    <Plus className="h-3.5 w-3.5" /> Thêm dữ kiện
                  </button>
                </div>

                <div className="space-y-2">
                  {factsDraft.map((f, idx) => (
                    <div
                      key={idx}
                      className="grid grid-cols-1 gap-2 rounded-xl border border-[#222c3b] bg-[#141922] p-3 md:grid-cols-[1fr_240px_40px]"
                    >
                      <input
                        type="text"
                        placeholder="Nội dung dữ kiện..."
                        value={f.claim}
                        onChange={(e) =>
                          setFactsDraft((prev) =>
                            prev.map((item, i) =>
                              i === idx
                                ? { ...item, claim: e.target.value }
                                : item
                            )
                          )
                        }
                        className="rounded-lg border border-[#283241] bg-[#0f131a] px-2.5 py-1.5 text-xs text-[#eceef2]"
                      />
                      <input
                        type="text"
                        placeholder="URL nguồn dẫn..."
                        value={f.source_url}
                        onChange={(e) =>
                          setFactsDraft((prev) =>
                            prev.map((item, i) =>
                              i === idx
                                ? { ...item, source_url: e.target.value }
                                : item
                            )
                          )
                        }
                        className="rounded-lg border border-[#283241] bg-[#0f131a] px-2.5 py-1.5 text-xs text-[#eceef2]"
                      />
                      <button
                        type="button"
                        onClick={() =>
                          setFactsDraft((prev) =>
                            prev.filter((_, i) => i !== idx)
                          )
                        }
                        className="flex items-center justify-center rounded-lg border border-rose-500/35 bg-rose-500/10 text-rose-300"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>

                <div className="flex flex-wrap justify-end gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleSaveFacts()}
                    className="flex items-center gap-1.5 rounded-xl border border-[#2f3b4d] bg-[#161b23] px-3.5 py-2 text-xs text-[#cbd5e1]"
                  >
                    <Save className="h-3.5 w-3.5" /> Lưu dữ kiện
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDecide("G0", "approve", "")}
                    className="flex items-center gap-1.5 rounded-xl bg-emerald-500 px-4 py-2 text-xs font-semibold text-[#0b0d10]"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" /> Duyệt G0 &amp; Sinh 3 Concept
                  </button>
                </div>
              </section>
            )}

            {/* CỔNG G1: Chọn 1 trong 3 Concept + Sửa nhanh nhân vật + Revise / Approve */}
            {(detail.concepts.length > 0 || conceptDraft) && (
              <section className="space-y-4 rounded-2xl border border-[#232d3b] bg-[#11151c] p-5">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-bold text-[#e5a04b]">
                    Cổng G1 — Chọn Concept &amp; Chốt Nhân Vật / Giọng Đọc
                  </h3>
                  {detail.reviews.G1.length > 0 && (
                    <span className="text-[11px] text-[#8d9cb0]">
                      Lịch sử G1: {detail.reviews.G1.length} lượt quyết định
                    </span>
                  )}
                </div>

                {detail.concepts.length > 0 && (
                  <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                    {detail.concepts.map((c) => {
                      const picked = conceptDraft?.id === c.id;
                      return (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => setConceptDraft(c)}
                          className={`flex flex-col justify-between rounded-xl border p-3.5 text-left transition ${
                            picked
                              ? "border-[#e5a04b] bg-[#e5a04b]/10"
                              : "border-[#222c3b] bg-[#141922] hover:border-[#374457]"
                          }`}
                        >
                          <div className="space-y-2">
                            <div className="flex items-center justify-between">
                              <span className="font-mono-tech text-[11px] font-bold text-[#e5a04b]">
                                {c.id}
                              </span>
                              {picked && (
                                <CheckCircle2 className="h-4 w-4 text-[#e5a04b]" />
                              )}
                            </div>
                            <div className="text-xs font-semibold leading-snug text-[#eceef2]">
                              {c.logline}
                            </div>
                            <div className="text-[11px] text-[#9fb0c7]">
                              <strong>Plot / Conflict:</strong> {c.conflict}
                            </div>
                          </div>
                          <div className="mt-3 border-t border-[#222c3b] pt-2 text-[11px] text-[#8d9cb0]">
                            {c.characters.map((ch) => `${ch.name} (${ch.voice})`).join(" · ")}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )}

                {/* Sửa tay trực tiếp toàn bộ Concept đang chọn (Logline, Plot, Nhân vật, Bối cảnh) */}
                {conceptDraft && (
                  <div className="space-y-4 rounded-xl border border-[#243041] bg-[#141922] p-5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-sm font-semibold text-[#eceef2]">
                        Chỉnh tay Concept đang chọn ({conceptDraft.id})
                      </span>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleSaveConcept(conceptDraft)}
                        className="flex items-center gap-1.5 rounded-lg border border-[#e5a04b]/50 bg-[#e5a04b]/15 px-3.5 py-2 text-xs font-semibold text-[#e5a04b] hover:bg-[#e5a04b]/25"
                      >
                        <Save className="h-3.5 w-3.5" /> Lưu chỉnh tay Concept
                      </button>
                    </div>

                    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                      <label className="block space-y-1.5">
                        <span className="text-xs font-medium text-[#9fb0c7]">Logline</span>
                        <textarea
                          rows={3}
                          value={conceptDraft.logline}
                          onChange={(e) =>
                            setConceptDraft((prev) =>
                              prev ? { ...prev, logline: e.target.value } : prev
                            )
                          }
                          className="w-full rounded-xl border border-[#283241] bg-[#0f131a] px-3 py-2 text-[13px] leading-relaxed text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                        />
                      </label>
                      <label className="block space-y-1.5">
                        <span className="text-xs font-medium text-[#9fb0c7]">Plot / Conflict</span>
                        <textarea
                          rows={3}
                          value={conceptDraft.conflict}
                          onChange={(e) =>
                            setConceptDraft((prev) =>
                              prev ? { ...prev, conflict: e.target.value } : prev
                            )
                          }
                          className="w-full rounded-xl border border-[#283241] bg-[#0f131a] px-3 py-2 text-[13px] leading-relaxed text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                        />
                      </label>
                    </div>

                    <label className="block space-y-1.5">
                      <span className="text-xs font-medium text-[#9fb0c7]">Message (Thông điệp)</span>
                      <input
                        type="text"
                        value={conceptDraft.message}
                        onChange={(e) =>
                          setConceptDraft((prev) =>
                            prev ? { ...prev, message: e.target.value } : prev
                          )
                        }
                        className="w-full rounded-xl border border-[#283241] bg-[#0f131a] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                      />
                    </label>

                    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                      {conceptDraft.characters.map((ch, idx) => (
                        <div
                          key={ch.id}
                          className="space-y-3 rounded-xl border border-[#222c3b] bg-[#0f131a] p-4"
                        >
                          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                            <label className="space-y-1">
                              <span className="text-xs font-medium text-[#9fb0c7]">
                                Character Name ({ch.id})
                              </span>
                              <input
                                type="text"
                                value={ch.name}
                                onChange={(e) =>
                                  setConceptDraft((prev) =>
                                    prev
                                      ? {
                                          ...prev,
                                          characters: prev.characters.map(
                                            (item, i) =>
                                              i === idx
                                                ? { ...item, name: e.target.value }
                                                : item
                                          ),
                                        }
                                      : prev
                                  )
                                }
                                className="w-full rounded-lg border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                              />
                            </label>
                            <div className="space-y-1">
                              <span className="text-xs font-medium text-[#9fb0c7]">
                                Voice preset (VieNeu-TTS)
                              </span>
                              {renderVoiceSelector(ch.voice, (nextVoice) =>
                                setConceptDraft((prev) =>
                                  prev
                                    ? {
                                        ...prev,
                                        characters: prev.characters.map(
                                          (item, i) =>
                                            i === idx
                                              ? { ...item, voice: nextVoice }
                                              : item
                                        ),
                                      }
                                    : prev
                                )
                              )}
                            </div>
                          </div>

                          <label className="block space-y-1">
                            <span className="text-xs font-medium text-[#9fb0c7]">
                              Appearance (Ngoại hình chi tiết)
                            </span>
                            <textarea
                              rows={3}
                              value={ch.appearance}
                              onChange={(e) =>
                                setConceptDraft((prev) =>
                                  prev
                                    ? {
                                        ...prev,
                                        characters: prev.characters.map(
                                          (item, i) =>
                                            i === idx
                                              ? { ...item, appearance: e.target.value }
                                              : item
                                        ),
                                      }
                                    : prev
                                )
                              }
                              className="w-full rounded-lg border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] leading-relaxed text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                            />
                          </label>

                          <label className="block space-y-1">
                            <span className="text-xs font-medium text-[#9fb0c7]">
                              Costume (Trang phục chi tiết)
                            </span>
                            <textarea
                              rows={3}
                              value={ch.costume}
                              onChange={(e) =>
                                setConceptDraft((prev) =>
                                  prev
                                    ? {
                                        ...prev,
                                        characters: prev.characters.map(
                                          (item, i) =>
                                            i === idx
                                              ? { ...item, costume: e.target.value }
                                              : item
                                        ),
                                      }
                                    : prev
                                )
                              }
                              className="w-full rounded-lg border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] leading-relaxed text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                            />
                          </label>
                        </div>
                      ))}
                    </div>

                    {conceptDraft.locations.length > 0 && (
                      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                        {conceptDraft.locations.map((loc, idx) => (
                          <div
                            key={loc.id}
                            className="space-y-3 rounded-xl border border-[#222c3b] bg-[#0f131a] p-4"
                          >
                            <span className="font-mono-tech text-xs font-semibold text-[#e5a04b]">
                              Location ({loc.id})
                            </span>
                            <label className="block space-y-1">
                              <span className="text-xs font-medium text-[#9fb0c7]">
                                Description (Mô tả bối cảnh)
                              </span>
                              <textarea
                                rows={3}
                                value={loc.description}
                                onChange={(e) =>
                                  setConceptDraft((prev) =>
                                    prev
                                      ? {
                                          ...prev,
                                          locations: prev.locations.map((item, i) =>
                                            i === idx
                                              ? { ...item, description: e.target.value }
                                              : item
                                          ),
                                        }
                                      : prev
                                  )
                                }
                                placeholder="Mô tả chi tiết không gian, đạo cụ, thời tiết..."
                                className="w-full rounded-lg border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] leading-relaxed text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                              />
                            </label>
                            <label className="block space-y-1">
                              <span className="text-xs font-medium text-[#9fb0c7]">
                                Lighting (Ánh sáng &amp; bầu không khí)
                              </span>
                              <textarea
                                rows={2}
                                value={loc.lighting}
                                onChange={(e) =>
                                  setConceptDraft((prev) =>
                                    prev
                                      ? {
                                          ...prev,
                                          locations: prev.locations.map((item, i) =>
                                            i === idx
                                              ? { ...item, lighting: e.target.value }
                                              : item
                                          ),
                                        }
                                      : prev
                                  )
                                }
                                placeholder="Ánh sáng, màu sắc chủ đạo..."
                                className="w-full rounded-lg border border-[#283241] bg-[#141922] px-3 py-2 text-[13px] leading-relaxed text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                              />
                            </label>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {/* Thanh Human Feedback Loop G1 */}
                <div className="space-y-2.5 border-t border-[#202936] pt-3">
                  <label className="block space-y-1.5">
                    <span className="text-xs font-medium text-[#cbd5e1]">
                      Feedback cho AI (Revise 3 Concept)
                    </span>
                    <textarea
                      rows={4}
                      value={g1Note}
                      onChange={(e) => setG1Note(e.target.value)}
                      placeholder="Nhập góp ý chi tiết để AI viết lại 3 Concept (VD: đổi plot twist mạnh hơn, đổi bối cảnh sang ban ngày, nhân vật trẻ hơn, giảm bớt dialogue)..."
                      className="w-full rounded-xl border border-[#283241] bg-[#161b23] px-3.5 py-2.5 text-sm leading-relaxed text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                    />
                  </label>
                  <div className="flex flex-wrap items-center justify-end gap-2">
                    <button
                      type="button"
                      disabled={busy || !g1Note.trim()}
                      onClick={() => void handleDecide("G1", "revise", g1Note)}
                      className="flex items-center gap-1.5 rounded-xl border border-amber-500/45 bg-amber-500/15 px-4 py-2 text-xs font-semibold text-amber-200 hover:bg-amber-500/25 disabled:opacity-50"
                    >
                      <MessageSquarePlus className="h-3.5 w-3.5" />
                      <span>Revise Concept</span>
                    </button>
                    <button
                      type="button"
                      disabled={busy || !conceptDraft}
                      onClick={() => void handleDecide("G1", "approve", "")}
                      className="flex items-center gap-1.5 rounded-xl bg-emerald-500 px-4 py-2 text-xs font-semibold text-[#0b0d10] hover:bg-emerald-400 disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      <span>Approve G1 &amp; Viết Screenplay</span>
                    </button>
                  </div>
                </div>
              </section>
            )}

            {/* CỔNG G2: Duyệt Kịch Bản phân cảnh + Thời lượng TTS + Sửa tay + Revise / Approve */}
            {screenplayDraft && (
              <section className="space-y-4 rounded-2xl border border-[#232d3b] bg-[#11151c] p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-bold text-[#e5a04b]">
                      Cổng G2 — Duyệt Kịch Bản Phân Cảnh &amp; Thời Lượng
                    </h3>
                    {detail.timing && (
                      <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-[#9fb0c7]">
                        <span className="inline-flex items-center gap-1 font-mono-tech text-emerald-300">
                          <Clock className="h-3.5 w-3.5" />
                          Audio: {detail.timing.total_audio_sec.toFixed(2)}s · Tổng khuyến nghị:{" "}
                          {detail.timing.total_recommended_sec.toFixed(2)}s
                        </span>
                        <span className="rounded bg-[#18202c] px-2 py-0.5 text-[10px]">
                          {detail.timing.measured
                            ? "Đã đo VieNeu-TTS thật"
                            : "Ước lượng theo tốc độ đọc"}
                        </span>
                      </div>
                    )}
                  </div>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleSaveScreenplay()}
                    className="flex items-center gap-1.5 rounded-xl border border-[#2f3b4d] bg-[#161b23] px-3.5 py-2 text-xs font-medium text-[#cbd5e1] hover:border-[#e5a04b]/60"
                  >
                    <Save className="h-3.5 w-3.5" />
                    <span>Lưu sửa tay &amp; Đo lại thời lượng</span>
                  </button>
                </div>

                <div className="space-y-3">
                  {screenplayDraft.scenes.map((sc, scIdx) => {
                    const st = timingMap.get(sc.id);
                    const speakerOptions = [
                      ...(conceptDraft?.characters ?? []).map((c) => ({
                        id: c.id,
                        label: `${c.name} (${c.id})`,
                      })),
                      { id: "narrator", label: "Narrator (Lời dẫn)" },
                    ];
                    const updateScene = (patch: Partial<typeof sc>) =>
                      setScreenplayDraft((prev) =>
                        prev
                          ? {
                              ...prev,
                              scenes: prev.scenes.map((item, i) =>
                                i === scIdx ? { ...item, ...patch } : item
                              ),
                            }
                          : prev
                      );
                    return (
                      <div
                        key={sc.id}
                        className="space-y-3 rounded-xl border border-[#222c3b] bg-[#141922] p-4"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono-tech font-bold text-[#e5a04b]">
                              Scene {scIdx + 1} ({sc.id})
                            </span>
                            <span className="rounded bg-[#1c2432] px-2 py-0.5 text-[11px] text-[#9fb0c7]">
                              {sc.beat_id} · {sc.location_id}
                            </span>
                            <select
                              value={sc.shot_type_hint ?? ""}
                              onChange={(e) =>
                                updateScene({
                                  shot_type_hint: e.target.value || null,
                                })
                              }
                              className="rounded-lg border border-[#283241] bg-[#0f131a] px-2 py-1 text-[11px] text-[#cbd5e1]"
                              title="Gợi ý Shot Type"
                            >
                              <option value="">Shot: Auto</option>
                              <option value="extreme_wide">extreme_wide</option>
                              <option value="wide">wide</option>
                              <option value="medium">medium</option>
                              <option value="medium_close_up">medium_close_up</option>
                              <option value="close_up">close_up</option>
                              <option value="insert">insert</option>
                              <option value="reaction">reaction</option>
                            </select>
                            {scIdx < screenplayDraft.scenes.length - 1 && (
                              <select
                                value={sc.transition_to_next ?? "CONTINUOUS"}
                                onChange={(e) =>
                                  updateScene({
                                    transition_to_next: e.target.value as
                                      | "CONTINUOUS"
                                      | "MATCH_CUT"
                                      | "DIP_TO_BLACK",
                                  })
                                }
                                className="rounded-lg border border-[#283241] bg-[#0f131a] px-2 py-1 text-[11px] text-[#cbd5e1]"
                                title="Transition sang cảnh kế"
                              >
                                <option value="CONTINUOUS">CONTINUOUS</option>
                                <option value="MATCH_CUT">MATCH_CUT</option>
                                <option value="DIP_TO_BLACK">DIP_TO_BLACK</option>
                              </select>
                            )}
                          </div>
                          {st && (
                            <span className="font-mono-tech text-[11px] text-emerald-300">
                              {st.duration_sec.toFixed(2)}s audio →{" "}
                              {st.recommended_duration_sec.toFixed(2)}s ({st.recommended_frames}f)
                            </span>
                          )}
                        </div>

                        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
                          <label className="block space-y-1">
                            <span className="text-[11px] text-[#8d9cb0]">
                              Entry state (Khung đầu cảnh)
                            </span>
                            <input
                              type="text"
                              value={sc.entry_state}
                              onChange={(e) =>
                                updateScene({ entry_state: e.target.value })
                              }
                              className="w-full rounded-lg border border-[#283241] bg-[#0f131a] px-2.5 py-1.5 text-xs text-[#eceef2]"
                            />
                          </label>
                          <label className="block space-y-1">
                            <span className="text-[11px] text-[#8d9cb0]">
                              Exit state (Khung cuối cảnh)
                            </span>
                            <input
                              type="text"
                              value={sc.exit_state}
                              onChange={(e) =>
                                updateScene({ exit_state: e.target.value })
                              }
                              className="w-full rounded-lg border border-[#283241] bg-[#0f131a] px-2.5 py-1.5 text-xs text-[#eceef2]"
                            />
                          </label>
                        </div>

                        <div className="grid grid-cols-1 gap-2.5 md:grid-cols-3">
                          <label className="block space-y-1 md:col-span-2">
                            <span className="text-[11px] text-[#8d9cb0]">
                              Action (Hành động hình ảnh)
                            </span>
                            <textarea
                              rows={2}
                              value={sc.action}
                              onChange={(e) =>
                                updateScene({ action: e.target.value })
                              }
                              className="w-full rounded-lg border border-[#283241] bg-[#0f131a] px-3 py-1.5 text-xs text-[#eceef2]"
                            />
                          </label>
                          <label className="block space-y-1">
                            <span className="text-[11px] text-[#8d9cb0]">
                              Emotion visual (Cảm xúc)
                            </span>
                            <textarea
                              rows={2}
                              value={sc.emotion_visual}
                              onChange={(e) =>
                                updateScene({ emotion_visual: e.target.value })
                              }
                              className="w-full rounded-lg border border-[#283241] bg-[#0f131a] px-3 py-1.5 text-xs text-[#eceef2]"
                            />
                          </label>
                        </div>

                        <div className="space-y-2">
                          <div className="flex items-center justify-between">
                            <span className="text-[11px] font-medium text-[#9fb0c7]">
                              Dialogue / Narration ({sc.lines.length} dòng)
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                updateScene({
                                  lines: [
                                    ...sc.lines,
                                    {
                                      speaker:
                                        speakerOptions[0]?.id ?? "narrator",
                                      text: "",
                                      delivery: "",
                                      is_on_screen: true,
                                      dialogue_type: "on_screen",
                                      lip_sync_required: false,
                                    },
                                  ],
                                })
                              }
                              className="flex items-center gap-1 rounded-lg border border-[#2f3b4d] bg-[#18202c] px-2 py-1 text-[11px] text-[#cbd5e1] hover:border-[#e5a04b]/60 hover:text-[#e5a04b]"
                            >
                              <Plus className="h-3 w-3" /> Thêm Dialogue
                            </button>
                          </div>

                          {sc.lines.length > 0 ? (
                            sc.lines.map((ln, lnIdx) => (
                              <div
                                key={lnIdx}
                                className="flex flex-col gap-2 rounded-lg border border-[#243041] bg-[#0f131a] p-2.5 md:flex-row md:items-center"
                              >
                                <select
                                  value={ln.speaker}
                                  onChange={(e) =>
                                    updateScene({
                                      lines: sc.lines.map((l, j) =>
                                        j === lnIdx
                                          ? { ...l, speaker: e.target.value }
                                          : l
                                      ),
                                    })
                                  }
                                  className="w-36 shrink-0 rounded-lg border border-[#283241] bg-[#141922] px-2 py-1.5 text-[11px] font-semibold text-violet-300"
                                >
                                  {speakerOptions.map((opt) => (
                                    <option key={opt.id} value={opt.id}>
                                      {opt.label}
                                    </option>
                                  ))}
                                </select>
                                <input
                                  type="text"
                                  placeholder="Nội dung lời thoại / lời dẫn..."
                                  value={ln.text}
                                  onChange={(e) =>
                                    updateScene({
                                      lines: sc.lines.map((l, j) =>
                                        j === lnIdx
                                          ? { ...l, text: e.target.value }
                                          : l
                                      ),
                                    })
                                  }
                                  className="flex-1 rounded-lg border border-[#283241] bg-[#141922] px-2.5 py-1.5 text-xs text-[#eceef2]"
                                />
                                <label className="flex shrink-0 items-center gap-1.5 text-[11px] text-[#9fb0c7]">
                                  <input
                                    type="checkbox"
                                    checked={Boolean(ln.lip_sync_required)}
                                    onChange={(e) =>
                                      updateScene({
                                        lines: sc.lines.map((l, j) =>
                                          j === lnIdx
                                            ? {
                                                ...l,
                                                lip_sync_required:
                                                  e.target.checked,
                                              }
                                            : l
                                        ),
                                      })
                                    }
                                    className="h-3.5 w-3.5 accent-[#e5a04b]"
                                  />
                                  <span>Lip-Sync</span>
                                </label>
                                <button
                                  type="button"
                                  onClick={() =>
                                    updateScene({
                                      lines: sc.lines.filter(
                                        (_, j) => j !== lnIdx
                                      ),
                                    })
                                  }
                                  className="flex shrink-0 items-center justify-center rounded-lg border border-rose-500/35 bg-rose-500/10 p-1.5 text-rose-300 hover:bg-rose-500/20"
                                  title="Xóa dòng thoại này"
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                </button>
                              </div>
                            ))
                          ) : (
                            <div className="text-[11px] italic text-[#7f8ea3]">
                              Scene không có lời thoại (khoảng lặng hình ảnh). Bấm &ldquo;+ Thêm Dialogue&rdquo; nếu muốn thêm lời.
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Thanh Human Feedback Loop G2 */}
                <div className="space-y-2.5 border-t border-[#202936] pt-3">
                  <label className="block space-y-1.5">
                    <span className="text-xs font-medium text-[#cbd5e1]">
                      Feedback cho AI (Revise Screenplay / Beat / Dialogue)
                    </span>
                    <textarea
                      rows={4}
                      value={g2Note}
                      onChange={(e) => setG2Note(e.target.value)}
                      placeholder="Nhập góp ý chi tiết để AI sửa Screenplay (VD: rút ngắn dialogue Scene 2, thêm khoảng lặng ở Payoff, đổi góc quay Hook ấn tượng hơn)..."
                      className="w-full rounded-xl border border-[#283241] bg-[#161b23] px-3.5 py-2.5 text-sm leading-relaxed text-[#eceef2] focus:border-[#e5a04b] focus:outline-none"
                    />
                  </label>
                  <div className="flex flex-wrap items-center justify-end gap-2">
                    <button
                      type="button"
                      disabled={busy || !g2Note.trim()}
                      onClick={() => void handleDecide("G2", "revise", g2Note)}
                      className="flex items-center gap-1.5 rounded-xl border border-amber-500/45 bg-amber-500/15 px-4 py-2 text-xs font-semibold text-amber-200 hover:bg-amber-500/25 disabled:opacity-50"
                    >
                      <MessageSquarePlus className="h-3.5 w-3.5" />
                      <span>Revise Screenplay</span>
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleDecide("G2", "approve", "")}
                      className="flex items-center gap-1.5 rounded-xl bg-emerald-500 px-4 py-2 text-xs font-semibold text-[#0b0d10] hover:bg-emerald-400 disabled:opacity-50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      <span>Approve Screenplay (G2)</span>
                    </button>
                  </div>
                </div>
              </section>
            )}

            {/* ĐẨY SANG BẢNG LUỒNG (/graph): có hoặc không dùng Style Pack */}
            {detail.stage_status === "APPROVED_G2" && (
              <section className="space-y-4 rounded-2xl border border-emerald-500/45 bg-emerald-950/20 p-5">
                <div>
                  <h3 className="text-sm font-bold text-emerald-300">
                    Kịch Bản Đã Duyệt G2 — Đẩy Sang Bảng Luồng Node (/graph)
                  </h3>
                  <p className="mt-1 text-xs text-[#cbd5e1]">
                    Chọn dùng kèm một Gói Phong Cách có sẵn hoặc giữ{" "}
                    <strong>Không dùng Gói Phong Cách (Tự do)</strong> để dựng ngay trên Bảng Luồng V7.
                  </p>
                </div>

                <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                  <label className="block space-y-1">
                    <span className="text-[11px] text-[#cbd5e1]">Tiêu đề tập phim</span>
                    <input
                      type="text"
                      value={promoteTitle}
                      onChange={(e) => setPromoteTitle(e.target.value)}
                      className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-xs text-[#eceef2]"
                    />
                  </label>

                  <label className="block space-y-1">
                    <span className="text-[11px] text-[#cbd5e1]">
                      Gói Phong Cách (tùy chọn)
                    </span>
                    <select
                      value={promotePackVerId}
                      onChange={(e) => setPromotePackVerId(e.target.value)}
                      className="w-full rounded-xl border border-[#283241] bg-[#141922] px-3 py-2 text-xs text-[#eceef2]"
                    >
                      <option value="">
                        Không dùng Gói Phong Cách (Tự do)
                      </option>
                      {allStyleVersions.map((v) => (
                        <option key={v.id} value={v.id}>
                          {v.label}
                        </option>
                      ))}
                    </select>
                  </label>

                  <div className="grid grid-cols-2 gap-2">
                    <label className="block space-y-1">
                      <span className="text-[11px] text-[#cbd5e1]">Tỷ lệ</span>
                      <select
                        value={promoteAspect}
                        onChange={(e) =>
                          setPromoteAspect(
                            e.target.value as "9:16" | "16:9" | "1:1"
                          )
                        }
                        className="w-full rounded-xl border border-[#283241] bg-[#141922] px-2.5 py-2 text-xs text-[#eceef2]"
                      >
                        <option value="9:16">9:16</option>
                        <option value="16:9">16:9</option>
                        <option value="1:1">1:1</option>
                      </select>
                    </label>
                    <label className="block space-y-1">
                      <span className="text-[11px] text-[#cbd5e1]">Mẫu luồng</span>
                      <select
                        value={promoteTemplate}
                        onChange={(e) =>
                          setPromoteTemplate(e.target.value as GraphTemplateId)
                        }
                        className="w-full rounded-xl border border-[#283241] bg-[#141922] px-2.5 py-2 text-xs text-[#eceef2]"
                      >
                        <option value="cinematic_11">Điện ảnh V7 (11)</option>
                        <option value="lipsync_12">Lip-Sync V7 (12)</option>
                        <option value="fast_8">Nhanh (8)</option>
                      </select>
                    </label>
                  </div>
                </div>

                <div className="flex justify-end">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handlePromote()}
                    className="flex items-center gap-2 rounded-xl bg-emerald-500 px-5 py-2.5 text-xs font-semibold text-[#0b0d10] transition hover:bg-emerald-400 disabled:opacity-50"
                  >
                    {busy ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <ArrowRight className="h-4 w-4" />
                    )}
                    <span>Tạo Tập Phim &amp; Mở Bảng Luồng (/graph)</span>
                  </button>
                </div>
              </section>
            )}
          </>
        )}
      </div>
    </div>
  );
}
