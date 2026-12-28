export type PortType = "text" | "style" | "image" | "video" | "audio";

export type NodeType =
  | "script"
  | "stylepack"
  | "ref_image"
  | "prompt_card"
  | "ai_director"
  | "gen_keyframe"
  | "gen_video"
  | "gen_audio"
  | "post_export";

export type NodeStatus = "IDLE" | "RUNNING" | "DONE" | "STALE" | "ERROR";

export type PhaseGroup =
  | "P0_LLM"
  | "P1_IMAGE"
  | "P2_VIDEO"
  | "P3_AUDIO"
  | "P4_FFMPEG";

export interface PortColorInfo {
  hex: string;
  label_vi: string;
}

export interface PortSpec {
  handle: string;
  port_type: PortType;
  label_vi: string;
  required: boolean;
  allow_multiple: boolean;
  data_kind?: string;
  accepted_data_kinds?: string[];
}

export interface NodeCatalogItem {
  node_type: NodeType;
  category_vi: string;
  label_vi: string;
  phase_group: PhaseGroup;
  inputs: PortSpec[];
  outputs: PortSpec[];
}

export interface DAGCatalogResponse {
  port_types: Record<PortType, PortColorInfo>;
  nodes: Record<NodeType, NodeCatalogItem>;
}

export interface DAGPosition {
  x: number;
  y: number;
}

export interface DAGNode {
  id: string;
  type: NodeType;
  label_vi?: string;
  position: DAGPosition;
  config?: Record<string, unknown>;
}

export interface DAGEdge {
  id: string;
  source: string;
  sourceHandle: string;
  target: string;
  targetHandle: string;
  portType: PortType;
}

export interface DAGGraph {
  nodes: DAGNode[];
  edges: DAGEdge[];
}

export interface NodeOutputState {
  status: NodeStatus;
  node_type?: NodeType;
  phase_group?: PhaseGroup;
  input_hash?: string;
  outputs?: Record<string, unknown>;
  preview?: Record<string, unknown>;
  gpu_cost_usd?: number;
  llm_cost_usd?: number;
  duration_ms?: number;
  error_vi?: string;
  missing_handle?: string;
  updated_at?: string;
}

export interface BriefFieldSchema {
  key: string;
  label_vi: string;
  type: "select" | "text" | "textarea" | "number" | "boolean";
  required?: boolean;
  options?: string[];
}

export interface BriefSchema {
  fields: BriefFieldSchema[];
}

export interface ThemeItem {
  id: string;
  slug: string;
  name_vi: string;
  description_vi: string | null;
  brief_schema_json: BriefSchema;
  default_guardrails_json: string[];
}

export interface StylePackVersionSummary {
  id: string;
  version_tag: string;
  status: "TUNING" | "GOLDEN" | "ARCHIVED";
}

export interface StylePackItem {
  id: string;
  theme_id: string;
  slug: string;
  name_vi: string;
  description_vi: string | null;
  active_golden_version_id: string | null;
  is_locked_ip: boolean;
  versions: StylePackVersionSummary[];
}

export interface OntologyItem {
  id: string;
  category: string;
  vi_keyword: string;
  en_visual_expansion: string;
  negative_terms: string | null;
  priority: number;
  is_active: boolean;
}

export interface SeriesItem {
  id: string;
  theme_id: string;
  default_pack_version_id: string | null;
  title_vi: string;
  aspect_ratio: "9:16" | "16:9" | "1:1";
  target_duration_sec: number;
}

export interface ShotItem {
  id: string;
  shot_index: number;
  duration_sec: number;
  shot_type: string;
  camera_motion: string;
  scene_desc_vi: string;
  narration_line_vi: string;
  compiled_image_prompt?: string | null;
  compiled_video_prompt?: string | null;
  compiled_negative_prompt?: string | null;
  is_keyframe_approved: boolean;
  is_video_approved: boolean;
  selected_keyframe_render_id: string | null;
  selected_video_render_id: string | null;
}

export interface EpisodeSummary {
  id: string;
  series_id: string;
  episode_number: number;
  title_vi: string;
  style_pack_version_id: string;
  status: string;
  total_gpu_cost_usd: number;
  total_llm_cost_usd: number;
}

export interface EpisodeDetail extends EpisodeSummary {
  raw_script_vi: string;
  dynamic_brief_values: Record<string, unknown>;
  dag_graph_json: DAGGraph;
  dag_node_outputs_json: Record<string, NodeOutputState>;
  shots: ShotItem[];
}

export interface GPUInstanceItem {
  id: string;
  provider: string;
  external_instance_id: string | null;
  gpu_model: string;
  vram_gb: number;
  disk_gb: number;
  hourly_price_usd: number;
  status: string;
  ram_disk_loaded_packs: string[];
  idle_timeout_min: number;
  daily_budget_cap_usd: number;
  accumulated_cost_usd: number;
}

export interface VastOfferItem {
  offer_id: number;
  gpu_name: string;
  num_gpus: number;
  gpu_ram_mb: number;
  reliability: number;
  verified: boolean;
  disk_space_gb: number;
  inet_down_mbps: number;
  inet_down_cost_usd_per_gb: number;
  inet_up_cost_usd_per_gb: number;
  dph_total_usd: number;
  estimated_1hr_total_usd: number;
  ssh_direct: boolean;
  geolocation: string;
}

export interface DirectorChatMessage {
  id: string;
  role: "user" | "assistant";
  text_vi: string;
  target_node_id?: string | null;
  created_at: string;
}

export interface EditSegment {
  id: string;
  label: string;
  source_path?: string;
  source_r2_key?: string;
  start: number;
  end: number;
  keep: boolean;
  order: number;
  subtitle_vi?: string;
}

export interface EditStream {
  id: string;
  type: string;
  codec?: string;
  local_path?: string;
  r2_key?: string;
  enabled: boolean;
  gain_db?: number;
  ducking?: boolean;
}

export interface EditProjectItem {
  id: string;
  episode_id: string;
  cut_mode: "LOSSLESS_KEYFRAME" | "SMART_CUT" | "MASTER_FILTER";
  segments_json: EditSegment[];
  streams_json: EditStream[];
  keyframes_index_json: number[];
  waveform_peaks_json: number[];
  visual_filters_json?: Record<string, unknown>;
  subtitle_style_json?: Record<string, unknown>;
}

export interface SnapshotResponse {
  episode_id: string;
  snapshot_path: string;
  r2_key: string;
  saved_style_pack_asset: Record<string, unknown> | null;
}

export interface TuningRenderEvaluationItem {
  shot_render_id: string;
  shot_id: string;
  episode_id: string;
  shot_index: number;
  render_stage: string;
  status: string;
  seed: number | null;
  latest_evaluation: {
    id: string;
    rating_score: number;
    is_dataset_candidate: boolean;
    failure_tags_json: string[];
    notes_vi: string;
  } | null;
}

export interface TuningEvaluationsResponse {
  summary: {
    total_renders: number;
    evaluated_count: number;
    dataset_candidate_count: number;
    avg_rating: number | null;
    failure_tag_counts: Record<string, number>;
  };
  items: TuningRenderEvaluationItem[];
}

export interface LossPoint {
  step: number;
  loss: number;
}

export interface LoraTrainingJobItem {
  id: string;
  source_pack_version_id: string;
  target_pack_version_id: string | null;
  target_type: "IMAGE_LORA" | "VIDEO_LORA";
  trainer_engine: string;
  status: string;
  progress_pct: number;
  dataset_manifest_json: Record<string, unknown>;
  hyperparams_json: Record<string, unknown>;
  loss_history_json: LossPoint[];
  output_asset_id: string | null;
  output_asset: Record<string, unknown> | null;
  cost_usd: number;
  created_at: string;
  finished_at: string | null;
}

export interface PromoteGoldenResponse {
  style_pack_id: string;
  active_golden_version_id: string;
  version_tag: string;
  status: string;
}

export interface BatchEpisodeDraft {
  episode_number: number;
  title_vi: string;
  raw_script_vi: string;
  dynamic_brief_values: Record<string, unknown>;
}

export interface BatchRunResultItem {
  episode_id: string;
  title_vi: string;
  status: "SUCCEEDED" | "FAILED";
  executed_node_ids: string[];
  gpu_cost_usd: number;
  llm_cost_usd: number;
  error_vi?: string | null;
}

export interface BatchRunResponse {
  mode: "KEYFRAME_ONLY" | "FULL_PIPELINE";
  total_episodes: number;
  succeeded_count: number;
  failed_count: number;
  total_gpu_cost_usd: number;
  total_llm_cost_usd: number;
  avg_cost_per_episode_usd: number;
  auto_stopped_gpu_ids: string[];
  results: BatchRunResultItem[];
}

export interface PreviewCommandResponse {
  export_mode: string;
  kept_segments: number;
  ffmpeg_command: string;
}

export interface ExportResponse {
  export_id: string;
  export_mode: string;
  output_video_path: string;
  output_video_r2_key: string;
  duration_sec: number;
  render_time_ms: number;
  measured_lufs: number | null;
  ffmpeg_command_used: string;
}

export interface SaveGraphResponse {
  episode_id: string;
  graph: DAGGraph;
  node_outputs: Record<string, NodeOutputState>;
  stale_node_ids: string[];
}

export interface RunGraphResponse {
  episode_id: string;
  executed_node_ids: string[];
  cached_node_ids: string[];
  execution_order: string[];
  node_outputs: Record<string, NodeOutputState>;
  total_gpu_cost_usd: number;
  total_llm_cost_usd: number;
}

export type EpisodeAssetCategory =
  | "script"
  | "ref"
  | "audio"
  | "image"
  | "video"
  | "style_pack";

export interface EpisodeAssetItem {
  id: string;
  category: EpisodeAssetCategory;
  name: string;
  source: string;
  mime_type: string;
  size_bytes: number | null;
  r2_key: string | null;
  local_path?: string | null;
  url: string | null;
  text_preview: string | null;
  is_secret_ip: boolean;
  deletable: boolean;
  upload_filename: string | null;
}

export interface EpisodeAssetsResponse {
  episode_id: string;
  counts: Record<EpisodeAssetCategory, number>;
  total: number;
  items: EpisodeAssetItem[];
}

export interface WsStudioEvent {
  event: string;
  episode_id?: string;
  node_id?: string;
  node_ids?: string[];
  status?: NodeStatus;
  phase_group?: PhaseGroup;
  active_edge_ids?: string[];
  input_hash?: string;
  preview?: Record<string, unknown>;
  error_vi?: string;
  total_gpu_cost_usd?: number;
  total_llm_cost_usd?: number;
}
