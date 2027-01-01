"use client";

import { create } from "zustand";
import {
  applyEpisodeGraphTemplate,
  approveShotKeyframe,
  approveShotVideo,
  createEpisode,
  createSeries,
  destroyGpuInstance,
  fetchDagCatalog,
  fetchEpisodeDetail,
  fetchEpisodes,
  fetchGpuInstances,
  fetchHealth,
  fetchSeries,
  fetchStylePacks,
  fetchThemes,
  fetchVastOffers,
  provisionGpuInstance,
  runAllNodes,
  runSingleNode,
  saveEpisodeGraph,
  sendDirectorChat,
  startGpuInstance,
  stopGpuInstance,
  updateEpisode,
} from "@/lib/api";
import type {
  DAGCatalogResponse,
  DAGGraph,
  DirectorChatMessage,
  EpisodeDetail,
  EpisodeSummary,
  GPUInstanceItem,
  GraphTemplateId,
  NodeOutputState,
  PhaseGroup,
  SeriesItem,
  StylePackItem,
  ThemeItem,
  VastOfferItem,
  WsStudioEvent,
} from "@/types/studio";

interface StudioState {
  bootstrapped: boolean;
  apiOnline: boolean;
  loading: boolean;
  runningGraph: boolean;
  errorBannerVi: string | null;
  technicalMode: boolean;

  dagCatalog: DAGCatalogResponse | null;
  themes: ThemeItem[];
  stylePacks: StylePackItem[];
  seriesList: SeriesItem[];
  episodes: EpisodeSummary[];
  activeEpisodeId: string | null;
  activeEpisode: EpisodeDetail | null;
  selectedNodeId: string | null;

  runningNodeIds: string[];
  activeEdgeIds: string[];
  wsConnected: boolean;
  wsLogs: string[];

  directorMessages: DirectorChatMessage[];
  directorSending: boolean;

  gpuInstances: GPUInstanceItem[];
  vastOffers: VastOfferItem[];
  gpuBusy: boolean;
  gpuOffersErrorVi: string | null;

  clearError: () => void;
  setError: (msg: string | null) => void;
  toggleTechnicalMode: () => void;
  setWsConnected: (connected: boolean) => void;
  selectNode: (nodeId: string | null) => void;

  bootstrapStudio: () => Promise<void>;
  selectEpisode: (episodeId: string) => Promise<void>;
  refreshActiveEpisode: () => Promise<void>;
  updateLocalGraph: (graph: DAGGraph) => void;
  persistGraph: (graph?: DAGGraph) => Promise<boolean>;
  applyGraphTemplate: (templateId: GraphTemplateId) => Promise<boolean>;
  runNode: (nodeId: string, force?: boolean) => Promise<void>;
  runAll: (force?: boolean, stopAfterPhase?: PhaseGroup) => Promise<void>;
  sendDirectorMessage: (textVi: string) => Promise<void>;
  approveGate: (
    shotId: string,
    gate: "keyframe" | "video",
    approved: boolean
  ) => Promise<void>;
  createNewEpisode: (input: {
    themeId: string;
    stylePackVersionId: string;
    titleVi: string;
    episodeNumber: number;
    rawScriptVi: string;
    aspectRatio: "9:16" | "16:9" | "1:1";
    targetDurationSec: number;
    dynamicBriefValues: Record<string, unknown>;
    seriesId?: string | null;
    graphTemplate?: GraphTemplateId;
  }) => Promise<string | null>;
  updateActiveEpisode: (input: {
    titleVi: string;
    rawScriptVi: string;
    stylePackVersionId: string;
    dynamicBriefValues: Record<string, unknown>;
  }) => Promise<boolean>;

  refreshGpu: () => Promise<void>;
  loadVastOffers: () => Promise<void>;
  controlGpu: (
    instanceId: string,
    action: "start" | "stop" | "destroy"
  ) => Promise<void>;
  provisionGpu: (offerId: number, hourlyPriceUsd: number) => Promise<boolean>;
  handleWsEvent: (evt: WsStudioEvent) => void;
}

export const useStudioStore = create<StudioState>((set, get) => ({
  bootstrapped: false,
  apiOnline: false,
  loading: false,
  runningGraph: false,
  errorBannerVi: null,
  technicalMode: false,

  dagCatalog: null,
  themes: [],
  stylePacks: [],
  seriesList: [],
  episodes: [],
  activeEpisodeId: null,
  activeEpisode: null,
  selectedNodeId: null,

  runningNodeIds: [],
  activeEdgeIds: [],
  wsConnected: false,
  wsLogs: [],

  directorMessages: [],
  directorSending: false,

  gpuInstances: [],
  vastOffers: [],
  gpuBusy: false,
  gpuOffersErrorVi: null,

  clearError: () => set({ errorBannerVi: null }),
  setError: (msg) => set({ errorBannerVi: msg }),
  toggleTechnicalMode: () => set((s) => ({ technicalMode: !s.technicalMode })),
  setWsConnected: (connected) => set({ wsConnected: connected }),
  selectNode: (nodeId) => set({ selectedNodeId: nodeId }),

  bootstrapStudio: async () => {
    set({ loading: true, errorBannerVi: null });
    try {
      await fetchHealth();
      const [catalog, themes, stylePacks, seriesList, episodes, gpuInstances] =
        await Promise.all([
          fetchDagCatalog(),
          fetchThemes(),
          fetchStylePacks(),
          fetchSeries(),
          fetchEpisodes(),
          fetchGpuInstances(),
        ]);

      const currentId = get().activeEpisodeId;
      const targetId =
        currentId && episodes.some((e) => e.id === currentId)
          ? currentId
          : episodes[0]?.id ?? null;

      let activeEpisode: EpisodeDetail | null = null;
      if (targetId) {
        activeEpisode = await fetchEpisodeDetail(targetId);
      }

      set({
        bootstrapped: true,
        apiOnline: true,
        loading: false,
        dagCatalog: catalog,
        themes,
        stylePacks,
        seriesList,
        episodes,
        activeEpisodeId: targetId,
        activeEpisode,
        selectedNodeId:
          activeEpisode?.dag_graph_json.nodes[0]?.id ?? null,
        gpuInstances,
      });
    } catch (err) {
      set({
        bootstrapped: true,
        apiOnline: false,
        loading: false,
        errorBannerVi:
          err instanceof Error
            ? err.message
            : "Không thể khởi tạo dữ liệu Studio.",
      });
    }
  },

  selectEpisode: async (episodeId) => {
    set({ loading: true, errorBannerVi: null, activeEpisodeId: episodeId });
    try {
      const detail = await fetchEpisodeDetail(episodeId);
      set({
        activeEpisode: detail,
        selectedNodeId: detail.dag_graph_json.nodes[0]?.id ?? null,
        runningNodeIds: [],
        activeEdgeIds: [],
        directorMessages: [],
        loading: false,
      });
    } catch (err) {
      set({
        loading: false,
        errorBannerVi:
          err instanceof Error ? err.message : "Không thể tải tập phim.",
      });
    }
  },

  refreshActiveEpisode: async () => {
    const id = get().activeEpisodeId;
    if (!id) return;
    try {
      const detail = await fetchEpisodeDetail(id);
      set({ activeEpisode: detail });
    } catch {
      // Giữ trạng thái hiện tại nếu làm mới tạm lỗi
    }
  },

  updateLocalGraph: (graph) => {
    const active = get().activeEpisode;
    if (!active) return;
    set({
      activeEpisode: {
        ...active,
        dag_graph_json: graph,
      },
    });
  },

  persistGraph: async (graphOverride) => {
    const active = get().activeEpisode;
    if (!active) return false;
    const graphToSave = graphOverride ?? active.dag_graph_json;
    set({ errorBannerVi: null });
    try {
      const saved = await saveEpisodeGraph(active.id, graphToSave);
      set((s) => ({
        activeEpisode: s.activeEpisode
          ? {
              ...s.activeEpisode,
              dag_graph_json: saved.graph,
              dag_node_outputs_json: saved.node_outputs,
            }
          : null,
        wsLogs:
          saved.stale_node_ids.length > 0
            ? [
                ...s.wsLogs.slice(-39),
                `Đã đánh dấu cần chạy lại: ${saved.stale_node_ids.join(", ")}`,
              ]
            : s.wsLogs,
      }));
      return true;
    } catch (err) {
      set({
        errorBannerVi:
          err instanceof Error ? err.message : "Không thể lưu Bảng Luồng Node.",
      });
      return false;
    }
  },

  applyGraphTemplate: async (templateId) => {
    const active = get().activeEpisode;
    if (!active) return false;
    set({ loading: true, errorBannerVi: null });
    try {
      const res = await applyEpisodeGraphTemplate(active.id, templateId);
      set((s) => ({
        loading: false,
        activeEpisode: s.activeEpisode
          ? {
              ...s.activeEpisode,
              dag_graph_json: res.dag_graph_json ?? res.graph,
              dag_node_outputs_json: res.node_outputs,
            }
          : null,
        selectedNodeId: (res.dag_graph_json ?? res.graph).nodes[0]?.id ?? null,
        wsLogs: [
          ...s.wsLogs.slice(-39),
          `Đã áp dụng mẫu luồng ${templateId} (giữ nguyên kịch bản, gói phong cách & ảnh mẫu).`,
        ],
      }));
      return true;
    } catch (err) {
      set({
        loading: false,
        errorBannerVi:
          err instanceof Error ? err.message : "Không thể đổi mẫu đồ thị.",
      });
      return false;
    }
  },

  runNode: async (nodeId, force = false) => {
    const active = get().activeEpisode;
    if (!active) return;
    set((s) => ({
      runningGraph: true,
      errorBannerVi: null,
      runningNodeIds: Array.from(new Set([...s.runningNodeIds, nodeId])),
    }));
    try {
      const res = await runSingleNode(active.id, nodeId, force);
      const refreshed = await fetchEpisodeDetail(active.id);
      set((s) => ({
        runningGraph: false,
        runningNodeIds: [],
        activeEdgeIds: [],
        activeEpisode: refreshed,
        wsLogs: [
          ...s.wsLogs.slice(-39),
          `Khối '${nodeId}': chạy ${res.executed_node_ids.length}, dùng cache ${res.cached_node_ids.length}.`,
        ],
      }));
    } catch (err) {
      await get().refreshActiveEpisode();
      set({
        runningGraph: false,
        runningNodeIds: [],
        activeEdgeIds: [],
        errorBannerVi:
          err instanceof Error ? err.message : "Lỗi khi chạy khối đã chọn.",
      });
    }
  },

  runAll: async (force = false, stopAfterPhase?: PhaseGroup) => {
    const active = get().activeEpisode;
    if (!active) return;
    set({ runningGraph: true, errorBannerVi: null });
    try {
      const res = await runAllNodes(active.id, force, stopAfterPhase);
      const refreshed = await fetchEpisodeDetail(active.id);
      const pauseLabel = stopAfterPhase
        ? ` (tạm dừng sau pha ${stopAfterPhase} để duyệt)`
        : "";
      set((s) => ({
        runningGraph: false,
        runningNodeIds: [],
        activeEdgeIds: [],
        activeEpisode: refreshed,
        wsLogs: [
          ...s.wsLogs.slice(-39),
          `Hoàn tất${pauseLabel}: chạy ${res.executed_node_ids.length} khối, cache ${res.cached_node_ids.length} khối.`,
        ],
      }));
    } catch (err) {
      await get().refreshActiveEpisode();
      set({
        runningGraph: false,
        runningNodeIds: [],
        activeEdgeIds: [],
        errorBannerVi:
          err instanceof Error ? err.message : "Lỗi khi chạy toàn bộ đồ thị.",
      });
    }
  },

  sendDirectorMessage: async (textVi) => {
    const active = get().activeEpisode;
    if (!active || !textVi.trim()) return;
    const userMsg: DirectorChatMessage = {
      id: `u_${Date.now()}`,
      role: "user",
      text_vi: textVi.trim(),
      target_node_id: get().selectedNodeId,
      created_at: new Date().toISOString(),
    };
    set((s) => ({
      directorSending: true,
      directorMessages: [...s.directorMessages, userMsg],
    }));
    try {
      const reply = await sendDirectorChat(active.id, {
        message_vi: textVi.trim(),
        target_node_id: get().selectedNodeId,
      });
      const assistantMsg: DirectorChatMessage = {
        id: `a_${Date.now()}`,
        role: "assistant",
        text_vi: reply.reply_vi,
        target_node_id: reply.target_node_id,
        created_at: new Date().toISOString(),
      };
      set((s) => ({
        directorSending: false,
        directorMessages: [...s.directorMessages, assistantMsg],
      }));
    } catch (err) {
      set({
        directorSending: false,
        errorBannerVi:
          err instanceof Error
            ? err.message
            : "Không thể gửi yêu cầu tới Trợ lý Đạo diễn AI.",
      });
    }
  },

  approveGate: async (shotId, gate, approved) => {
    set({ errorBannerVi: null });
    try {
      if (gate === "keyframe") {
        await approveShotKeyframe(shotId, approved);
      } else {
        await approveShotVideo(shotId, approved);
      }
      set((s) => {
        if (!s.activeEpisode) return {};
        return {
          activeEpisode: {
            ...s.activeEpisode,
            shots: s.activeEpisode.shots.map((sh) =>
              sh.id === shotId
                ? gate === "keyframe"
                  ? { ...sh, is_keyframe_approved: approved }
                  : { ...sh, is_video_approved: approved }
                : sh
            ),
          },
        };
      });
    } catch (err) {
      set({
        errorBannerVi:
          err instanceof Error ? err.message : "Không thể cập nhật Cổng Duyệt.",
      });
    }
  },

  createNewEpisode: async (input) => {
    set({ loading: true, errorBannerVi: null });
    try {
      let seriesId = input.seriesId ?? null;
      if (!seriesId) {
        const existingSeries = get().seriesList.find(
          (sr) => sr.theme_id === input.themeId
        );
        if (existingSeries) {
          seriesId = existingSeries.id;
        } else {
          const themeObj = get().themes.find((t) => t.id === input.themeId);
          const createdSeries = await createSeries({
            theme_id: input.themeId,
            default_pack_version_id: input.stylePackVersionId,
            title_vi: `Bộ phim: ${themeObj?.name_vi ?? "Mới"}`,
            aspect_ratio: input.aspectRatio,
            target_duration_sec: input.targetDurationSec,
          });
          seriesId = createdSeries.id;
        }
      }

      const created = await createEpisode({
        series_id: seriesId,
        episode_number: input.episodeNumber,
        title_vi: input.titleVi,
        style_pack_version_id: input.stylePackVersionId,
        raw_script_vi: input.rawScriptVi,
        dynamic_brief_values: input.dynamicBriefValues,
        graph_template: input.graphTemplate ?? "cinematic_11",
      });

      const [seriesList, episodes, detail] = await Promise.all([
        fetchSeries(),
        fetchEpisodes(),
        fetchEpisodeDetail(created.id),
      ]);

      set({
        seriesList,
        episodes,
        activeEpisodeId: created.id,
        activeEpisode: detail,
        selectedNodeId: detail.dag_graph_json.nodes[0]?.id ?? null,
        loading: false,
      });
      return created.id;
    } catch (err) {
      set({
        loading: false,
        errorBannerVi:
          err instanceof Error ? err.message : "Không thể tạo tập phim mới.",
      });
      return null;
    }
  },

  updateActiveEpisode: async (input) => {
    const active = get().activeEpisode;
    if (!active) return false;
    set({ loading: true, errorBannerVi: null });
    try {
      const updated = await updateEpisode(active.id, {
        title_vi: input.titleVi,
        raw_script_vi: input.rawScriptVi,
        style_pack_version_id: input.stylePackVersionId,
        dynamic_brief_values: input.dynamicBriefValues,
      });
      const [episodes, detail] = await Promise.all([
        fetchEpisodes(),
        fetchEpisodeDetail(active.id),
      ]);
      set((s) => ({
        episodes,
        activeEpisode: detail,
        loading: false,
        wsLogs:
          updated.stale_node_ids.length > 0
            ? [
                ...s.wsLogs.slice(-39),
                `Đã cập nhật kịch bản & đánh dấu chạy lại: ${updated.stale_node_ids.join(", ")}`,
              ]
            : s.wsLogs,
      }));
      return true;
    } catch (err) {
      set({
        loading: false,
        errorBannerVi:
          err instanceof Error ? err.message : "Không thể cập nhật tập phim.",
      });
      return false;
    }
  },

  refreshGpu: async () => {
    try {
      const gpuInstances = await fetchGpuInstances();
      set({ gpuInstances });
    } catch {
      // Bỏ qua lỗi mạng nền
    }
  },

  loadVastOffers: async () => {
    set({ gpuBusy: true, gpuOffersErrorVi: null });
    try {
      const res = await fetchVastOffers(250);
      set({ vastOffers: res.offers, gpuBusy: false });
    } catch (err) {
      set({
        gpuBusy: false,
        gpuOffersErrorVi:
          err instanceof Error
            ? err.message
            : "Không thể truy vấn danh sách máy Vast.ai A100.",
      });
    }
  },

  controlGpu: async (instanceId, action) => {
    set({ gpuBusy: true, errorBannerVi: null });
    try {
      if (action === "start") {
        await startGpuInstance(instanceId);
      } else if (action === "stop") {
        await stopGpuInstance(instanceId);
      } else {
        await destroyGpuInstance(instanceId);
      }
      await get().refreshGpu();
      set({ gpuBusy: false });
    } catch (err) {
      set({
        gpuBusy: false,
        errorBannerVi:
          err instanceof Error ? err.message : "Thao tác máy GPU thất bại.",
      });
    }
  },

  provisionGpu: async (offerId, hourlyPriceUsd) => {
    set({ gpuBusy: true, errorBannerVi: null });
    try {
      await provisionGpuInstance({
        offer_id: offerId,
        hourly_price_usd: hourlyPriceUsd,
      });
      await get().refreshGpu();
      set({ gpuBusy: false });
      return true;
    } catch (err) {
      set({
        gpuBusy: false,
        errorBannerVi:
          err instanceof Error ? err.message : "Không thể thuê máy Vast.ai.",
      });
      return false;
    }
  },

  handleWsEvent: (evt) => {
    if (evt.event === "pong" || evt.event === "connected") return;

    set((s) => {
      const nextLogs = [...s.wsLogs];
      let nextRunning = [...s.runningNodeIds];
      let nextEdges = [...s.activeEdgeIds];
      let nextEpisode = s.activeEpisode;

      if (evt.event === "nodes_marked_stale" && evt.node_ids && nextEpisode) {
        const nextOutputs = { ...nextEpisode.dag_node_outputs_json };
        for (const nid of evt.node_ids) {
          if (nextOutputs[nid]) {
            nextOutputs[nid] = { ...nextOutputs[nid], status: "STALE" };
          }
        }
        nextEpisode = { ...nextEpisode, dag_node_outputs_json: nextOutputs };
        nextLogs.push(`Lan truyền cần chạy lại: ${evt.node_ids.join(", ")}`);
      }

      if (evt.event === "node_status" && evt.node_id && evt.status) {
        if (evt.status === "RUNNING") {
          nextRunning = Array.from(new Set([...nextRunning, evt.node_id]));
          nextEdges = evt.active_edge_ids ?? nextEdges;
          nextLogs.push(`Đang chạy khối '${evt.node_id}'...`);
        } else {
          nextRunning = nextRunning.filter((id) => id !== evt.node_id);
          if (nextRunning.length === 0) nextEdges = [];
          nextLogs.push(
            evt.status === "DONE"
              ? `Hoàn tất khối '${evt.node_id}'.`
              : `Khối '${evt.node_id}' gặp lỗi: ${evt.error_vi ?? ""}`
          );
        }

        if (nextEpisode) {
          const prev = nextEpisode.dag_node_outputs_json[evt.node_id];
          const updatedNodeOut: NodeOutputState = {
            ...prev,
            status: evt.status,
            phase_group: evt.phase_group ?? prev?.phase_group,
            input_hash: evt.input_hash ?? prev?.input_hash,
            preview: evt.preview ?? prev?.preview,
            error_vi: evt.error_vi,
          };
          nextEpisode = {
            ...nextEpisode,
            total_gpu_cost_usd:
              evt.total_gpu_cost_usd ?? nextEpisode.total_gpu_cost_usd,
            total_llm_cost_usd:
              evt.total_llm_cost_usd ?? nextEpisode.total_llm_cost_usd,
            dag_node_outputs_json: {
              ...nextEpisode.dag_node_outputs_json,
              [evt.node_id]: updatedNodeOut,
            },
          };
        }
      }

      if (evt.event === "node_cache_hit" && evt.node_id) {
        nextLogs.push(`Dùng lại kết quả đã lưu của '${evt.node_id}' (0đ GPU).`);
      }

      return {
        activeEpisode: nextEpisode,
        runningNodeIds: nextRunning,
        activeEdgeIds: nextEdges,
        wsLogs: nextLogs.slice(-40),
      };
    });
  },
}));
