import type {
  BatchEpisodeDraft,
  BatchRunResponse,
  BriefSchema,
  CostLedgerSummaryResponse,
  DAGCatalogResponse,
  DAGGraph,
  EditProjectItem,
  EpisodeAssetsResponse,
  EpisodeDetail,
  EpisodeQAReport,
  EpisodeSummary,
  ExportResponse,
  EditSegment,
  EditStream,
  GPUInstanceItem,
  JobRecoverResponse,
  LoraLifecycleStatus,
  LoraTrainingJobItem,
  OntologyItem,
  PhaseGroup,
  PreviewCommandResponse,
  PromoteGoldenResponse,
  RenderJobsResponse,
  RunGraphResponse,
  SaveGraphResponse,
  ScriptConcept,
  ScriptFact,
  ScriptScreenplay,
  ScriptSessionDetail,
  ScriptSessionSummary,
  SeriesItem,
  SnapshotResponse,
  StylePackItem,
  ThemeItem,
  TuningEvaluationsResponse,
  VastOfferItem,
  VoicePresetItem,
  WsStudioEvent,
} from "@/types/studio";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000/api/v1";

export const WS_BASE_URL =
  process.env.NEXT_PUBLIC_WS_BASE_URL ?? "ws://127.0.0.1:8000";

function extractErrorMessageVi(payload: unknown, status: number): string {
  if (typeof payload === "string" && payload.trim()) {
    return payload;
  }
  if (payload && typeof payload === "object") {
    const obj = payload as Record<string, unknown>;
    const detail = obj.detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    if (detail && typeof detail === "object") {
      const detailObj = detail as Record<string, unknown>;
      if (typeof detailObj.message_vi === "string") {
        return detailObj.message_vi;
      }
    }
    if (typeof obj.message_vi === "string") {
      return obj.message_vi;
    }
  }
  return `Yêu cầu tới máy chủ thất bại (HTTP ${status}).`;
}

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      cache: "no-store",
    });
  } catch {
    throw new Error(
      "Không thể kết nối tới máy chủ FastAPI (127.0.0.1:8000). Vui lòng kiểm tra Backend đã bật chưa."
    );
  }

  const contentType = response.headers.get("content-type") ?? "";
  const body = contentType.includes("application/json")
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    throw new Error(extractErrorMessageVi(body, response.status));
  }
  return body as T;
}

export function fetchHealth(): Promise<{ status: string; version: string; llm_provider: string }> {
  return apiRequest("/health");
}

export function fetchDagCatalog(): Promise<DAGCatalogResponse> {
  return apiRequest("/dag/catalog");
}

export function fetchThemes(): Promise<ThemeItem[]> {
  return apiRequest("/themes");
}

export function fetchStylePacks(): Promise<StylePackItem[]> {
  return apiRequest("/style-packs");
}

export function fetchOntologies(versionId: string): Promise<OntologyItem[]> {
  return apiRequest(`/versions/${versionId}/ontologies`);
}

export function createOntology(
  versionId: string,
  payload: {
    category: string;
    vi_keyword: string;
    en_visual_expansion: string;
    negative_terms: string;
    priority: number;
    is_active?: boolean;
  }
): Promise<{ id: string; vi_keyword: string; category: string }> {
  return apiRequest(`/versions/${versionId}/ontologies`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function patchOntology(
  versionId: string,
  ontologyId: string,
  payload: {
    en_visual_expansion?: string;
    negative_terms?: string;
    priority?: number;
    is_active?: boolean;
  }
): Promise<{ id: string; vi_keyword: string; priority: number; is_active: boolean }> {
  return apiRequest(`/versions/${versionId}/ontologies/${ontologyId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteOntology(
  versionId: string,
  ontologyId: string
): Promise<{ deleted: boolean; id: string }> {
  return apiRequest(`/versions/${versionId}/ontologies/${ontologyId}`, {
    method: "DELETE",
  });
}

export function fetchTuningEvaluations(params?: {
  episodeId?: string | null;
  datasetOnly?: boolean;
}): Promise<TuningEvaluationsResponse> {
  const qs = new URLSearchParams();
  if (params?.episodeId) qs.set("episode_id", params.episodeId);
  if (params?.datasetOnly) qs.set("dataset_only", "true");
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiRequest(`/tuning/evaluations${suffix}`);
}

export function createTuningEvaluation(payload: {
  shot_render_id: string;
  rating_score: number;
  is_dataset_candidate: boolean;
  failure_tags_json: string[];
  notes_vi: string;
}): Promise<{ id: string; rating_score: number; is_dataset_candidate: boolean }> {
  return apiRequest("/tuning/evaluations", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchLoraJobs(
  sourcePackVersionId?: string
): Promise<LoraTrainingJobItem[]> {
  const qs = sourcePackVersionId
    ? `?source_pack_version_id=${encodeURIComponent(sourcePackVersionId)}`
    : "";
  return apiRequest(`/tuning/lora-jobs${qs}`);
}

export function createLoraJob(payload: {
  source_pack_version_id: string;
  target_type: "IMAGE_LORA" | "VIDEO_LORA";
  trainer_engine: "ai-toolkit" | "musubi-tuner";
  rank: number;
  alpha: number;
  learning_rate: number;
  steps: number;
  target_version_tag?: string;
  simulate_progress?: boolean;
}): Promise<LoraTrainingJobItem> {
  return apiRequest("/tuning/lora-jobs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function promoteGoldenPack(
  packId: string,
  versionId: string
): Promise<PromoteGoldenResponse> {
  return apiRequest(`/style-packs/${packId}/versions/${versionId}/promote`, {
    method: "POST",
  });
}

export function updateAssetLifecycle(
  packId: string,
  versionId: string,
  assetId: string,
  lifecycleStatus: LoraLifecycleStatus,
  validationNoteVi = ""
): Promise<Record<string, unknown>> {
  return apiRequest(
    `/style-packs/${packId}/versions/${versionId}/assets/${assetId}/lifecycle`,
    {
      method: "PATCH",
      body: JSON.stringify({
        lifecycle_status: lifecycleStatus,
        validation_note_vi: validationNoteVi,
      }),
    }
  );
}

export function getCostSummary(
  episodeId?: string | null
): Promise<CostLedgerSummaryResponse> {
  const qs = episodeId ? `?episode_id=${encodeURIComponent(episodeId)}` : "";
  return apiRequest(`/costs/summary${qs}`);
}

export function fetchRenderJobs(episodeId?: string | null): Promise<RenderJobsResponse> {
  const qs = episodeId ? `?episode_id=${encodeURIComponent(episodeId)}` : "";
  return apiRequest(`/jobs${qs}`);
}

export function recoverStaleJobs(): Promise<JobRecoverResponse> {
  return apiRequest("/jobs/recover", { method: "POST" });
}

export function createTheme(payload: {
  slug: string;
  name_vi: string;
  description_vi: string;
  brief_schema_json: BriefSchema;
  default_guardrails_json: string[];
}): Promise<{ id: string; slug: string; name_vi: string; brief_schema_json: BriefSchema }> {
  return apiRequest("/themes", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function createStylePack(payload: {
  theme_id: string;
  slug: string;
  name_vi: string;
  description_vi: string;
  is_locked_ip?: boolean;
}): Promise<{ id: string; slug: string; name_vi: string; theme_id: string }> {
  return apiRequest("/style-packs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function createStylePackVersion(
  packId: string,
  payload: {
    version_tag: string;
    visual_config_json?: Record<string, unknown>;
    post_preset_json?: Record<string, unknown>;
    director_system_prompt?: string;
    changelog_vi?: string;
  }
): Promise<{ id: string; style_pack_id: string; version_tag: string; status: string }> {
  return apiRequest(`/style-packs/${packId}/versions`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function batchCreateEpisodes(
  seriesId: string,
  payload: {
    style_pack_version_id: string;
    require_golden?: boolean;
    episodes: BatchEpisodeDraft[];
  }
): Promise<{
  series_id: string;
  created_count: number;
  created_episodes: Array<{ id: string; episode_number: number; title_vi: string; status: string }>;
}> {
  return apiRequest(`/series/${seriesId}/episodes/batch-create`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function batchRunEpisodes(payload: {
  episode_ids: string[];
  mode: "KEYFRAME_ONLY" | "FULL_PIPELINE";
  auto_stop_gpu_after?: boolean;
  force_stop_ready_gpu?: boolean;
}): Promise<BatchRunResponse> {
  return apiRequest("/episodes/batch-run", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchSeries(): Promise<SeriesItem[]> {
  return apiRequest("/series");
}

export function createSeries(payload: {
  theme_id: string;
  default_pack_version_id?: string | null;
  title_vi: string;
  synopsis_vi?: string;
  aspect_ratio?: "9:16" | "16:9" | "1:1";
  target_duration_sec?: number;
}): Promise<{ id: string; title_vi: string; aspect_ratio: string }> {
  return apiRequest("/series", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function fetchEpisodes(): Promise<EpisodeSummary[]> {
  return apiRequest("/episodes");
}

export function fetchEpisodeDetail(episodeId: string): Promise<EpisodeDetail> {
  return apiRequest(`/episodes/${episodeId}`);
}

export function createEpisode(payload: {
  series_id: string;
  episode_number: number;
  title_vi: string;
  style_pack_version_id: string;
  raw_script_vi: string;
  dynamic_brief_values: Record<string, unknown>;
  graph_template?: "fast_8" | "cinematic_11" | "lipsync_12";
}): Promise<{ id: string; title_vi: string; status: string; dag_graph_json: DAGGraph }> {
  return apiRequest("/episodes", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateEpisode(
  episodeId: string,
  payload: {
    title_vi?: string;
    raw_script_vi?: string;
    style_pack_version_id?: string;
    dynamic_brief_values?: Record<string, unknown>;
  }
): Promise<{
  id: string;
  title_vi: string;
  raw_script_vi: string;
  style_pack_version_id: string;
  dynamic_brief_values: Record<string, unknown>;
  status: string;
  stale_node_ids: string[];
}> {
  return apiRequest(`/episodes/${episodeId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function saveEpisodeGraph(
  episodeId: string,
  graph: DAGGraph
): Promise<SaveGraphResponse> {
  return apiRequest(`/episodes/${episodeId}/graph`, {
    method: "PUT",
    body: JSON.stringify(graph),
  });
}

export function applyEpisodeGraphTemplate(
  episodeId: string,
  templateId: "fast_8" | "cinematic_11" | "lipsync_12"
): Promise<SaveGraphResponse & { template_id: string; dag_graph_json: DAGGraph }> {
  return apiRequest(`/episodes/${episodeId}/graph/apply-template`, {
    method: "POST",
    body: JSON.stringify({ template_id: templateId }),
  });
}

export function runSingleNode(
  episodeId: string,
  nodeId: string,
  force = false
): Promise<RunGraphResponse> {
  return apiRequest(`/episodes/${episodeId}/graph/nodes/${nodeId}/run`, {
    method: "POST",
    body: JSON.stringify({ force }),
  });
}

export function runAllNodes(
  episodeId: string,
  force = false,
  stopAfterPhase?: PhaseGroup
): Promise<RunGraphResponse> {
  return apiRequest(`/episodes/${episodeId}/graph/run-all`, {
    method: "POST",
    body: JSON.stringify({
      force,
      ...(stopAfterPhase ? { stop_after_phase: stopAfterPhase } : {}),
    }),
  });
}

export function getNodeMediaUrl(
  episodeId: string,
  nodeId: string,
  index = 0,
  kind: "auto" | "image" | "video" | "audio" | "sfx" = "auto",
  cacheBust?: string
): string {
  const params = new URLSearchParams({
    index: String(index),
    kind,
  });
  if (cacheBust) params.set("v", cacheBust);
  return `${API_BASE_URL}/episodes/${episodeId}/nodes/${nodeId}/media?${params.toString()}`;
}

export function resolveApiUrl(relativePath: string): string {
  if (relativePath.startsWith("http://") || relativePath.startsWith("https://")) {
    return relativePath;
  }
  const normalized =
    API_BASE_URL.endsWith("/api/v1") && relativePath.startsWith("/api/v1/")
      ? relativePath.slice("/api/v1".length)
      : relativePath;
  return `${API_BASE_URL}${normalized.startsWith("/") ? "" : "/"}${normalized}`;
}

export function fetchEpisodeAssets(episodeId: string): Promise<EpisodeAssetsResponse> {
  return apiRequest(`/episodes/${episodeId}/assets`);
}

export function uploadEpisodeAsset(
  episodeId: string,
  payload: {
    category: "ref" | "audio" | "script";
    filename: string;
    content_base64: string;
    attach_to_ref_node?: boolean;
  }
): Promise<{
  episode_id: string;
  category: string;
  filename: string;
  size_bytes: number;
  r2_key: string;
  r2_uploaded: boolean;
  url: string;
  attached_ref_node_id: string | null;
}> {
  return apiRequest(`/episodes/${episodeId}/assets/upload`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteEpisodeAsset(
  episodeId: string,
  category: "ref" | "audio" | "script",
  filename: string
): Promise<{ deleted: boolean; filename: string }> {
  return apiRequest(
    `/episodes/${episodeId}/assets/files/${category}/${encodeURIComponent(filename)}`,
    { method: "DELETE" }
  );
}

export function sendDirectorChat(
  episodeId: string,
  payload: { message_vi: string; target_node_id?: string | null }
): Promise<{ episode_id: string; reply_vi: string; target_node_id: string | null }> {
  return apiRequest(`/episodes/${episodeId}/director/chat`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function approveShotKeyframe(
  shotId: string,
  approved: boolean
): Promise<{ shot_id: string; is_keyframe_approved: boolean }> {
  return apiRequest(`/shots/${shotId}/approve-keyframe`, {
    method: "PATCH",
    body: JSON.stringify({ approved }),
  });
}

export function approveShotVideo(
  shotId: string,
  approved: boolean
): Promise<{ shot_id: string; is_video_approved: boolean }> {
  return apiRequest(`/shots/${shotId}/approve-video`, {
    method: "PATCH",
    body: JSON.stringify({ approved }),
  });
}

export function runEpisodeQA(episodeId: string): Promise<EpisodeQAReport> {
  return apiRequest(`/episodes/${episodeId}/qa/run`, {
    method: "POST",
  });
}

export function fetchGpuInstances(): Promise<GPUInstanceItem[]> {
  return apiRequest("/gpu/instances");
}

export function fetchVastOffers(
  minDiskGb = 250
): Promise<{ count: number; offers: VastOfferItem[] }> {
  return apiRequest(`/gpu/vast/offers?min_disk_gb=${minDiskGb}`);
}

export function provisionGpuInstance(payload: {
  offer_id: number;
  hourly_price_usd: number;
  disk_gb?: number;
  local_tunnel_port?: number;
}): Promise<{ id: string; external_instance_id: string; status: string; hourly_price_usd: number }> {
  return apiRequest("/gpu/instances/provision", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function startGpuInstance(
  instanceId: string
): Promise<{ id: string; status: string }> {
  return apiRequest(`/gpu/instances/${instanceId}/start`, { method: "POST" });
}

export function stopGpuInstance(
  instanceId: string
): Promise<{ instance_id: string; status: string }> {
  return apiRequest(`/gpu/instances/${instanceId}/stop`, { method: "POST" });
}

export function destroyGpuInstance(
  instanceId: string
): Promise<{ instance_id: string; status: string }> {
  return apiRequest(`/gpu/instances/${instanceId}/destroy`, { method: "POST" });
}

export function triggerAutoIdleCheck(): Promise<{
  auto_stopped_instance_ids: string[];
  count: number;
}> {
  return apiRequest("/gpu/instances/auto-idle-check", { method: "POST" });
}

export function fetchEditorProject(episodeId: string): Promise<EditProjectItem> {
  return apiRequest(`/episodes/${episodeId}/editor`);
}

export function initEditorProject(
  episodeId: string,
  tailTrimSec = 0.3
): Promise<EditProjectItem> {
  return apiRequest(`/episodes/${episodeId}/editor/init`, {
    method: "POST",
    body: JSON.stringify({ tail_trim_sec: tailTrimSec }),
  });
}

export function saveEditorProject(
  episodeId: string,
  payload: {
    segments_json: EditSegment[];
    streams_json: EditStream[];
    visual_filters_json: Record<string, unknown>;
    subtitle_style_json: Record<string, unknown>;
    cut_mode: "LOSSLESS_KEYFRAME" | "SMART_CUT" | "MASTER_FILTER";
  }
): Promise<{ id: string; cut_mode: string; segment_count: number }> {
  return apiRequest(`/episodes/${episodeId}/editor`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function captureEditorSnapshot(
  episodeId: string,
  payload: {
    timestamp_sec: number;
    source_video_path?: string | null;
    save_to_style_pack?: boolean;
    asset_name_vi?: string;
  }
): Promise<SnapshotResponse> {
  return apiRequest(`/episodes/${episodeId}/editor/snapshot`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getEditorMediaUrl(episodeId: string, cacheBust?: number): string {
  const qs = cacheBust ? `?t=${cacheBust}` : "";
  return `${API_BASE_URL}/episodes/${episodeId}/editor/media${qs}`;
}

export function previewEditorCommand(
  episodeId: string,
  exportMode: "LOSSLESS" | "SMART_CUT" | "MASTER_RENDER"
): Promise<PreviewCommandResponse> {
  return apiRequest(`/episodes/${episodeId}/editor/preview-command`, {
    method: "POST",
    body: JSON.stringify({ export_mode: exportMode }),
  });
}

export function exportEditorVideo(
  episodeId: string,
  exportMode: "LOSSLESS" | "SMART_CUT" | "MASTER_RENDER",
  aspectRatio: "9:16" | "16:9" | "1:1" = "9:16"
): Promise<ExportResponse> {
  return apiRequest(`/episodes/${episodeId}/editor/export`, {
    method: "POST",
    body: JSON.stringify({ export_mode: exportMode, aspect_ratio: aspectRatio }),
  });
}

export interface ManagedWebSocket {
  close: () => void;
}

export function createEpisodeWebSocket(
  episodeId: string,
  onMessage: (event: WsStudioEvent) => void,
  onStatusChange: (connected: boolean) => void
): ManagedWebSocket {
  let closedByCaller = false;
  let socket: WebSocket | null = null;
  let retryAttempt = 0;
  let lastSeq = 0;
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  let pingTimer: ReturnType<typeof setInterval> | null = null;

  const clearTimers = () => {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (pingTimer) {
      clearInterval(pingTimer);
      pingTimer = null;
    }
  };

  const connect = () => {
    if (closedByCaller) return;
    try {
      const qs = lastSeq > 0 ? `?last_seq=${lastSeq}` : "";
      socket = new WebSocket(`${WS_BASE_URL}/ws/episodes/${episodeId}${qs}`);
    } catch {
      onStatusChange(false);
      scheduleReconnect();
      return;
    }

    socket.onopen = () => {
      retryAttempt = 0;
      onStatusChange(true);
      if (pingTimer) clearInterval(pingTimer);
      pingTimer = setInterval(() => {
        if (socket && socket.readyState === WebSocket.OPEN) {
          socket.send("ping");
        }
      }, 25000);
    };

    socket.onmessage = (evt) => {
      try {
        const parsed = JSON.parse(String(evt.data)) as WsStudioEvent;
        if (typeof parsed.seq === "number" && parsed.seq > lastSeq) {
          lastSeq = parsed.seq;
        }
        onMessage(parsed);
      } catch {
        // Bỏ qua frame không phải JSON
      }
    };

    socket.onclose = () => {
      onStatusChange(false);
      if (pingTimer) {
        clearInterval(pingTimer);
        pingTimer = null;
      }
      if (!closedByCaller) {
        scheduleReconnect();
      }
    };

    socket.onerror = () => {
      onStatusChange(false);
    };
  };

  const scheduleReconnect = () => {
    if (closedByCaller) return;
    const delayMs = Math.min(1000 * 2 ** retryAttempt, 10000);
    retryAttempt += 1;
    reconnectTimer = setTimeout(connect, delayMs);
  };

  connect();

  return {
    close: () => {
      closedByCaller = true;
      clearTimers();
      if (socket) {
        socket.close();
        socket = null;
      }
    },
  };
}

// =========================================================================
// PHÒNG BIÊN KỊCH AI HUMAN-IN-THE-LOOP (/api/v1/script-studio)
// =========================================================================

export function fetchScriptVoices(): Promise<VoicePresetItem[]> {
  return apiRequest("/script-studio/voices");
}

export function fetchScriptSessions(): Promise<ScriptSessionSummary[]> {
  return apiRequest("/script-studio/sessions");
}

export function fetchScriptSessionDetail(
  sessionId: string
): Promise<ScriptSessionDetail> {
  return apiRequest(`/script-studio/sessions/${encodeURIComponent(sessionId)}`);
}

export function deleteScriptSession(
  sessionId: string
): Promise<{ deleted: boolean; session_id: string }> {
  return apiRequest(`/script-studio/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
  });
}

export function createScriptSession(payload: {
  session_id?: string;
  topic: string;
  audience?: string;
  target_duration_sec?: number;
  needs_facts?: boolean;
  default_voice?: string;
  notes?: string;
  auto_run?: boolean;
}): Promise<ScriptSessionDetail> {
  return apiRequest("/script-studio/sessions", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function runScriptSession(sessionId: string): Promise<ScriptSessionDetail> {
  return apiRequest(
    `/script-studio/sessions/${encodeURIComponent(sessionId)}/run`,
    { method: "POST" }
  );
}

export function updateScriptFacts(
  sessionId: string,
  facts: ScriptFact[]
): Promise<ScriptSessionDetail> {
  return apiRequest(
    `/script-studio/sessions/${encodeURIComponent(sessionId)}/facts`,
    {
      method: "PUT",
      body: JSON.stringify({ facts }),
    }
  );
}

export function selectOrUpdateScriptConcept(
  sessionId: string,
  concept: ScriptConcept
): Promise<ScriptSessionDetail> {
  return apiRequest(
    `/script-studio/sessions/${encodeURIComponent(sessionId)}/concept`,
    {
      method: "PUT",
      body: JSON.stringify({ concept }),
    }
  );
}

export function updateScriptScreenplay(
  sessionId: string,
  screenplay: ScriptScreenplay
): Promise<ScriptSessionDetail> {
  return apiRequest(
    `/script-studio/sessions/${encodeURIComponent(sessionId)}/screenplay`,
    {
      method: "PUT",
      body: JSON.stringify({ screenplay }),
    }
  );
}

export function decideScriptGate(
  sessionId: string,
  payload: {
    gate: "G0" | "G1" | "G2";
    action: "approve" | "revise" | "reject";
    reviewer?: string;
    note?: string;
    auto_run?: boolean;
  }
): Promise<ScriptSessionDetail> {
  return apiRequest(
    `/script-studio/sessions/${encodeURIComponent(sessionId)}/decide`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export function promoteScriptToEpisode(
  sessionId: string,
  payload: {
    title_vi?: string;
    style_pack_version_id?: string | null;
    aspect_ratio?: "9:16" | "16:9" | "1:1";
    graph_template?: "fast_8" | "cinematic_11" | "lipsync_12";
  }
): Promise<{
  episode_id: string;
  title_vi: string;
  style_pack_version_id: string;
  used_neutral_style_pack: boolean;
  graph_template: string;
  shot_count: number;
}> {
  return apiRequest(
    `/script-studio/sessions/${encodeURIComponent(sessionId)}/promote`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}
