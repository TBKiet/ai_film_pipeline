"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  useEdgesState,
  useNodesState,
  type Connection,
  type Edge,
} from "@xyflow/react";
import { LayoutGrid, Loader2, Play, Plus, Save, Sparkles } from "lucide-react";
import { useStudioStore } from "@/store/useStudioStore";
import {
  PORT_HEX_FALLBACK,
  StudioNodeCard,
  type StudioFlowNode,
} from "@/components/graph/StudioNodeCard";
import { NodeInspectorPanel } from "@/components/graph/NodeInspectorPanel";
import { DirectorChatDrawer } from "@/components/graph/DirectorChatDrawer";
import { WorkflowStepperBar } from "@/components/graph/WorkflowStepperBar";
import type {
  DAGEdge,
  DAGNode,
  GraphTemplateId,
  NodeType,
  PortType,
} from "@/types/studio";

const NODE_TYPES = { studioNode: StudioNodeCard };

export default function GraphStudioPage() {
  const {
    activeEpisode,
    dagCatalog,
    stylePacks,
    themes,
    gpuInstances,
    selectedNodeId,
    runningNodeIds,
    activeEdgeIds,
    runningGraph,
    technicalMode,
    wsLogs,
    selectNode,
    updateLocalGraph,
    persistGraph,
    applyGraphTemplate,
    runNode,
    runAll,
    controlGpu,
  } = useStudioStore();

  const [savingGraph, setSavingGraph] = useState(false);
  const [applyingTemplate, setApplyingTemplate] = useState(false);
  const [inspectorCollapsed, setInspectorCollapsed] = useState(false);
  const [nodes, setNodes, onNodesChange] = useNodesState<StudioFlowNode>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);

  // Đồng bộ từ Zustand store sang React Flow state NHƯNG giữ nguyên measured/handleBounds nội bộ v12
  useEffect(() => {
    if (!activeEpisode || !dagCatalog) {
      setNodes([]);
      setEdges([]);
      return;
    }

    setNodes((prevNodes) => {
      const prevMap = new Map(prevNodes.map((n) => [n.id, n]));
      return activeEpisode.dag_graph_json.nodes.map((node) => {
        const prev = prevMap.get(node.id);
        const connectedInputCounts: Record<string, number> = {};
        for (const e of activeEpisode.dag_graph_json.edges) {
          if (e.target === node.id) {
            connectedInputCounts[e.targetHandle] =
              (connectedInputCounts[e.targetHandle] ?? 0) + 1;
          }
        }
        let stylePackInfo: {
          packNameVi: string;
          versionTag: string;
          status: "TUNING" | "GOLDEN" | "ARCHIVED";
          themeNameVi: string;
        } | null = null;
        if (node.type === "stylepack") {
          const verId = String(
            node.config?.style_pack_version_id ?? activeEpisode.style_pack_version_id
          );
          for (const pack of stylePacks) {
            const ver = pack.versions.find((v) => v.id === verId);
            if (ver) {
              const theme = themes.find((t) => t.id === pack.theme_id);
              stylePackInfo = {
                packNameVi: pack.name_vi,
                versionTag: ver.version_tag,
                status: ver.status,
                themeNameVi: theme?.name_vi ?? "Chủ đề",
              };
              break;
            }
          }
        }
        return {
          ...(prev ?? {}),
          id: node.id,
          type: "studioNode" as const,
          position: node.position,
          selected: node.id === selectedNodeId,
          data: {
            episodeId: activeEpisode.id,
            nodeId: node.id,
            nodeType: node.type,
            labelVi:
              node.label_vi ?? dagCatalog.nodes[node.type]?.label_vi ?? node.type,
            catalogItem: dagCatalog.nodes[node.type],
            nodeConfig: node.config ?? {},
            connectedInputCounts,
            stylePackInfo,
            outputState: activeEpisode.dag_node_outputs_json[node.id],
            isRunningLive: runningNodeIds.includes(node.id),
            technicalMode,
            onRunNode: (id: string) => void runNode(id, false),
            onSelectNode: (id: string) => {
              selectNode(id);
              setInspectorCollapsed(false);
            },
          },
        };
      });
    });

    setEdges(
      activeEpisode.dag_graph_json.edges.map((edge) => {
        const hex = PORT_HEX_FALLBACK[edge.portType] ?? "#94a3b8";
        const isActive = activeEdgeIds.includes(edge.id);
        return {
          id: edge.id,
          source: edge.source,
          sourceHandle: edge.sourceHandle,
          target: edge.target,
          targetHandle: edge.targetHandle,
          type: "smoothstep",
          animated: isActive,
          className: isActive ? "wire-running" : undefined,
          markerEnd: {
            type: MarkerType.ArrowClosed,
            color: hex,
            width: 18,
            height: 18,
          },
          style: {
            stroke: hex,
            strokeWidth: isActive ? 3.2 : 2.5,
          },
        };
      })
    );
  }, [
    activeEpisode,
    dagCatalog,
    stylePacks,
    themes,
    selectedNodeId,
    runningNodeIds,
    activeEdgeIds,
    technicalMode,
    runNode,
    selectNode,
    setNodes,
    setEdges,
  ]);

  // Chỉ ghi vị trí node ngược về store khi kết thúc kéo thả để không làm mất measured bounds
  const handleNodeDragStop = useCallback(
    (_event: MouseEvent | TouchEvent, draggedNode: StudioFlowNode) => {
      if (!activeEpisode) return;
      const nextNodes: DAGNode[] = activeEpisode.dag_graph_json.nodes.map((n) =>
        n.id === draggedNode.id
          ? {
              ...n,
              position: {
                x: Math.round(draggedNode.position.x),
                y: Math.round(draggedNode.position.y),
              },
            }
          : n
      );
      updateLocalGraph({
        ...activeEpisode.dag_graph_json,
        nodes: nextNodes,
      });
    },
    [activeEpisode, updateLocalGraph]
  );

  const handleEdgesDelete = useCallback(
    (deletedEdges: Edge[]) => {
      if (!activeEpisode || deletedEdges.length === 0) return;
      const removedIds = new Set(deletedEdges.map((e) => e.id));
      const nextGraph = {
        ...activeEpisode.dag_graph_json,
        edges: activeEpisode.dag_graph_json.edges.filter(
          (e) => !removedIds.has(e.id)
        ),
      };
      updateLocalGraph(nextGraph);
      void persistGraph(nextGraph);
    },
    [activeEpisode, updateLocalGraph, persistGraph]
  );

  const isValidConnection = useCallback(
    (connection: Connection | Edge): boolean => {
      if (!activeEpisode || !dagCatalog) return false;
      if (!connection.source || !connection.target) return false;
      if (connection.source === connection.target) return false;

      const srcNode = activeEpisode.dag_graph_json.nodes.find(
        (n) => n.id === connection.source
      );
      const dstNode = activeEpisode.dag_graph_json.nodes.find(
        (n) => n.id === connection.target
      );
      if (!srcNode || !dstNode) return false;

      const outPort = dagCatalog.nodes[srcNode.type].outputs.find(
        (p) => p.handle === connection.sourceHandle
      );
      const inPort = dagCatalog.nodes[dstNode.type].inputs.find(
        (p) => p.handle === connection.targetHandle
      );
      if (!outPort || !inPort) return false;
      if (outPort.port_type !== inPort.port_type) return false;
      if (
        inPort.accepted_data_kinds &&
        inPort.accepted_data_kinds.length > 0 &&
        outPort.data_kind &&
        !inPort.accepted_data_kinds.includes(outPort.data_kind)
      ) {
        return false;
      }

      // Chặn nối dây thứ 2 vào cổng đơn (!allow_multiple)
      if (!inPort.allow_multiple) {
        const alreadyConnected = activeEpisode.dag_graph_json.edges.some(
          (e) =>
            e.target === connection.target &&
            e.targetHandle === connection.targetHandle
        );
        if (alreadyConnected) return false;
      }

      // Chặn tạo chu trình (cycle) ngay khi kéo dây
      const adj = new Map<string, string[]>();
      for (const e of activeEpisode.dag_graph_json.edges) {
        const list = adj.get(e.source) ?? [];
        list.push(e.target);
        adj.set(e.source, list);
      }
      const stack = [connection.target];
      const visited = new Set<string>();
      while (stack.length > 0) {
        const curr = stack.pop()!;
        if (curr === connection.source) return false;
        if (visited.has(curr)) continue;
        visited.add(curr);
        for (const nxt of adj.get(curr) ?? []) {
          if (!visited.has(nxt)) stack.push(nxt);
        }
      }

      return true;
    },
    [activeEpisode, dagCatalog]
  );

  const onConnect = useCallback(
    (connection: Connection) => {
      if (!activeEpisode || !dagCatalog) return;
      if (!isValidConnection(connection)) return;
      const srcNode = activeEpisode.dag_graph_json.nodes.find(
        (n) => n.id === connection.source
      );
      const outPort = srcNode
        ? dagCatalog.nodes[srcNode.type].outputs.find(
            (p) => p.handle === connection.sourceHandle
          )
        : undefined;
      if (!outPort) return;

      const duplicate = activeEpisode.dag_graph_json.edges.some(
        (e) =>
          e.source === connection.source &&
          e.sourceHandle === connection.sourceHandle &&
          e.target === connection.target &&
          e.targetHandle === connection.targetHandle
      );
      if (duplicate) return;

      const edgeId = `e_${Date.now()}_${Math.floor(Math.random() * 1000)}`;
      const newEdge: DAGEdge = {
        id: edgeId,
        source: connection.source,
        sourceHandle: connection.sourceHandle ?? "",
        target: connection.target,
        targetHandle: connection.targetHandle ?? "",
        portType: outPort.port_type,
      };

      const nextGraph = {
        ...activeEpisode.dag_graph_json,
        edges: [...activeEpisode.dag_graph_json.edges, newEdge],
      };
      updateLocalGraph(nextGraph);
      void persistGraph(nextGraph);
    },
    [activeEpisode, dagCatalog, isValidConnection, updateLocalGraph, persistGraph]
  );

  const handleAddNode = (nodeType: NodeType) => {
    if (!activeEpisode || !dagCatalog) return;
    const item = dagCatalog.nodes[nodeType];
    const count = activeEpisode.dag_graph_json.nodes.length;
    const newNode: DAGNode = {
      id: `node_${nodeType}_${Date.now().toString().slice(-4)}`,
      type: nodeType,
      label_vi: item.label_vi,
      position: { x: 180 + (count % 4) * 90, y: 120 + (count % 3) * 110 },
      config: {},
    };
    const nextGraph = {
      ...activeEpisode.dag_graph_json,
      nodes: [...activeEpisode.dag_graph_json.nodes, newNode],
    };
    updateLocalGraph(nextGraph);
    selectNode(newNode.id);
    void persistGraph(nextGraph);
  };

  const handleDeleteNode = (nodeId: string) => {
    if (!activeEpisode) return;
    const nextGraph = {
      nodes: activeEpisode.dag_graph_json.nodes.filter((n) => n.id !== nodeId),
      edges: activeEpisode.dag_graph_json.edges.filter(
        (e) => e.source !== nodeId && e.target !== nodeId
      ),
    };
    updateLocalGraph(nextGraph);
    selectNode(nextGraph.nodes[0]?.id ?? null);
    void persistGraph(nextGraph);
  };

  const handleSaveGraph = async () => {
    setSavingGraph(true);
    await persistGraph();
    setSavingGraph(false);
  };

  const handleAutoLayout = async () => {
    if (!activeEpisode) return;
    const rawNodes = activeEpisode.dag_graph_json.nodes;
    const rawEdges = activeEpisode.dag_graph_json.edges;
    const inDeg = new Map<string, number>();
    const children = new Map<string, string[]>();
    for (const n of rawNodes) {
      inDeg.set(n.id, 0);
      children.set(n.id, []);
    }
    for (const e of rawEdges) {
      if (inDeg.has(e.target) && children.has(e.source)) {
        inDeg.set(e.target, (inDeg.get(e.target) ?? 0) + 1);
        children.get(e.source)!.push(e.target);
      }
    }
    const level = new Map<string, number>();
    const queue = rawNodes
      .filter((n) => (inDeg.get(n.id) ?? 0) === 0)
      .map((n) => n.id);
    for (const id of queue) level.set(id, 0);
    while (queue.length > 0) {
      const curr = queue.shift()!;
      const currLvl = level.get(curr) ?? 0;
      for (const nxt of children.get(curr) ?? []) {
        level.set(nxt, Math.max(level.get(nxt) ?? 0, currLvl + 1));
        const nextDeg = (inDeg.get(nxt) ?? 1) - 1;
        inDeg.set(nxt, nextDeg);
        if (nextDeg === 0) queue.push(nxt);
      }
    }
    const buckets = new Map<number, DAGNode[]>();
    for (const n of rawNodes) {
      const col = level.get(n.id) ?? 0;
      const list = buckets.get(col) ?? [];
      list.push(n);
      buckets.set(col, list);
    }
    const laidOutNodes = rawNodes.map((n) => {
      const col = level.get(n.id) ?? 0;
      const colItems = buckets.get(col) ?? [n];
      const row = colItems.findIndex((x) => x.id === n.id);
      return {
        ...n,
        position: { x: 40 + col * 440, y: 40 + row * 320 },
      };
    });
    const nextGraph = { ...activeEpisode.dag_graph_json, nodes: laidOutNodes };
    updateLocalGraph(nextGraph);
    await persistGraph(nextGraph);
  };

  const handleApplyTemplate = async (templateId: GraphTemplateId) => {
    if (!activeEpisode) return;
    setApplyingTemplate(true);
    await applyGraphTemplate(templateId);
    setApplyingTemplate(false);
  };

  const groupedCatalog = dagCatalog
    ? Object.values(dagCatalog.nodes).reduce<
        Record<string, Array<(typeof dagCatalog.nodes)[NodeType]>>
      >((acc, item) => {
        const key = item.category_vi || "Khác";
        if (!acc[key]) acc[key] = [];
        acc[key].push(item);
        return acc;
      }, {})
    : {};

  const currentTemplateGuess: GraphTemplateId = activeEpisode
    ? activeEpisode.dag_graph_json.nodes.some((n) => n.type === "lip_sync")
      ? "lipsync_12"
      : activeEpisode.dag_graph_json.nodes.some((n) => n.type === "shot_qa")
      ? "cinematic_11"
      : "fast_8"
    : "cinematic_11";

  const portLegendEntries = dagCatalog
    ? (Object.entries(dagCatalog.port_types) as Array<
        [PortType, { hex: string; label_vi: string }]
      >)
    : [];

  return (
    <div className="flex h-[calc(100vh-116px)] min-h-[600px] flex-col">
      {activeEpisode && (
        <WorkflowStepperBar
          episode={activeEpisode}
          gpuInstances={gpuInstances}
          runningGraph={runningGraph}
          onFocusNode={(nodeId) => {
            selectNode(nodeId);
            setInspectorCollapsed(false);
          }}
          onRunNode={(nodeId) => void runNode(nodeId, false)}
          onRunToGate1={() => void runAll(false, "P1_IMAGE")}
          onStopGpu={(instId) => void controlGpu(instId, "stop")}
        />
      )}

      <div
        className={`grid min-h-0 flex-1 grid-cols-1 transition-all ${
          inspectorCollapsed
            ? "lg:grid-cols-[248px_1fr_48px]"
            : "lg:grid-cols-[248px_1fr_420px]"
        }`}
      >
        {/* Cột trái: Kho Khối Sáng Tạo gom theo nhóm & Chú thích 5 màu cổng */}
        <aside className="flex flex-col overflow-hidden border-r border-[#202936] bg-[#10141a]">
          <div className="border-b border-[#202936] px-3.5 py-3">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[#e5a04b]">
              Kho Khối Sáng Tạo
            </h2>
            <p className="mt-0.5 text-[11px] text-[#8d9cb0]">
              Bấm để thêm khối mới vào Bảng Luồng
            </p>
          </div>

          <div className="flex-1 space-y-3 overflow-y-auto p-3">
            {Object.entries(groupedCatalog).map(([category, items]) => (
              <div key={category} className="space-y-1.5">
                <div className="px-1 text-[10px] font-bold uppercase tracking-wider text-[#7f8ea3]">
                  {category}
                </div>
                {items.map((item) => (
                  <button
                    key={item.node_type}
                    type="button"
                    disabled={!activeEpisode}
                    onClick={() => handleAddNode(item.node_type)}
                    className="flex w-full items-center justify-between gap-2 rounded-lg border border-[#222c3b] bg-[#141922] px-2.5 py-2 text-left text-xs text-[#dce4f0] transition hover:border-[#e5a04b]/55 hover:bg-[#1a2230] disabled:opacity-45"
                  >
                    <span className="truncate font-medium">{item.label_vi}</span>
                    <Plus className="h-3.5 w-3.5 shrink-0 text-[#e5a04b]" />
                  </button>
                ))}
              </div>
            ))}
          </div>

        {/* Chú thích 5 màu cổng định kiểu */}
        <div className="border-t border-[#202936] bg-[#0e1217] p-3">
          <div className="mb-2 text-[11px] font-semibold text-[#93a0b4]">
            5 Cổng Định Kiểu Màu
          </div>
          <div className="space-y-1.5 text-[11px]">
            {portLegendEntries.map(([key, info]) => (
              <div key={key} className="flex items-center gap-2 text-[#cbd5e1]">
                <span
                  className="h-2.5 w-2.5 shrink-0 rounded-full"
                  style={{ background: info.hex }}
                />
                <span className="truncate">{info.label_vi}</span>
              </div>
            ))}
          </div>
        </div>
      </aside>

      {/* Canvas chính giữa: @xyflow/react */}
      <section className="relative flex h-full min-h-[580px] flex-col bg-[#0b0d10]">
        {/* Thanh công cụ nổi trên Canvas */}
        <div className="pointer-events-none absolute top-3 right-3 left-3 z-20 flex flex-wrap items-center justify-between gap-2">
          <div className="pointer-events-auto flex items-center gap-2 rounded-xl border border-[#252e3b] bg-[#12161c]/90 px-3 py-1.5 text-xs backdrop-blur">
            <span className="font-semibold text-[#eceef2]">
              {activeEpisode?.title_vi ?? "Chưa chọn tập phim"}
            </span>
            {activeEpisode && (
              <>
                <span className="h-3.5 w-px bg-[#283241]" />
                <span className="font-mono-tech text-[11px] text-emerald-300">
                  GPU: ${activeEpisode.total_gpu_cost_usd.toFixed(4)}
                </span>
                <span className="font-mono-tech text-[11px] text-violet-300">
                  LLM: ${activeEpisode.total_llm_cost_usd.toFixed(4)}
                </span>
                <span className="hidden sm:inline font-mono-tech text-[11px] text-[#8d9cb0]">
                  · {edges.length} dây nối
                </span>
              </>
            )}
          </div>

          <div className="pointer-events-auto flex flex-wrap items-center gap-2">
            {activeEpisode && (
              <label className="flex items-center gap-1.5 rounded-lg border border-[#2f3b4d] bg-[#141922]/95 px-2.5 py-1 text-xs text-[#cbd5e1] backdrop-blur">
                <Sparkles className="h-3.5 w-3.5 text-[#e5a04b]" />
                <select
                  disabled={applyingTemplate || runningGraph}
                  value={currentTemplateGuess}
                  onChange={(e) =>
                    void handleApplyTemplate(e.target.value as GraphTemplateId)
                  }
                  className="bg-transparent text-xs font-medium text-[#eceef2] focus:outline-none disabled:opacity-50"
                  title="Đổi mẫu luồng (giữ nguyên kịch bản, gói phong cách & ảnh mẫu)"
                >
                  <option value="cinematic_11" className="bg-[#141922]">
                    Mẫu: Điện ảnh V7 (11 khối)
                  </option>
                  <option value="lipsync_12" className="bg-[#141922]">
                    Mẫu: Thoại Lip-Sync V7 (12 khối)
                  </option>
                  <option value="fast_8" className="bg-[#141922]">
                    Mẫu: Nhanh (8 khối)
                  </option>
                </select>
              </label>
            )}

            <button
              type="button"
              disabled={!activeEpisode}
              onClick={() => void handleAutoLayout()}
              className="flex items-center gap-1.5 rounded-lg border border-[#2f3b4d] bg-[#141922]/95 px-2.5 py-1.5 text-xs font-medium text-[#cbd5e1] backdrop-blur transition hover:border-[#e5a04b]/60 hover:text-[#e5a04b] disabled:opacity-50"
              title="Tự động căn chỉnh lại vị trí các khối không chồng nhau"
            >
              <LayoutGrid className="h-3.5 w-3.5" />
              <span className="hidden md:inline">Sắp xếp gọn</span>
            </button>

            <button
              type="button"
              disabled={!activeEpisode || savingGraph}
              onClick={() => void handleSaveGraph()}
              className="flex items-center gap-1.5 rounded-lg border border-[#2f3b4d] bg-[#141922]/95 px-3 py-1.5 text-xs font-medium text-[#eceef2] backdrop-blur transition hover:border-[#e5a04b]/60 hover:text-[#e5a04b] disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" />
              <span>{savingGraph ? "Đang lưu..." : "Lưu Đồ Thị"}</span>
            </button>

            <button
              type="button"
              disabled={!activeEpisode || runningGraph}
              onClick={() => void runAll(false, "P1_IMAGE")}
              className="flex items-center gap-1.5 rounded-lg border border-sky-500/45 bg-sky-500/15 px-3 py-1.5 text-xs font-medium text-sky-200 backdrop-blur transition hover:bg-sky-500/25 disabled:opacity-50"
              title="Chạy tới hết bước tạo ảnh để duyệt ở Cổng 1 trước khi quay video"
            >
              <Play className="h-3.5 w-3.5" />
              <span>Chạy tới Cổng 1</span>
            </button>

            <button
              type="button"
              disabled={!activeEpisode || runningGraph}
              onClick={() => void runAll(false)}
              className="flex items-center gap-1.5 rounded-lg bg-[#e5a04b] px-3.5 py-1.5 text-xs font-semibold text-[#0b0d10] shadow transition hover:bg-[#f0b15f] disabled:opacity-50"
            >
              {runningGraph ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5 fill-current" />
              )}
              <span>{runningGraph ? "Đang thực thi..." : "Chạy Toàn Bộ Luồng"}</span>
            </button>
          </div>
        </div>

        {/* Vùng React Flow */}
        <div className="h-full w-full flex-1">
          {!activeEpisode ? (
            <div className="flex h-full items-center justify-center p-8 text-center text-sm text-[#8d9cb0]">
              Chưa có tập phim nào được chọn. Hãy vào tab{" "}
              <strong className="mx-1 text-[#eceef2]">2. Kịch Bản &amp; Form Động</strong>{" "}
              để tạo tập mới hoặc kiểm tra kết nối Backend FastAPI.
            </div>
          ) : (
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={NODE_TYPES}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onNodeDragStop={handleNodeDragStop}
              onEdgesDelete={handleEdgesDelete}
              onConnect={onConnect}
              isValidConnection={isValidConnection}
              onNodeClick={(_, node) => selectNode(node.id)}
              onPaneClick={() => selectNode(null)}
              defaultEdgeOptions={{
                type: "smoothstep",
                style: { strokeWidth: 2.5 },
              }}
              fitView
              fitViewOptions={{ padding: 0.16 }}
              proOptions={{ hideAttribution: true }}
            >
              <Background
                variant={BackgroundVariant.Dots}
                gap={22}
                size={1.2}
                color="#232d3b"
              />
              <Controls position="bottom-left" />
              <MiniMap
                position="bottom-right"
                nodeColor="#2b374a"
                maskColor="rgba(11, 13, 16, 0.72)"
              />
            </ReactFlow>
          )}
        </div>

        {/* Log tiến độ WebSocket & Nút Trợ lý Đạo diễn AI */}
        <div className="pointer-events-none absolute right-4 bottom-4 left-14 z-20 flex items-end justify-between gap-4">
          {wsLogs.length > 0 ? (
            <div className="pointer-events-auto max-w-md rounded-lg border border-[#222c3b] bg-[#10141a]/90 px-3 py-1.5 text-[11px] text-[#9fb0c7] backdrop-blur">
              {wsLogs[wsLogs.length - 1]}
            </div>
          ) : (
            <div />
          )}
          <div className="pointer-events-auto">
            <DirectorChatDrawer />
          </div>
        </div>
      </section>

      {/* Cột phải: Inspector 3 tầng Input -> Config -> Output */}
      <NodeInspectorPanel
        onDeleteNode={handleDeleteNode}
        collapsed={inspectorCollapsed}
        onToggleCollapse={() => setInspectorCollapsed((v) => !v)}
      />
      </div>
    </div>
  );
}
