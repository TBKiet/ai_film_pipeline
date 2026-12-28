"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Award, FlaskConical, Plus, ShieldCheck } from "lucide-react";
import {
  fetchLoraJobs,
  fetchOntologies,
  fetchTuningEvaluations,
  promoteGoldenPack,
} from "@/lib/api";
import { useStudioStore } from "@/store/useStudioStore";
import { OntologyEditorPanel } from "@/components/lab/OntologyEditorPanel";
import { EvaluationPanel } from "@/components/lab/EvaluationPanel";
import { LoraTrainingPanel } from "@/components/lab/LoraTrainingPanel";
import { ThemePackCreatorModal } from "@/components/batch/ThemePackCreatorModal";
import type {
  LoraTrainingJobItem,
  OntologyItem,
  TuningEvaluationsResponse,
} from "@/types/studio";

export default function TuningLabPage() {
  const { stylePacks, themes, activeEpisodeId, bootstrapStudio, setError } =
    useStudioStore();

  const [selectedVerId, setSelectedVerId] = useState("");
  const [activeSubTab, setActiveSubTab] = useState<
    "ontology" | "evaluation" | "lora"
  >("ontology");

  const [ontologies, setOntologies] = useState<OntologyItem[]>([]);
  const [evaluations, setEvaluations] =
    useState<TuningEvaluationsResponse | null>(null);
  const [loraJobs, setLoraJobs] = useState<LoraTrainingJobItem[]>([]);
  const [promoting, setPromoting] = useState(false);
  const [creatorOpen, setCreatorOpen] = useState(false);
  const [toastVi, setToastVi] = useState<string | null>(null);

  const allVersions = useMemo(
    () =>
      stylePacks.flatMap((pack) => {
        const themeName =
          themes.find((t) => t.id === pack.theme_id)?.name_vi ?? "Chủ đề";
        return pack.versions.map((ver) => ({
          id: ver.id,
          packId: pack.id,
          packName: pack.name_vi,
          themeName,
          versionTag: ver.version_tag,
          status: ver.status,
          loraStatusSummary: ver.lora_status_summary,
          isLockedIp: pack.is_locked_ip,
        }));
      }),
    [stylePacks, themes]
  );

  useEffect(() => {
    if (!selectedVerId && allVersions.length > 0) {
      setSelectedVerId(allVersions[0].id);
    }
  }, [allVersions, selectedVerId]);

  const currentVersion = allVersions.find((v) => v.id === selectedVerId) ?? null;

  const reloadLabData = useCallback(async () => {
    if (!selectedVerId) return;
    const [ontRows, evalData, jobRows] = await Promise.all([
      fetchOntologies(selectedVerId).catch(() => []),
      fetchTuningEvaluations({ episodeId: activeEpisodeId }).catch(() => null),
      fetchLoraJobs(selectedVerId).catch(() => []),
    ]);
    setOntologies(ontRows);
    setEvaluations(evalData);
    setLoraJobs(jobRows);
  }, [selectedVerId, activeEpisodeId]);

  useEffect(() => {
    void reloadLabData();
  }, [reloadLabData]);

  const handlePromote = async () => {
    if (!currentVersion) return;
    setPromoting(true);
    try {
      const res = await promoteGoldenPack(currentVersion.packId, currentVersion.id);
      await bootstrapStudio();
      setToastVi(
        `Đã chốt bản chuẩn GOLDEN cho ${currentVersion.packName} (${res.version_tag})!`
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Không thể chốt bản chuẩn GOLDEN."
      );
    } finally {
      setPromoting(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-6xl space-y-5 px-5 py-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#202936] pb-4">
        <div>
          <h1 className="font-editorial text-2xl font-bold text-[#eceef2]">
            Phòng Phong Cách & Lab Tinh Chỉnh
          </h1>
          <p className="mt-1 text-xs text-[#93a0b4]">
            Quản lý toàn bộ Chủ đề, Gói Phong Cách, Từ điển Văn hóa, Chấm điểm Dataset & Huấn luyện LoRA A100 tại 1 nơi duy nhất.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setCreatorOpen(true)}
            className="flex items-center gap-1.5 rounded-xl border border-[#e5a04b]/50 bg-[#e5a04b]/15 px-3.5 py-2 text-xs font-semibold text-[#e5a04b] transition hover:bg-[#e5a04b]/25"
          >
            <Plus className="h-4 w-4" />
            <span>Tạo Chủ đề / Gói Phong Cách mới</span>
          </button>

          {currentVersion && (
            <button
              type="button"
              disabled={promoting || currentVersion.status === "GOLDEN"}
              onClick={() => void handlePromote()}
              className="flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-emerald-500 disabled:opacity-60"
            >
              <Award className="h-4 w-4" />
              <span>
                {currentVersion.status === "GOLDEN"
                  ? "Đang là Bản Chuẩn (GOLDEN)"
                  : promoting
                  ? "Đang chốt..."
                  : "Chốt Bản Chuẩn (Golden Pack)"}
              </span>
            </button>
          )}
        </div>
      </div>

      {toastVi && (
        <div className="flex items-center justify-between rounded-xl border border-emerald-500/35 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-100">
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

      {/* Danh sách Gói Phong Cách */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-3">
        {allVersions.map((ver) => {
          const active = ver.id === selectedVerId;
          return (
            <button
              key={ver.id}
              type="button"
              onClick={() => setSelectedVerId(ver.id)}
              className={`rounded-2xl border p-4 text-left transition ${
                active
                  ? "border-[#e5a04b] bg-[#e5a04b]/10"
                  : "border-[#252e3b] bg-[#12161c] hover:border-[#39485e]"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-semibold text-[#eceef2]">
                  <FlaskConical className="h-4 w-4 text-[#e5a04b]" />
                  <span>{ver.packName}</span>
                </div>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                    ver.status === "GOLDEN"
                      ? "bg-emerald-500/20 text-emerald-300"
                      : "bg-amber-500/20 text-amber-300"
                  }`}
                >
                  {ver.status}
                </span>
              </div>
              <div className="mt-2 flex items-center justify-between text-[11px] text-[#93a0b4]">
                <span>{ver.themeName}</span>
                <span className="font-mono-tech">{ver.versionTag}</span>
              </div>
              {ver.isLockedIp && (
                <div className="mt-2 inline-flex items-center gap-1 text-[11px] text-emerald-300">
                  <ShieldCheck className="h-3.5 w-3.5" />
                  <span>Bảo vệ IP (mã hóa AES-256)</span>
                </div>
              )}
            </button>
          );
        })}
      </div>

      {/* 3 tab con trong Phòng Lab */}
      {selectedVerId && (
        <>
          <div className="flex items-center gap-1 rounded-xl border border-[#252e3b] bg-[#10141a] p-1 text-xs">
            {[
              { id: "ontology", label: `1. Từ Điển Văn Hóa (${ontologies.length})` },
              {
                id: "evaluation",
                label: `2. Chấm Điểm & Dataset (${evaluations?.summary.dataset_candidate_count ?? 0})`,
              },
              { id: "lora", label: `3. Huấn Luyện LoRA A100 (${loraJobs.length})` },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveSubTab(tab.id as typeof activeSubTab)}
                className={`rounded-lg px-3.5 py-2 font-medium transition ${
                  activeSubTab === tab.id
                    ? "bg-[#e5a04b] text-[#0b0d10]"
                    : "text-[#93a0b4] hover:text-[#eceef2]"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {activeSubTab === "ontology" && (
            <OntologyEditorPanel
              versionId={selectedVerId}
              ontologies={ontologies}
              onReload={reloadLabData}
              onError={(msg) => setError(msg)}
            />
          )}

          {activeSubTab === "evaluation" && (
            <EvaluationPanel
              data={evaluations}
              onReload={reloadLabData}
              onError={(msg) => setError(msg)}
            />
          )}

          {activeSubTab === "lora" && currentVersion && (
            <LoraTrainingPanel
              packId={currentVersion.packId}
              versionId={selectedVerId}
              loraStatusSummary={currentVersion.loraStatusSummary}
              jobs={loraJobs}
              onReload={async () => {
                await Promise.all([reloadLabData(), bootstrapStudio()]);
              }}
              onError={(msg) => setError(msg)}
            />
          )}
        </>
      )}

      <ThemePackCreatorModal
        open={creatorOpen}
        onClose={() => setCreatorOpen(false)}
        onCreated={async () => {
          await bootstrapStudio();
          setToastVi("Đã tạo Chủ đề & Gói Phong Cách mới!");
        }}
        onError={(msg) => setError(msg)}
      />
    </div>
  );
}
