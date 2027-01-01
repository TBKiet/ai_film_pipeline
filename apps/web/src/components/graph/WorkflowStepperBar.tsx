"use client";

import Link from "next/link";
import { CheckCircle2, Circle, Play, ArrowRight, Pause } from "lucide-react";
import type { EpisodeDetail, GPUInstanceItem, NodeType } from "@/types/studio";

interface WorkflowStepperBarProps {
  episode: EpisodeDetail;
  gpuInstances: GPUInstanceItem[];
  runningGraph: boolean;
  onFocusNode: (nodeId: string) => void;
  onRunNode: (nodeId: string) => void;
  onRunToGate1: () => void;
  onStopGpu: (instanceId: string) => void;
}

function findNodeByType(episode: EpisodeDetail, type: NodeType) {
  return episode.dag_graph_json.nodes.find((n) => n.type === type) ?? null;
}

function isNodeDone(episode: EpisodeDetail, nodeId?: string): boolean {
  if (!nodeId) return false;
  return episode.dag_node_outputs_json[nodeId]?.status === "DONE";
}

export function WorkflowStepperBar({
  episode,
  gpuInstances,
  runningGraph,
  onFocusNode,
  onRunNode,
  onRunToGate1,
  onStopGpu,
}: WorkflowStepperBarProps) {
  const scriptNode = findNodeByType(episode, "script");
  const directorNode = findNodeByType(episode, "ai_director");
  const audioNode = findNodeByType(episode, "gen_audio");
  const kfNode = findNodeByType(episode, "gen_keyframe");
  const vidNode = findNodeByType(episode, "gen_video");
  const lipSyncNode = findNodeByType(episode, "lip_sync");
  const exportNode = findNodeByType(episode, "post_export");
  const epQaNode = findNodeByType(episode, "episode_qa");

  const hasScript = Boolean(
    episode.raw_script_vi?.trim() ||
      String(scriptNode?.config?.raw_script_vi ?? "").trim()
  );
  const step1Done = hasScript;
  const step2Done =
    isNodeDone(episode, directorNode?.id) &&
    (!audioNode || isNodeDone(episode, audioNode.id));
  const step3Done = isNodeDone(episode, kfNode?.id);

  const shots = episode.shots ?? [];
  const approvedKf = shots.filter((s) => s.is_keyframe_approved).length;
  const step4Done = shots.length > 0 && approvedKf === shots.length;

  const videoStageTarget = lipSyncNode ?? vidNode;
  const step5Done = isNodeDone(episode, videoStageTarget?.id);
  const finalStageTarget = epQaNode ?? exportNode;
  const step6Done = isNodeDone(episode, exportNode?.id);

  const readyGpu =
    gpuInstances.find((g) => g.status === "READY" || g.status === "BUSY") ?? null;

  const steps = [
    {
      num: 1,
      label: "Kịch bản & Ref",
      done: step1Done,
      targetNodeId: scriptNode?.id,
    },
    {
      num: 2,
      label: "Phân cảnh & Giọng ($0)",
      done: step2Done,
      targetNodeId: audioNode?.id ?? directorNode?.id,
    },
    {
      num: 3,
      label: "Ảnh Khung Hình",
      done: step3Done,
      targetNodeId: kfNode?.id,
    },
    {
      num: 4,
      label:
        shots.length > 0 ? `Cổng 1 (${approvedKf}/${shots.length})` : "Cổng Duyệt 1",
      done: step4Done,
      href: "/review",
    },
    {
      num: 5,
      label: lipSyncNode ? "Video & Lip-Sync" : "Quay Video AI",
      done: step5Done,
      targetNodeId: videoStageTarget?.id,
    },
    {
      num: 6,
      label: "QA & Xuất MP4",
      done: step6Done,
      targetNodeId: finalStageTarget?.id,
    },
  ];

  const currentIdx = steps.findIndex((s) => !s.done);
  const activeStepNum = currentIdx === -1 ? 6 : steps[currentIdx].num;

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#202936] bg-[#0e1218] px-3.5 py-2">
      <div className="flex flex-wrap items-center gap-1.5">
        {steps.map((step, idx) => {
          const isCurrent = step.num === activeStepNum && !step.done;
          const cls = `flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
            step.done
              ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-300"
              : isCurrent
              ? "border-[#e5a04b]/60 bg-[#e5a04b]/15 text-[#f6c478]"
              : "border-[#222c3b] bg-[#141922] text-[#8d9cb0] hover:border-[#334155] hover:text-[#cbd5e1]"
          }`;
          const content = (
            <>
              {step.done ? (
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
              ) : (
                <Circle className="h-3 w-3 shrink-0 opacity-70" />
              )}
              <span>
                {step.num}. {step.label}
              </span>
            </>
          );

          return (
            <div key={step.num} className="flex items-center gap-1">
              {step.href ? (
                <Link href={step.href} className={cls}>
                  {content}
                </Link>
              ) : (
                <button
                  type="button"
                  onClick={() => step.targetNodeId && onFocusNode(step.targetNodeId)}
                  className={cls}
                >
                  {content}
                </button>
              )}
              {idx < steps.length - 1 && (
                <ArrowRight className="h-3 w-3 text-[#415066]" />
              )}
            </div>
          );
        })}
      </div>

      {/* Nút hành động kế tiếp gợi ý theo trạng thái thực */}
      <div className="flex items-center gap-2">
        {activeStepNum === 1 && (
          <Link
            href="/brief"
            className="flex items-center gap-1.5 rounded-lg bg-[#e5a04b] px-3 py-1 text-[11px] font-semibold text-[#0b0d10] hover:bg-[#f0b15f]"
          >
            <span>Nhập kịch bản ở Tab 1</span>
            <ArrowRight className="h-3 w-3" />
          </Link>
        )}

        {activeStepNum === 2 && (audioNode || directorNode) && (
          <button
            type="button"
            disabled={runningGraph}
            onClick={() => onRunNode((audioNode ?? directorNode)!.id)}
            className="flex items-center gap-1.5 rounded-lg bg-[#e5a04b] px-3 py-1 text-[11px] font-semibold text-[#0b0d10] hover:bg-[#f0b15f] disabled:opacity-50"
          >
            <Play className="h-3 w-3 fill-current" />
            <span>Chạy Phân cảnh &amp; Giọng ($0 GPU)</span>
          </button>
        )}

        {activeStepNum === 3 && (
          <button
            type="button"
            disabled={runningGraph}
            onClick={onRunToGate1}
            className="flex items-center gap-1.5 rounded-lg bg-sky-500 px-3 py-1 text-[11px] font-semibold text-[#0b0d10] hover:bg-sky-400 disabled:opacity-50"
          >
            <Play className="h-3 w-3 fill-current" />
            <span>Chạy Ảnh tới Cổng 1</span>
          </button>
        )}

        {activeStepNum === 4 && (
          <Link
            href="/review"
            className="flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1 text-[11px] font-semibold text-[#0b0d10] hover:bg-emerald-400"
          >
            <span>Mở Cổng Duyệt 1</span>
            <ArrowRight className="h-3 w-3" />
          </Link>
        )}

        {activeStepNum === 5 && videoStageTarget && (
          <button
            type="button"
            disabled={runningGraph}
            onClick={() => onRunNode(videoStageTarget.id)}
            className="flex items-center gap-1.5 rounded-lg bg-orange-500 px-3 py-1 text-[11px] font-semibold text-[#0b0d10] hover:bg-orange-400 disabled:opacity-50"
          >
            <Play className="h-3 w-3 fill-current" />
            <span>
              {lipSyncNode ? "Chạy Video & Lip-Sync" : "Chạy Quay Video AI"}
            </span>
          </button>
        )}

        {activeStepNum === 6 && !step6Done && finalStageTarget && (
          <button
            type="button"
            disabled={runningGraph}
            onClick={() => onRunNode(finalStageTarget.id)}
            className="flex items-center gap-1.5 rounded-lg bg-[#e5a04b] px-3 py-1 text-[11px] font-semibold text-[#0b0d10] hover:bg-[#f0b15f] disabled:opacity-50"
          >
            <Play className="h-3 w-3 fill-current" />
            <span>Chạy QA &amp; Xuất MP4</span>
          </button>
        )}

        {step6Done && (
          <Link
            href="/editor"
            className="flex items-center gap-1.5 rounded-lg border border-emerald-500/50 bg-emerald-500/15 px-3 py-1 text-[11px] font-semibold text-emerald-300 hover:bg-emerald-500/25"
          >
            <span>Mở Phòng Cắt Dựng</span>
            <ArrowRight className="h-3 w-3" />
          </Link>
        )}

        {step6Done && readyGpu && (
          <button
            type="button"
            onClick={() => onStopGpu(readyGpu.id)}
            className="flex items-center gap-1 rounded-lg border border-amber-500/50 bg-amber-500/15 px-2.5 py-1 text-[11px] font-semibold text-amber-200 hover:bg-amber-500/25"
            title="Xóa RAM-Disk và tạm dừng GPU để dừng tính phí"
          >
            <Pause className="h-3 w-3" />
            <span>Tạm dừng GPU</span>
          </button>
        )}
      </div>
    </div>
  );
}
