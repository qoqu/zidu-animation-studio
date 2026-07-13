"use client";
import { useEffect, useState, useRef, useCallback, useMemo } from "react";
import { useParams, useRouter } from "next/navigation";
import { Projects, Nodes, Connections, Assets, Generate, WorkflowTemplates, UserWorkflowTemplates, NODE_META, Providers, type Project, type CanvasNode, type NodeType, type Connection, type ConnectionType, type Asset, type AssetState, type Size, type WorkflowTemplate, type ProviderInfo } from "@/lib/api";
import { AI_PRESETS } from "@/lib/presets";
import NodeActions from "@/components/NodeActions";
import TaskPanel from "@/components/TaskPanel";
import ModelSettingsModal from "@/components/ModelSettingsModal";

  type Drag =
    | { kind: "node"; nodeId: string; nodeIds: string[]; startX: number; startY: number; nodeX0: number; nodeY0: number; startPositions: Record<string, { x: number; y: number }> }
    | { kind: "pan"; startX: number; startY: number; panX0: number; panY0: number }
    | { kind: "wire"; fromNodeId: string; fromPort: "in" | "out"; startX: number; startY: number }
    | { kind: "resize"; nodeId: string; startX: number; startY: number; size0: Size }
    | null;

type PendingWire = { fromNodeId: string; toNodeId: string; toPort: "in" | "out" } | null;
type Clipboard = { node: CanvasNode; offset: { x: number; y: number } } | null;
type HistoryEntry = { undo: () => Promise<void> | void; redo: () => Promise<void> | void; label: string; ts: number };

const CONNECTION_COLORS: Record<ConnectionType, string> = {
  data_flow: "#3b82f6",
  control_flow: "#10b981",
  dependency: "#737373",
};

const STATE_COLORS: Record<AssetState, string> = {
  draft: "#737373",
  needs_user_review: "#f59e0b",
  approved: "#10b981",
  rejected: "#ef4444",
  deprecated: "#525252",
};

const STATE_LABELS: Record<AssetState, string> = {
  draft: "草稿",
  needs_user_review: "待审核",
  approved: "已通过",
  rejected: "已驳回",
  deprecated: "已弃用",
};

export default function CanvasPage() {
  const router = useRouter();
  const params = useParams();
  const projectId = params.id as string;

  const [project, setProject] = useState<Project | null>(null);
  const [nodes, setNodes] = useState<CanvasNode[]>([]);
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [connections, setConnections] = useState<Connection[]>([]);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [viewport, setViewport] = useState({ x: 0, y: 0, scale: 1 });
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [pendingWire, setPendingWire] = useState<PendingWire>(null);
  const [error, setError] = useState<string>("");
  const [loading, setLoading] = useState(true);
  // P0-AI-1: AI 一键生成面板显示开关
  const [showActions, setShowActions] = useState(false);
  // 全局模型设置面板 (跟小狐狸画布一致)
  const [showModelSettings, setShowModelSettings] = useState(false);
  // V4 预设工作流弹窗
  const [showPresetModal, setShowPresetModal] = useState(false);
  const [templates, setTemplates] = useState<WorkflowTemplate[]>([]);
  const [selectedTemplate, setSelectedTemplate] = useState<string>("");
  const [presetSourceText, setPresetSourceText] = useState("");
  // 2026-07-13 P1-MultiEpisode: 全流程工作流一次铺 N 集横排 (V4 模板)
  // 1 = 原行为, 2-10 常见, 80 = SOP 上限 (后端 hard cap)
  const [episodeCount, setEpisodeCount] = useState(1);
  // 2026-07-06 P0-AI-ImportNovel: 全流程工作流弹窗的 .md/.txt 本地导入
  // - presetFileInputRef: 隐藏的 <input type="file"> 引用
  // - presetImportedFileName: 成功导入后显示文件名(用户改 textarea 时清空)
  // - presetImportWarning: 大文件警告(>1MB 但仍读)
  // - presetImportError: 后缀错/读失败
  const presetFileInputRef = useRef<HTMLInputElement | null>(null);
  const [presetImportedFileName, setPresetImportedFileName] = useState<string>("");
  const [presetImportWarning, setPresetImportWarning] = useState<string>("");
  const [presetImportError, setPresetImportError] = useState<string>("");
  const [presetLoading, setPresetLoading] = useState(false);
  // 多选：selectedNodeIds 集合
  const [selectedNodeIds, setSelectedNodeIds] = useState<Set<string>>(new Set());
  // 撤销重做 stack（按 action 时间倒序，最近的 action 在尾）
  const undoStack = useRef<HistoryEntry[]>([]);
  const redoStack = useRef<HistoryEntry[]>([]);

  // 2026-07-06 P0-AI-ImportNovel: 全流程工作流弹窗的 .md/.txt 本地导入 handler
  // 跟 NodeActions.tsx 里 script 节点的导入逻辑完全一致(只接 .md/.txt,>1MB
  // 警告,失败报错,后缀白名单),两份代码独立但行为统一
  function onPresetImportFile(e: React.ChangeEvent<HTMLInputElement>) {
    setPresetImportError("");
    setPresetImportWarning("");
    const file = e.target.files?.[0];
    if (!file) return;
    const lower = file.name.toLowerCase();
    if (!lower.endsWith(".md") && !lower.endsWith(".txt")) {
      setPresetImportError(`❌ 不支持的文件类型: ${file.name} — 仅接受 .md / .txt`);
      e.target.value = "";
      return;
    }
    const reader = new FileReader();
    reader.onload = (ev) => {
      const text = String(ev.target?.result || "");
      setPresetSourceText(text);
      setPresetImportedFileName(file.name);
      if (file.size > 1024 * 1024) {
        const mb = (file.size / 1024 / 1024).toFixed(2);
        setPresetImportWarning(`⚠️ 文件较大 (${mb} MB),生成可能较慢,可考虑分章节导入`);
      }
    };
    reader.onerror = () => {
      setPresetImportError(`❌ 读取失败: ${file.name}`);
    };
    reader.readAsText(file, "utf-8");
    e.target.value = "";
  }

  // 记录 action（每次修改节点/连线后调用，传入 undo 和 redo 函数）
  const pushHistory = (undo: () => Promise<void> | void, redo: () => Promise<void> | void, label: string) => {
    undoStack.current.push({ undo, redo, label, ts: Date.now() });
    redoStack.current = []; // 新 action 清空 redo stack
  };
  const undo = useCallback(async () => {
    const e = undoStack.current.pop();
    if (!e) return;
    await e.undo();
    redoStack.current.push(e);
  }, []);
  const redo = useCallback(async () => {
    const e = redoStack.current.pop();
    if (!e) return;
    await e.redo();
    undoStack.current.push(e);
  }, []);
  const [clipboard, setClipboard] = useState<Clipboard>(null);
  // P1-UX-8: 画布右键菜单 — 空白处/节点上
  const [contextMenu, setContextMenu] = useState<{x: number; y: number; kind: "canvas" | "node"; nodeId?: string} | null>(null);
  // 2026-07-08 P1-UX-LLM-NodePanel: per-node LLM 选择,搬到节点详情面板
  // - providers: GET /api/v1/providers 拉的列表
  // - nodeModelKey: 当前 selectedNode 的 model_key(从 metadata 读)
  // - nodeModelKeyLoadedRef: 防止节点切换时把已保存的值被 first-match 覆盖
  // - VENDOR_LABEL 与 NodeActions.tsx 同步(中英 vendor 标签)
  // - filteredNodeProviders: 按 selectedNode.type 过滤(像/视/文)
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [nodeModelKey, setNodeModelKey] = useState<string>("");
  const nodeModelKeyLoadedRef = useRef(false);
  const VENDOR_LABEL: Record<string, string> = {
    dashscope: "阿里 DashScope",
    openai: "OpenAI 兼容",
    mock: "Mock 测试",
    volces: "火山豆包直连",
    agnes: "Agnes",
    ai666: "AI X平台",
    custom: "自定义",
  };
  const NODE_PROVIDER_CAP: Record<NodeType, "image" | "video" | "llm"> = {
    image: "image",
    character: "image",
    scene: "image",
    prop: "image",
    storyboard: "image",
    video: "video",
    concatenate: "video",
    post: "video",         // 后期节点(对应 video provider)
    empty: "llm",          // 空节点占位(走 LLM,不会真调,占位而已)
    script: "llm",
    episode_plan: "llm",
    style_baseline: "llm",
    subtitles: "llm",
  };
  // P1-UX-LLM-NodePanel 修: filteredNodeProviders 不在这里算 (用了未声明的
  // selectedNode 会 TS2448),挪到 aside 渲染时 inline filter,见下 currentProviders。
  void providers; // providers 仍在此处声明 (state 来自上方),aside 渲染时会用上

  // 2026-07-09 P1-UX-LLM-CustomConfig: 自定义 LLM 输入
  // - isCustomLLM: nodeModelKey 是否 custom:llm: 前缀(已保存的自定义配置)
  // - customLLMOpen: 是否展开自定义输入区
  // - customApiUrl/Key/Model: 3 字段输入
  // - customLLMErr: 错误提示
  const isCustomLLM = nodeModelKey.startsWith("custom:llm:");
  const [customLLMOpen, setCustomLLMOpen] = useState(false);
  const [customApiUrl, setCustomApiUrl] = useState("");
  const [customApiKey, setCustomApiKey] = useState("");
  const [customModel, setCustomModel] = useState("");
  const [customLLMErr, setCustomLLMErr] = useState("");
  // 2026-07-10 P1-UX-ModelSettings-apikey: preset 选完展开 inline apiKey 输入区
  // url/model 已从 AI_PRESETS 自动写入 metadata, 用户只需要填 api_key
  const [customApiKeyInputOpen, setCustomApiKeyInputOpen] = useState(false);
  const [nodeApiKey, setNodeApiKey] = useState("");
  const nodeApiKeyLoadedRef = useRef(false);
  // 2026-07-10 P1-UX-ModelSettings-merge: React 自写 LLM dropdown
  // 原生 select 不能折叠 ai666 35 个, 改用 React 控制下拉框 + 3 section 折叠
  const [llmDropdownOpen, setLlmDropdownOpen] = useState(false);
  const [ai666Expanded, setAi666Expanded] = useState(false);

  const svgRef = useRef<SVGSVGElement>(null);
  const dragRef = useRef<Drag>(null);
  // P1-性能:节点 DOM 引用 Map,拖动期直接改 transform attribute,绕开 React state 重渲染
  const nodeRefs = useRef<Map<string, SVGGElement>>(new Map());
  // 拖动期是否在 react-state-bypass 模式
  const dragBypassRef = useRef(false);
  const lastDragPosRef = useRef<Record<string, { x: number; y: number }>>({});
  const [wireMouseWorld, setWireMouseWorld] = useState<{ x: number; y: number } | null>(null);

  const load = useCallback(async () => {
    try {
      setLoading(true);
      const [p, ns, cs, as] = await Promise.all([
        Projects.get(projectId),
        Nodes.list(projectId),
        Connections.list(projectId),
        Assets.list(projectId),
      ]);
      setProject(p);
      setNodes(ns.nodes || []);
      setConnections(cs.connections || []);
      setAssets(as.assets || []);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => { load(); }, [load]);

  // 2026-07-08 P1-UX-LLM-NodePanel: 加载 provider 列表
  // mount 时拉一次,失败仅 console.warn(用户没要求 provider 下拉也能用其它功能)
  useEffect(() => {
    Providers.list()
      .then((r) => setProviders(r.providers || []))
      .catch((e) => console.warn("[Canvas] providers 加载失败:", e));
  }, []);

  // 闪烁修复 1/2：selectedAssets 用 useMemo,避免 assets 变时无条件 filter 重算
  // 【铁律】hook 不能放在早返回之后——必须紧跟 useState/useRef 区
  const selectedNode = nodes.find((n) => n.id === selectedNodeId) || null;

  // P1-UX-LLM-NodePanel 修: 上面那两段 useEffect 挪到这里 (selectedNode 声明之后)
  // 2026-07-08 P1-UX-LLM-NodePanel: 节点切换时从 metadata.model_key 读 nodeModelKey
  // 切到 selectedNode 时,先看 metadata 是否有 model_key 且仍在 providers 列表中
  // - 有:用 metadata 里的
  // - 没有:从 filteredNodeProviders 选 first 匹配当默认(避免初次打开空白)
  // - 切换节点时清空 nodeModelKeyLoadedRef,让"用户改了再写回"逻辑在下一个节点
  //   重新跑(不会把上一个节点的值误写到新节点)
  useEffect(() => {
    if (!selectedNode) {
      setNodeModelKey("");
      nodeModelKeyLoadedRef.current = false;
      return;
    }
    const saved = (selectedNode.metadata as Record<string, unknown> | undefined)?.model_key;
    if (typeof saved === "string" && saved && (providers.some((p) => p.key === saved) || saved.startsWith("preset:") || saved.startsWith("custom:"))) {
      setNodeModelKey(saved);
    } else {
      // first-match: 真实 provider 优先, 否则 preset, 否则空
      const real = providers.filter((p) => p.type === NODE_PROVIDER_CAP[selectedNode.type] || p.type === "llm")[0];
      if (real) {
        setNodeModelKey(real.key);
      } else {
        const cap = NODE_PROVIDER_CAP[selectedNode.type];
        const presetMode = cap === "llm" ? "llm" : cap;
        const preset = AI_PRESETS.find((p) => p.mode === presetMode);
        setNodeModelKey(preset ? `preset:${preset.key}` : "");
      }
    }
    nodeModelKeyLoadedRef.current = true;
  }, [selectedNode?.id, providers]); // 故意 omit filteredNodeProviders 防死循环

  // 2026-07-08 P1-UX-LLM-NodePanel: 用户改下拉 → 500ms debounce → 写回 metadata
  // 写回:PATCH /api/v1/nodes/{id} 同步更新本地 nodes 数组
  // 错误只 console.warn,不弹 alert(写回失败不应阻塞用户改其它节点)
  useEffect(() => {
    if (!selectedNode) return;
    if (!nodeModelKeyLoadedRef.current) return;
    if (!nodeModelKey) return;
    const saved = (selectedNode.metadata as Record<string, unknown> | undefined)?.model_key;
    if (saved === nodeModelKey) return; // 没变,跳过
    const nodeId = selectedNode.id;
    const value = nodeModelKey;
    const t = setTimeout(() => {
      // 2026-07-10 P1-UX-ModelSettings: preset:xxx 形式时, 同步把 AI_PRESETS
      // 里 8 字段 (api_preset/api_url/api_key/model_id/quality/ratio/
      // extra_json/request_mode) 写到 metadata, 后端 generate_handler
      // 入口会把这些字段 merge 到 params 让 params.api_preset 非空
      // 走 custom_http 路径(后端 metadata 8 字段 merge 见
      // backend/internal/api/generate_handler.go runGenerate 入口)
      const meta: Record<string, unknown> = { model_key: value };
      if (value.startsWith("preset:")) {
        const presetKey = value.slice("preset:".length);
        const preset = AI_PRESETS.find((p) => p.key === presetKey);
        if (preset) {
          meta.api_preset = preset.key;
          meta.api_url = preset.apiUrl;
          // api_key 不在这里写, 由 nodeApiKey useEffect 独立管, 避免覆盖用户已填的 key
          meta.model_id = preset.model;
          meta.quality = preset.quality || preset.size || "";
          meta.ratio = preset.ratio || "";
          meta.extra_json = preset.extraJson;
          meta.request_mode = preset.requestMode;
        }
      }
      Nodes.update(nodeId, { metadata: meta as unknown as Record<string, unknown> })
        .then((updated) => {
          setNodes((prev) => prev.map((n) => (n.id === updated.id ? updated : n)));
        })
        .catch((e) => console.warn("[Canvas] model_key 写回失败:", e));
    }, 500);
    return () => clearTimeout(t);
  }, [nodeModelKey, selectedNode?.id]);

  // 2026-07-10 P1-UX-ModelSettings-apikey: 节点切时从 metadata.api_key 重载 + customApiKeyInputOpen
  useEffect(() => {
    if (!selectedNode) {
      nodeApiKeyLoadedRef.current = false;
      return;
    }
    const saved = (selectedNode.metadata as Record<string, unknown> | undefined)?.api_key;
    setNodeApiKey((saved as string) || "");
    nodeApiKeyLoadedRef.current = true;
    setCustomApiKeyInputOpen(nodeModelKey.startsWith("preset:"));
    setLlmDropdownOpen(false);
    setAi666Expanded(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedNode?.id]);

  // 2026-07-10 P1-UX-ModelSettings-apikey: nodeApiKey 改时 500ms debounce 写 metadata.api_key
  useEffect(() => {
    if (!selectedNode) return;
    if (!nodeApiKeyLoadedRef.current) return;
    const saved = (selectedNode.metadata as Record<string, unknown> | undefined)?.api_key;
    if ((saved as string | undefined) === nodeApiKey) return;
    const nodeId = selectedNode.id;
    const value = nodeApiKey;
    const t = setTimeout(() => {
      Nodes.update(nodeId, { metadata: { api_key: value } as unknown as Record<string, unknown> })
        .then((updated) => {
          setNodes((prev) => prev.map((n) => (n.id === updated.id ? updated : n)));
        })
        .catch((e) => console.warn("[Canvas] api_key 写回失败:", e));
    }, 500);
    return () => clearTimeout(t);
  }, [nodeApiKey, selectedNode?.id]);
  const selectedAssets = useMemo(
    () => (selectedNode ? assets.filter((a) => a.node_id === selectedNode.id) : []),
    [assets, selectedNode]
  );
  // 闪烁修复 2/2：assetCount 提到 nodes.map 外面,group 一次算完,避免 41 节点×N 资产 = 41N 次 filter
  const assetCountByNode = useMemo(() => {
    const m = new Map<string, number>();
    for (const a of assets) m.set(a.node_id, (m.get(a.node_id) || 0) + 1);
    return m;
  }, [assets]);

  // 2026-07-08 P1-UX-line-flow: 主路/支路分类计数,用于顶部小标
  const edgeStats = useMemo(() => {
    const FLOW_NODES = new Set(["script", "episode_plan", "style_baseline", "storyboard", "image", "video", "subtitles", "concatenate"]);
    let main = 0, branch = 0;
    for (const c of connections) {
      const f = nodes.find((n) => n.id === c.from_node_id);
      const t = nodes.find((n) => n.id === c.to_node_id);
      if (!f || !t) continue;
      if (FLOW_NODES.has(f.type) && FLOW_NODES.has(t.type)) main++;
      else branch++;
    }
    return { main, branch };
  }, [connections, nodes]);

  // 2026-07-08 P1-UX-line-channel: 分道算法 - 同向出入的线在端点处水平错开
  // 7 根 style_baseline→asset 扇出 + 7 根 asset→storyboard 汇入 必须分道,不然一束
  // entryOffset: 目标端 (to) 顶边 X 偏移,出端 (from) 底边 X 偏移
  // 偏移规则: index 0→0, 1→+10, 2→-10, 3→+20, 4→-20 ... 中心对称
  const edgeOffsetById = useMemo(() => {
    const STEP = 10;
    const groupedByTo = new Map<string, string[]>();
    const groupedByFrom = new Map<string, string[]>();
    for (const c of connections) {
      const ta = groupedByTo.get(c.to_node_id) || [];
      ta.push(c.id);
      groupedByTo.set(c.to_node_id, ta);
      const fa = groupedByFrom.get(c.from_node_id) || [];
      fa.push(c.id);
      groupedByFrom.set(c.from_node_id, fa);
    }
    const result = new Map<string, { entry: number; exit: number }>();
    for (const c of connections) {
      const eList = groupedByTo.get(c.to_node_id) || [];
      const xList = groupedByFrom.get(c.from_node_id) || [];
      const ei = eList.indexOf(c.id);
      const xi = xList.indexOf(c.id);
      const eOff = (ei % 2 === 0 ? 1 : -1) * Math.floor((ei + 1) / 2) * STEP;
      const xOff = (xi % 2 === 0 ? 1 : -1) * Math.floor((xi + 1) / 2) * STEP;
      result.set(c.id, { entry: eOff, exit: xOff });
    }
    return result;
  }, [connections]);

  // 2026-07-07 P1-UX-pan: 把所有节点包围盒居中到 main 可视区
  // - 包围盒用 nodes 自身坐标 + size 算 min/max,留 40px padding
  // - scale 限制 [0.3, 1.2],load 完自动调一次 + 提供手动按钮
  const fitView = useCallback(() => {
    if (nodes.length === 0) return;
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect || rect.width === 0) return;
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const n of nodes) {
      if (n.position.x < minX) minX = n.position.x;
      if (n.position.y < minY) minY = n.position.y;
      if (n.position.x + n.size.width > maxX) maxX = n.position.x + n.size.width;
      if (n.position.y + n.size.height > maxY) maxY = n.position.y + n.size.height;
    }
    const pad = 40;
    const bw = maxX - minX;
    const bh = maxY - minY;
    if (bw <= 0 || bh <= 0) return;
    const scaleX = (rect.width - pad * 2) / bw;
    const scaleY = (rect.height - pad * 2) / bh;
    const scale = Math.max(0.3, Math.min(1.2, Math.min(scaleX, scaleY)));
    const cx = (minX + maxX) / 2;
    const cy = (minY + maxY) / 2;
    setViewport({
      scale,
      x: rect.width / 2 - cx * scale,
      y: rect.height / 2 - cy * scale,
    });
  }, [nodes]);

  // load 完成后等一帧再 fit(svg mount 完才能拿 rect)
  const didFitRef = useRef(false);
  useEffect(() => {
    if (loading) return;
    if (nodes.length === 0) return;
    if (didFitRef.current) return;
    const t = setTimeout(() => { fitView(); didFitRef.current = true; }, 60);
    return () => clearTimeout(t);
  }, [loading, nodes.length, fitView]);

  const toWorld = useCallback((sx: number, sy: number) => {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect) return { x: 0, y: 0 };
    return { x: (sx - rect.left - viewport.x) / viewport.scale, y: (sy - rect.top - viewport.y) / viewport.scale };
  }, [viewport]);

  const onNodeMouseDown = (e: React.MouseEvent, n: CanvasNode) => {
    e.stopPropagation();
    // P1-UX-9: multi-select drag. If the user shift-clicks a
    // second/third node, all selected nodes move together.
    let dragIds: string[];
    if (e.shiftKey) {
      setSelectedNodeIds((prev) => {
        const next = new Set(prev);
        if (next.has(n.id)) next.delete(n.id); else next.add(n.id);
        return next;
      });
      // After toggle, the set is (prev without n.id) or (prev
      // plus n.id). Build the candidate synchronously to know
      // what we will be dragging.
      const candidate = new Set(selectedNodeIds);
      if (candidate.has(n.id)) candidate.delete(n.id); else candidate.add(n.id);
      if (!candidate.has(n.id)) {
        // User just deselected n; treat as single-node drag.
        setSelectedNodeId(n.id);
        setSelectedNodeIds(new Set());
        dragIds = [n.id];
      } else {
        // Also set primary selection to n for the side panel.
        setSelectedNodeId(n.id);
        dragIds = Array.from(candidate);
      }
    } else {
      setSelectedNodeId(n.id);
      setSelectedNodeIds(new Set());
      dragIds = [n.id];
    }
    // Snapshot initial positions for all nodes in the drag set
    // so onMouseMove can apply the same delta to each.
    const startPositions: Record<string, { x: number; y: number }> = {};
    for (const id of dragIds) {
      const target = id === n.id ? n : nodes.find((x) => x.id === id);
      if (target) startPositions[id] = { x: target.position.x, y: target.position.y };
    }
    dragRef.current = { kind: "node", nodeId: n.id, nodeIds: dragIds, startX: e.clientX, startY: e.clientY, nodeX0: n.position.x, nodeY0: n.position.y, startPositions };
  };

  const onPortMouseDown = (e: React.MouseEvent, nodeId: string, port: "in" | "out") => {
    e.stopPropagation();
    const w = toWorld(e.clientX, e.clientY);
    dragRef.current = { kind: "wire", fromNodeId: nodeId, fromPort: port, startX: w.x, startY: w.y };
  };

  // resize 柄拖动起点
  const onResizeHandleMouseDown = (e: React.MouseEvent, n: CanvasNode) => {
    e.stopPropagation();
    setSelectedNodeId(n.id);
    dragRef.current = { kind: "resize", nodeId: n.id, startX: e.clientX, startY: e.clientY, size0: { ...n.size } };
  };

  const onCanvasMouseDown = (e: React.MouseEvent) => {
    // 2026-07-07 P1-UX-pan: 节点铺满后 SVG 没有空白可点,改用 closest 检测节点
    // 点中节点/handle/resize 跳过,其他(连线/网格/连接点)都允许 pan
    const t = e.target as Element | null;
    if (t && t.closest && t.closest('[data-canvas-node]')) return;
    if (t && t.closest && t.closest('[data-canvas-port],[data-canvas-resize]')) return;
    setSelectedNodeId(null);
    setSelectedNodeIds(new Set());
    setPendingWire(null);
    dragRef.current = { kind: "pan", startX: e.clientX, startY: e.clientY, panX0: viewport.x, panY0: viewport.y };
  };

  const onMouseMove = (e: React.MouseEvent) => {
    const d = dragRef.current;
    if (!d) return;
    if (d.kind === "node") {
      const dx = (e.clientX - d.startX) / viewport.scale;
      const dy = (e.clientY - d.startY) / viewport.scale;
      // P1-性能:拖动期直接改 SVG <g> 的 transform attribute,完全绕开 React state,
      // 否则 41 节点 setNodes 会触发 41 节点重渲染 → 1017ms forced reflow
      dragBypassRef.current = true;
      const last = lastDragPosRef.current;
      for (const id of d.nodeIds) {
        const sp = d.startPositions[id];
        if (!sp) continue;
        const g = nodeRefs.current.get(id);
        if (g) g.setAttribute("transform", `translate(${sp.x + dx} ${sp.y + dy})`);
        last[id] = { x: sp.x + dx, y: sp.y + dy };
      }
    } else if (d.kind === "pan") {
      setViewport((v) => ({ ...v, x: d.panX0 + (e.clientX - d.startX), y: d.panY0 + (e.clientY - d.startY) }));
    } else if (d.kind === "wire") {
      const w = toWorld(e.clientX, e.clientY);
      setWireMouseWorld(w);
    } else if (d.kind === "resize") {
      const dx = (e.clientX - d.startX) / viewport.scale;
      const dy = (e.clientY - d.startY) / viewport.scale;
      const newW = Math.max(100, d.size0.width + dx);
      const newH = Math.max(60, d.size0.height + dy);
      setNodes((prev) => prev.map((n) => n.id === d.nodeId ? { ...n, size: { width: newW, height: newH } } : n));
    }
  };

  const onMouseUp = async (e: React.MouseEvent) => {
    const d = dragRef.current;
    dragRef.current = null;
    if (!d) return;

    if (d.kind === "node") {
      // P1-UX-9: persist every dragged node's new position,
      // not just the primary one. Fire-and-forget; failures
      // are logged but don't break the drag UX.
      const dx = (e.clientX - d.startX) / viewport.scale;
      const dy = (e.clientY - d.startY) / viewport.scale;
      const last = lastDragPosRef.current;
      // P1-性能:拖动期间没调 setNodes,这里 commit 一次性同步 React state
      // 否则画布看起来动了但 state 没动,下次 render 节点会跳回
      setNodes((prev) => prev.map((n) => {
        const np = last[n.id];
        if (!np) return n;
        return { ...n, position: { x: np.x, y: np.y } };
      }));
      dragBypassRef.current = false;
      for (const id of d.nodeIds) {
        const sp = d.startPositions[id];
        if (!sp) continue;
        const np = last[id] || { x: sp.x + dx, y: sp.y + dy };
        try { await Nodes.update(id, { position: { x: np.x, y: np.y } }); } catch {}
      }
      lastDragPosRef.current = {};
    } else if (d.kind === "wire") {
      const w = toWorld(e.clientX, e.clientY);
      const target = findNearestPort(w, d.fromNodeId, d.fromPort);
      if (target) setPendingWire({ fromNodeId: d.fromNodeId, toNodeId: target.nodeId, toPort: target.port });
      setWireMouseWorld(null);
    } else if (d.kind === "resize") {
      const n = nodes.find((x) => x.id === d.nodeId);
      if (n) try { await Nodes.update(d.nodeId, { size: n.size }); } catch {}
    }
  };

  function findNearestPort(world: { x: number; y: number }, excludeNodeId: string, fromPort: "in" | "out") {
    const candidates: { nodeId: string; port: "in" | "out"; x: number; y: number; dist: number }[] = [];
    for (const n of nodes) {
      if (n.id === excludeNodeId) continue;
      const cx = n.position.x + n.size.width / 2;
      const cy_in = n.position.y;
      const cy_out = n.position.y + n.size.height;
      if (fromPort === "out") candidates.push({ nodeId: n.id, port: "in", x: cx, y: cy_in, dist: Math.hypot(world.x - cx, world.y - cy_in) });
      else candidates.push({ nodeId: n.id, port: "out", x: cx, y: cy_out, dist: Math.hypot(world.x - cx, world.y - cy_out) });
    }
    candidates.sort((a, b) => a.dist - b.dist);
    return candidates[0] && candidates[0].dist < 30 ? { nodeId: candidates[0].nodeId, port: candidates[0].port } : null;
  }

  const createConnection = async (ctype: ConnectionType) => {
    if (!pendingWire) return;
    const fromPort = pendingWire.toPort === "in" ? "output" : "input";
    const toPort = pendingWire.toPort === "in" ? "input" : "output";
    try {
      const c = await Connections.create({
        project_id: projectId, from_node_id: pendingWire.fromNodeId, to_node_id: pendingWire.toNodeId,
        from_port: fromPort, to_port: toPort, connection_type: ctype,
      });
      setConnections((prev) => [...prev, c]);
      pushHistory(
        async () => { await Connections.delete(c.id); setConnections((prev) => prev.filter((x) => x.id !== c.id)); },
        async () => { const cc = await Connections.create({ project_id: projectId, from_node_id: c.from_node_id, to_node_id: c.to_node_id, from_port: c.from_port, to_port: c.to_port, connection_type: c.connection_type }); setConnections((prev) => [...prev, cc]); },
        `创建连线`
      );
    } catch (e: unknown) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setPendingWire(null); }
  };

  const deleteConnection = async (id: string) => {
    const connToDelete = connections.find((c) => c.id === id);
    if (!connToDelete) return;
    try {
      await Connections.delete(id);
      setConnections((prev) => prev.filter((c) => c.id !== id));
      pushHistory(
        async () => { const cc = await Connections.create({ project_id: projectId, from_node_id: connToDelete.from_node_id, to_node_id: connToDelete.to_node_id, from_port: connToDelete.from_port, to_port: connToDelete.to_port, connection_type: connToDelete.connection_type }); setConnections((prev) => [...prev, cc]); },
        async () => { await Connections.delete(id); setConnections((prev) => prev.filter((c) => c.id !== id)); },
        `删除连线`
      );
    } catch (e: unknown) { setError(e instanceof Error ? e.message : String(e)); }
  };

  // P1-性能:React wheel 事件默认 passive=true → preventDefault() 静默失败且刷控制台
  // 用原生非 passive 监听器 + setViewport(走 React state,但 preventDefault 生效抑制页面滚动)
  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const handler = (e: WheelEvent) => {
      e.preventDefault();
      const delta = -e.deltaY * 0.001;
      const rect = el.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      setViewport((v) => {
        const newScale = Math.min(2, Math.max(0.3, v.scale * (1 + delta)));
        return { scale: newScale, x: mx - (mx - v.x) * (newScale / v.scale), y: my - (my - v.y) * (newScale / v.scale) };
      });
    };
    el.addEventListener("wheel", handler, { passive: false });
    return () => { el.removeEventListener("wheel", handler); };
  }, []);

  // P1-UX-8: 自动布局 — 拓扑分层 BFS,每层横排,孤立节点放右下。
  // 纯函数:输入 nodes/connections,输出 Map<id, {x, y}>。
  // 不调后端 — 调用方自己负责持久化。
  const computeLayout = useCallback((allNodes: typeof nodes, allConns: typeof connections): Map<string, { x: number; y: number }> => {
    // 2026-07-11 P1-UX-AutoLayout: 不用 BFS 拓扑 (会拆成纯竖列), 改按 type 分行
    // 依据 V4 模板的 layoutXY 设计, 但覆盖所有节点 (不只 V4):
    //   Row 0: script / episode_plan / style_baseline (Y=0)
    //   Row 1: character / scene / prop  (Y=240, X 按 type 错开 3 列)
    //   Row 2: storyboard (Y=700)
    //   Row 3: image (Y=700, X 1 列起避免压 storyboard)
    //   Row 4: video (Y=940, 对齐 image)
    //   Row 5: post / subtitles / concatenate (Y=1180)
    // 同 type 多节点同行多列, 超过 5 自动换行 (layoutMaxXL=5)
    const COL_W = 280;  // 列宽 = 节点宽 200 + 80 间隔
    const ROW_H = 160;  // 行高 = 节点高 80 + 80 间隔
    const PAD = 40;     // 左上 padding
    const layoutMaxXL = 5;
    // type → (row Y, col offset) 映射
    const typeMeta: Record<string, { y: number; colOffset: number }> = {
      script:           { y: 0,   colOffset: 0 },
      episode_plan:     { y: 0,   colOffset: 1 },
      style_baseline:   { y: 0,   colOffset: 2 },
      character:        { y: 240, colOffset: 0 },
      scene:            { y: 240, colOffset: 3 },
      prop:             { y: 240, colOffset: 6 },
      storyboard:       { y: 700, colOffset: 0 },
      image:            { y: 700, colOffset: 1 },
      video:            { y: 940, colOffset: 1 },
      post:             { y: 1180,colOffset: 0 },
      subtitles:        { y: 1180,colOffset: 1 },
      concatenate:      { y: 1180,colOffset: 2 },
    };
    // 按 (y, type) 分组保持 node order
    const byType: Record<string, typeof allNodes> = {};
    for (const n of allNodes) {
      (byType[n.type] = byType[n.type] || []).push(n);
    }
    const result = new Map<string, { x: number; y: number }>();
    for (const [type, list] of Object.entries(byType)) {
      const meta = typeMeta[type] || { y: 1500, colOffset: 0 }; // 未知 type 放最下面
      list.forEach((n, i) => {
        const col = meta.colOffset + (i % layoutMaxXL);
        const row = Math.floor(i / layoutMaxXL);
        result.set(n.id, {
          x: PAD + col * COL_W,
          y: PAD + meta.y + row * ROW_H,
        });
      });
    }
    return result;
  }, []);

  // P1-UX-8: 应用布局 — 调 computeLayout,setNodes 更新本地,
  // 然后逐个调 Nodes.update 持久化。失败不抛错(fire-and-forget)。
  const applyAutoLayout = useCallback(async () => {
    const positions = computeLayout(nodes, connections);
    setNodes((prev) => prev.map((n) => {
      const p = positions.get(n.id);
      return p ? { ...n, position: p } : n;
    }));
    // 记录原位置给 pushHistory(undo 恢复)
    const original = nodes.map((n) => ({ id: n.id, position: { ...n.position } }));
    for (const [id, p] of positions) {
      try { await Nodes.update(id, { position: p }); } catch (e) { setError(String(e)); }
    }
    pushHistory(
      async () => { for (const o of original) { try { await Nodes.update(o.id, { position: o.position }); } catch {} } },
      async () => { for (const [id, p] of positions) { try { await Nodes.update(id, { position: p }); } catch {} } },
      `整理布局 (${positions.size} 节点)`
    );
    setContextMenu(null);
    // 2026-07-11 P1-UX-AutoLayout: 排完一帧后 fitView, 否则节点都跑到画布左上角用户看不到
    setTimeout(() => fitView(), 80);
  }, [nodes, connections, computeLayout, fitView]);

  const addNode = async (type: NodeType) => {
    const meta = NODE_META[type];
    // 2026-07-11 P1-UX-AddNode-Grid: 避免加节点时堆在屏幕中心
    // 策略: 找当前画布右下角, 新节点紧跟其后 (maxX+280, maxY 或 maxX, maxY+160)
    // 按 type 分类: 同 type 往右排, 不同 type 往下排一行
    let posX = 0, posY = 0;
    if (nodesRef.current.length > 0) {
      const sameType = nodesRef.current.filter((n) => n.type === type);
      if (sameType.length > 0) {
        // 同 type: 排在该 type 最右节点之后
        const rightmost = sameType.reduce((a, b) => (b.position.x > a.position.x ? b : a));
        posX = rightmost.position.x + 280;
        posY = rightmost.position.y;
      } else {
        // 不同 type: 排在整个画布最下节点之后
        const bottommost = nodesRef.current.reduce((a, b) => (b.position.y > a.position.y ? b : a));
        posX = bottommost.position.x;
        posY = bottommost.position.y + 160;
      }
    }
    try {
      const n = await Nodes.create({
        project_id: projectId, type, title: `新${meta.label}`,
        position: { x: posX, y: posY }, size: { width: 200, height: 80 },
      });
      setNodes((prev) => [...prev, n]);
      setSelectedNodeId(n.id);
      pushHistory(
        async () => { await Nodes.delete(n.id); setNodes((prev) => prev.filter((x) => x.id !== n.id)); },
        async () => { const nn = await Nodes.create({ project_id: projectId, type, title: n.title, position: n.position, size: n.size, metadata: n.metadata }); setNodes((prev) => [...prev, nn]); },
        `添加${meta.label}`
      );
    } catch (e: unknown) { setError(e instanceof Error ? e.message : String(e)); }
  };

  // === 复制/粘贴（ref 引用最新 state，避免 useEffect [] 闭包陷阱）===
  const nodesRef = useRef(nodes);
  const selectedNodeIdRef = useRef(selectedNodeId);
  const selectedNodeIdsRef = useRef(selectedNodeIds);
  const clipboardRef = useRef(clipboard);
  // 2026-07-11 P1-UX-PresetDedup: 加 connectionsRef, V4 铺设提示里显示现有边数
  const connectionsRef = useRef(connections);
  nodesRef.current = nodes;
  selectedNodeIdRef.current = selectedNodeId;
  selectedNodeIdsRef.current = selectedNodeIds;
  clipboardRef.current = clipboard;
  connectionsRef.current = connections;

  const copyNode = () => {
    const n = nodesRef.current.find((x) => x.id === selectedNodeIdRef.current);
    if (!n) return;
    setClipboard({ node: structuredClone(n), offset: { x: 20, y: 20 } });
  };

  const pasteNode = async () => {
    const cb = clipboardRef.current;
    if (!cb) return;
    try {
      const n = await Nodes.create({
        project_id: projectId,
        type: cb.node.type,
        title: cb.node.title + " 副本",
        position: { x: cb.node.position.x + cb.offset.x, y: cb.node.position.y + cb.offset.y },
        size: { ...cb.node.size },
        metadata: { ...cb.node.metadata },
      });
      setNodes((prev) => [...prev, n]);
      setSelectedNodeId(n.id);
      // 连续粘贴时累加偏移
      setClipboard((c) => c ? { ...c, offset: { x: c.offset.x + 20, y: c.offset.y + 20 } } : c);
      pushHistory(
        async () => { await Nodes.delete(n.id); setNodes((prev) => prev.filter((x) => x.id !== n.id)); },
        async () => { const nn = await Nodes.create({ project_id: projectId, type: n.type, title: n.title, position: n.position, size: n.size, metadata: n.metadata }); setNodes((prev) => [...prev, nn]); setSelectedNodeId(nn.id); },
        `粘贴${NODE_META[cb.node.type].label}`
      );
    } catch (e: unknown) { setError(e instanceof Error ? e.message : String(e)); }
  };

  // === Delete 键 ===
  const deleteSelectedNode = async () => {
    // 优先多选，否则单选
    const multiIds = Array.from(selectedNodeIdsRef.current);
    const singleId = selectedNodeIdRef.current;
    const idsToDelete = multiIds.length > 0 ? multiIds : (singleId ? [singleId] : []);
    if (idsToDelete.length === 0) return;
    const msg = idsToDelete.length > 1 ? `删除 ${idsToDelete.length} 个节点（含关联连线/资产）？` : "删除节点（含关联连线/资产）？";
    if (!confirm(msg)) return;
    const nodesToDelete = nodesRef.current.filter((n) => idsToDelete.includes(n.id));
    try {
      for (const id of idsToDelete) {
        await Nodes.delete(id);
      }
      await load();
      setSelectedNodeId(null);
      setSelectedNodeIds(new Set());
      if (nodesToDelete.length > 0) {
        pushHistory(
          async () => { for (const n of nodesToDelete) { const nn = await Nodes.create({ project_id: projectId, type: n.type, title: n.title, position: n.position, size: n.size, metadata: n.metadata }); setNodes((prev) => [...prev, nn]); } },
          async () => { for (const id of idsToDelete) { await Nodes.delete(id); setNodes((prev) => prev.filter((x) => x.id !== id)); } },
          `删除 ${nodesToDelete.length} 个节点`
        );
      }
    } catch (e: unknown) { setError(e instanceof Error ? e.message : String(e)); }
  };

  // 键盘快捷键
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // 焦点在 input/textarea 时不响应
      const tag = (e.target as HTMLElement).tagName;
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      if ((e.ctrlKey || e.metaKey) && e.key === "c") { e.preventDefault(); copyNode(); }
      else if ((e.ctrlKey || e.metaKey) && e.key === "v") { e.preventDefault(); pasteNode(); }
      else if ((e.ctrlKey || e.metaKey) && (e.key === "z" || e.key === "Z") && !e.shiftKey) { e.preventDefault(); undo(); }
      else if ((e.ctrlKey || e.metaKey) && ((e.key === "z" || e.key === "Z") && e.shiftKey || e.key === "y" || e.key === "Y")) { e.preventDefault(); redo(); }
      else if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); deleteSelectedNode(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const deleteNode = deleteSelectedNode;

  const updateNode = async (id: string, data: Partial<CanvasNode>) => {
    try {
      const updated = await Nodes.update(id, data);
      setNodes((prev) => prev.map((n) => n.id === id ? updated : n));
    } catch (e: unknown) { setError(e instanceof Error ? e.message : String(e)); }
  };

  const setAssetState = async (id: string, newState: AssetState) => {
    try {
      const a = await Assets.update(id, { state: newState });
      setAssets((prev) => prev.map((x) => x.id === id ? a : x));
    } catch (e: unknown) { setError(e instanceof Error ? e.message : String(e)); }
  };

  const updateMeta = (nodeId: string, key: string, value: unknown) => {
    setNodes((prev) => prev.map((n) => n.id === nodeId ? { ...n, metadata: { ...n.metadata, [key]: value } } : n));
  };
  const commitMeta = async (nodeId: string) => {
    const n = nodes.find((x) => x.id === nodeId);
    if (!n) return;
    try { await Nodes.update(nodeId, { metadata: n.metadata }); } catch (e: unknown) { setError(e instanceof Error ? e.message : String(e)); }
  };

  if (loading) return <div style={{ padding: 40, color: "#737373" }}>加载画布…</div>;
  if (!project) return <div style={{ padding: 40, color: "#ef4444" }}>项目不存在</div>;

  return (
    <div style={{ height: "100vh", display: "flex", flexDirection: "column" }}>
      <header style={{ padding: "10px 16px", borderBottom: "1px solid #262626", display: "flex", alignItems: "center", gap: 12, background: "#0a0a0a" }}>
        <button onClick={() => router.push("/")} style={{ background: "transparent", border: "none", color: "#a3a3a3", fontSize: 13 }}>← 返回项目列表</button>
        <h1 style={{ fontSize: 15, fontWeight: 500, flex: 1 }}>{project.title}</h1>
        <span style={{ fontSize: 12, color: "#737373" }}>{nodes.length} 节点 · <span style={{ color: "#60a5fa" }}>{edgeStats.main} 主路</span> · <span style={{ color: "#a3a3a3" }}>{edgeStats.branch} 支线</span> · {assets.length} 资产</span>
        {clipboard && <span style={{ fontSize: 11, color: "#10b981" }}>📋 已复制 {clipboard.node.title}</span>}
        <button onClick={() => setShowModelSettings(true)} style={{ padding: "6px 12px", background: "transparent", color: "#a3a3a3", border: "1px solid #404040", borderRadius: 4, fontSize: 12 }}>
          ⚙️ 模型设置
        </button>
        {/* 2026-07-11 P1-UX-AutoLayout-header: 顶部 🎯 整理布局按钮 — 藏右下角用户看不见, 提到顶部一眼可见 */}
        <button onClick={applyAutoLayout} title="一键整理所有节点 (按 type 分行重排)"
          style={{ padding: "6px 12px", background: "#fbbf24", color: "#0a0a0a", border: "none", borderRadius: 4, fontSize: 12, fontWeight: 500, cursor: "pointer" }}>
          🎯 整理布局
        </button>
      </header>

      {error && <div style={{ padding: "8px 16px", background: "#7f1d1d", color: "#fecaca", fontSize: 12 }}>⚠ {error}<button onClick={() => setError("")} style={{ float: "right", background: "transparent", border: "none", color: "#fecaca" }}>×</button></div>}

      <div style={{ flex: 1, display: "flex", position: "relative", overflow: "hidden" }}>
        <aside style={{ width: 180, borderRight: "1px solid #262626", padding: 12, overflowY: "auto", background: "#0a0a0a" }}>
          <button
            onClick={async () => {
              setShowPresetModal(true);
              try {
                // 2026-07-11 Commit 2: 并行拉 system + user 模板,
                // 合并到一个 select (系统在 V4 系统组, 用户在我的模板组).
                const [sysRes, userRes] = await Promise.all([
                  WorkflowTemplates.list(),
                  UserWorkflowTemplates.list().catch(() => ({ templates: [] })),
                ]);
                const sys = sysRes.templates || [];
                const user = userRes.templates || [];
                const all = [
                  ...sys.map((t) => ({ ...t, _group: "V4 系统" as const })),
                  ...user.map((t) => ({ ...t, _group: "我的模板" as const })),
                ];
                setTemplates(all as unknown as WorkflowTemplate[]);
                if (all.length > 0) setSelectedTemplate(all[0].id);
              } catch (e) { setError(String(e)); }
            }}
            style={{
              width: "100%",
              padding: "8px 10px",
              marginBottom: 12,
              background: "#1e3a8a",
              color: "white",
              border: "none",
              borderRadius: 4,
              fontSize: 13,
              cursor: "pointer",
              display: "flex",
              alignItems: "center",
              gap: 6,
              fontWeight: 500,
            }}
          >
            <span>🚀</span>
            <span>全流程工作流</span>
          </button>
          <h3 style={{ fontSize: 12, color: "#737373", marginBottom: 8, textTransform: "uppercase" }}>添加节点</h3>
          {(Object.keys(NODE_META) as NodeType[]).map((t) => {
            const m = NODE_META[t];
            return (
              <button key={t} onClick={() => addNode(t)} style={{
                width: "100%", padding: "8px 10px", marginBottom: 4,
                background: "#171717", border: "1px solid #262626", borderRadius: 4,
                color: "#e5e5e5", fontSize: 13, textAlign: "left",
                display: "flex", alignItems: "center", gap: 8,
              }}>
                <span style={{ display: "inline-block", width: 8, height: 8, borderRadius: 2, background: m.color }} />
                <span>{m.icon}</span>
                <span style={{ flex: 1 }}>{m.label}</span>
              </button>
            );
          })}
          <div style={{ marginTop: 16, fontSize: 11, color: "#525252", lineHeight: 1.6 }}>
            <p>• 滚轮：缩放</p>
            <p>• 拖空白：pan</p>
            <p>• 拖节点：移动</p>
            <p>• 拖右下：resize</p>
            <p>• 拖端口：连节点</p>
            <p>• Ctrl+C / V：复制粘贴</p>
            <p>• Delete：删除</p>
          </div>
        </aside>

        <main style={{ flex: 1, position: "relative", overflow: "hidden" }}>
          <svg
            ref={svgRef}
            style={{ width: "100%", height: "100%", display: "block", background: "#0f0f0f", cursor: dragRef.current?.kind === "pan" ? "grabbing" : dragRef.current?.kind === "wire" ? "crosshair" : dragRef.current?.kind === "resize" ? "nwse-resize" : "default" }}
            onMouseDown={onCanvasMouseDown}
            onMouseMove={onMouseMove}
            onMouseUp={onMouseUp}
            onContextMenu={(e) => {
              e.preventDefault();
              // P1-UX-8: 画布空白处右键弹菜单
              setContextMenu({ x: e.clientX, y: e.clientY, kind: "canvas" });
            }}
          >
            <defs>
              <pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse" patternTransform={`translate(${viewport.x % (40 * viewport.scale)} ${viewport.y % (40 * viewport.scale)}) scale(${viewport.scale})`}>
                <circle cx="1" cy="1" r="1" fill="#262626" />
              </pattern>
              <marker id="arrow-data" markerWidth="10" markerHeight="10" refX="9" refY="3" orient="auto" markerUnits="strokeWidth">
                <path d="M0,0 L0,6 L9,3 z" fill={CONNECTION_COLORS.data_flow} />
              </marker>
              <marker id="arrow-control" markerWidth="10" markerHeight="10" refX="9" refY="3" orient="auto" markerUnits="strokeWidth">
                <path d="M0,0 L0,6 L9,3 z" fill={CONNECTION_COLORS.control_flow} />
              </marker>
              <marker id="arrow-dependency" markerWidth="10" markerHeight="10" refX="9" refY="3" orient="auto" markerUnits="strokeWidth">
                <path d="M0,0 L0,6 L9,3 z" fill={CONNECTION_COLORS.dependency} />
              </marker>
            </defs>
            <rect width="100%" height="100%" fill="url(#grid)" />

            <g transform={`translate(${viewport.x} ${viewport.y}) scale(${viewport.scale})`}>
              {connections.map((c) => {
                const from = nodes.find((n) => n.id === c.from_node_id);
                const to = nodes.find((n) => n.id === c.to_node_id);
                if (!from || !to) return null;
                // 2026-07-08 P1-UX-line-channel: 分道偏移 - entryOffset 用于入端 X, exitOffset 用于出端 X
                const off = edgeOffsetById.get(c.id) || { entry: 0, exit: 0 };
                const x1 = from.position.x + from.size.width / 2 + off.exit;
                const y1 = from.position.y + from.size.height;
                const x2 = to.position.x + to.size.width / 2 + off.entry;
                const y2 = to.position.y;
                const color = CONNECTION_COLORS[c.connection_type];
                // 2026-07-08 P1-UX-line-flow: 主路 vs 支路
                // 用"资产黑名单"反向判断(2026-07-08 修:原 FLOW_NODES 白名单漏了 post,导致新铺项目 post→subtitles 变细虚线)
                // 主路 = 两端都不在资产集 → 生成链任意两节点(包含 post)
                // 支路 = 任意一端是资产(character/scene/prop)→ 资产引用,不画箭头
                const ASSET_NODES = new Set(["character", "scene", "prop"]);
                const isBranch = ASSET_NODES.has(from.type) || ASSET_NODES.has(to.type);
                const isMain = !isBranch;
                // 2026-07-08 P1-UX-line-channel: 三段正交折线(垂直+水平+垂直) + 端点 X 偏移
                const midY = y1 + (y2 - y1) * 0.5;
                const strokeWidth = isMain ? 2.5 : 1.2;
                const opacity = isMain ? 0.85 : 0.45;
                const dasharray = isMain ? undefined : "4,3";
                const arrowMarker = isMain ? `url(#arrow-${c.connection_type === "data_flow" ? "data" : c.connection_type === "control_flow" ? "control" : "dependency"})` : undefined;
                return (
                  <g key={c.id} style={{ cursor: "pointer" }} onClick={(e) => { e.stopPropagation(); if (confirm(`删除连线 (${c.connection_type})？`)) deleteConnection(c.id); }}>
                    <path d={`M ${x1} ${y1} C ${x1} ${midY}, ${x2} ${midY}, ${x2} ${y2}`} stroke={color} strokeWidth={strokeWidth} fill="none" opacity={opacity} {...(dasharray ? { strokeDasharray: dasharray } : {})} {...(arrowMarker ? { markerEnd: arrowMarker } : {})} />
                  </g>
                );
              })}

              {dragRef.current?.kind === "wire" && wireMouseWorld && (() => {
                const d = dragRef.current;
                const fn = nodes.find((n) => n.id === d.fromNodeId);
                if (!fn) return null;
                const fx = fn.position.x + fn.size.width / 2;
                const fy = d.fromPort === "out" ? fn.position.y + fn.size.height : fn.position.y;
                return <path d={`M ${fx} ${fy} L ${wireMouseWorld.x} ${wireMouseWorld.y}`} stroke="#3b82f6" strokeWidth={2} strokeDasharray="5,3" fill="none" />;
              })()}

              {nodes.map((n) => {
                const m = NODE_META[n.type];
                const selected = n.id === selectedNodeId || selectedNodeIds.has(n.id);
                const w = n.size.width;
                const h = n.size.height;
                const assetCount = assetCountByNode.get(n.id) || 0;
                // 2026-07-08 P1-UX-node-status: 边框颜色 根据 status 取,默认 = 节点类型色
                const nodeStatus = (n.metadata?.status as string) || "idle";
                const statusColor: Record<string, string> = {
                  idle: m.color,          // 未跑 - 节点色
                  running: "#3b82f6",     // 跑中 - 亮蓝
                  succeeded: "#10b981",   // 成功 - 绿
                  failed: "#ef4444",      // 失败 - 红
                };
                const borderColor = statusColor[nodeStatus] || m.color;
                return (
                  <g key={n.id} data-canvas-node="1" ref={(el) => { if (el) nodeRefs.current.set(n.id, el); else nodeRefs.current.delete(n.id); }} transform={`translate(${n.position.x} ${n.position.y})`} style={{ cursor: "grab" }}
                     onMouseDown={(e) => onNodeMouseDown(e, n)}>
                    {selected && <rect x={-4} y={-4} width={w + 8} height={h + 8} rx={8} fill="none" stroke="#3b82f6" strokeWidth={2} />}
                    <rect width={w} height={h} rx={6} fill="#171717" stroke={borderColor} strokeWidth={selected ? 2 : 1} />
                    <rect width={w} height={6} rx={6} fill={m.color} />
                    <rect y={3} width={w} height={3} fill={m.color} />
                    <text x={12} y={32} fontSize={18} fill={m.color}>{m.icon}</text>
                    <text x={36} y={32} fontSize={13} fontWeight={500} fill="#e5e5e5">{n.title}</text>
                    <text x={12} y={52} fontSize={10} fill="#737373">{n.type}</text>
                    {assetCount > 0 && <text x={w - 12} y={52} fontSize={10} fill="#a3a3a3" textAnchor="end">📦 {assetCount}</text>}
                    {/* 2026-07-08 P1-UX-node-status: 状态徽章 (右上角小圈 + 文字) */}
                    {nodeStatus !== "idle" && (
                      <g>
                        <circle cx={w - 10} cy={14} r={5} fill={borderColor} stroke="#0a0a0a" strokeWidth={1} />
                        <text x={w - 16} y={18} fontSize={9} fill={borderColor} textAnchor="end">
                          {nodeStatus === "running" ? "⏳" : nodeStatus === "succeeded" ? "✓" : "✗"}
                        </text>
                      </g>
                    )}

                    <circle data-canvas-port="1" cx={w / 2} cy={0} r={5} fill="#10b981" stroke="#0a0a0a" strokeWidth={2} style={{ cursor: "crosshair" }}
                            onMouseDown={(e) => onPortMouseDown(e, n.id, "in")} />
                    <circle data-canvas-port="1" cx={w / 2} cy={h} r={5} fill="#3b82f6" stroke="#0a0a0a" strokeWidth={2} style={{ cursor: "crosshair" }}
                            onMouseDown={(e) => onPortMouseDown(e, n.id, "out")} />

                    {/* resize 柄（仅选中时显示） */}
                    {selected && (
                      <rect data-canvas-resize="1" x={w - 10} y={h - 10} width={10} height={10} fill="#3b82f6" stroke="white" strokeWidth={1} style={{ cursor: "nwse-resize" }}
                            onMouseDown={(e) => onResizeHandleMouseDown(e, n)} />
                    )}
                  </g>
                );
              })}
            </g>
          </svg>

          {/* 2026-07-07 P1-UX-pan: 画布右下角浮层工具条 — fit view + zoom + reset */}
          <div style={{ position: "absolute", right: 12, bottom: 12, display: "flex", flexDirection: "column", gap: 6, zIndex: 10 }}>
            <button onClick={fitView} title="适应屏幕 (Fit to view)"
              style={{ width: 36, height: 36, background: "#171717", border: "1px solid #404040", borderRadius: 4, color: "#e5e5e5", fontSize: 16, cursor: "pointer", display: "flex", alignItems: "center", justifyContent: "center" }}>
              📐
            </button>
            <button onClick={() => setViewport((v) => ({ ...v, scale: Math.min(2, v.scale * 1.2) }))} title="放大"
              style={{ width: 36, height: 36, background: "#171717", border: "1px solid #404040", borderRadius: 4, color: "#e5e5e5", fontSize: 16, cursor: "pointer", display: "flex", alignItems: "center", justifyContent: "center" }}>
              ➕
            </button>
            <button onClick={() => setViewport((v) => ({ ...v, scale: Math.max(0.2, v.scale / 1.2) }))} title="缩小"
              style={{ width: 36, height: 36, background: "#171717", border: "1px solid #404040", borderRadius: 4, color: "#e5e5e5", fontSize: 16, cursor: "pointer", display: "flex", alignItems: "center", justifyContent: "center" }}>
              ➖
            </button>
            <button onClick={() => setViewport({ x: 0, y: 0, scale: 1 })} title="重置视图"
              style={{ width: 36, height: 36, background: "#171717", border: "1px solid #404040", borderRadius: 4, color: "#e5e5e5", fontSize: 14, cursor: "pointer", display: "flex", alignItems: "center", justifyContent: "center" }}>
              ⌂
            </button>
            {/* 2026-07-11 P1-UX-AutoLayout: 整理布局按钮 — 按 type 分行重排 + fitView */}
            <button onClick={applyAutoLayout} title="整理布局 (按 type 分行重排)"
              style={{ width: 36, height: 36, background: "#171717", border: "1px solid #404040", borderRadius: 4, color: "#fbbf24", fontSize: 16, cursor: "pointer", display: "flex", alignItems: "center", justifyContent: "center" }}>
              🎯
            </button>
          </div>

          {pendingWire && (() => {
            const fromN = nodes.find((n) => n.id === pendingWire.fromNodeId);
            const toN = nodes.find((n) => n.id === pendingWire.toNodeId);
            if (!fromN || !toN) return null;
            return (
              <div style={{ position: "absolute", top: "50%", left: "50%", transform: "translate(-50%, -50%)", background: "#171717", border: "1px solid #3b82f6", borderRadius: 8, padding: 16, zIndex: 50, boxShadow: "0 8px 24px rgba(0,0,0,0.5)" }}>
                <h3 style={{ fontSize: 13, marginBottom: 12 }}>选择连线类型</h3>
                <p style={{ fontSize: 11, color: "#737373", marginBottom: 12 }}>{fromN.title} → {toN.title}</p>
                <div style={{ display: "flex", flexDirection: "column", gap: 6, marginBottom: 12 }}>
                  <button onClick={() => createConnection("data_flow")} style={{ padding: "8px 16px", background: "#1e3a8a", color: "white", border: "none", borderRadius: 4, fontSize: 12 }}>📊 数据流 (data_flow)</button>
                  <button onClick={() => createConnection("control_flow")} style={{ padding: "8px 16px", background: "#064e3b", color: "white", border: "none", borderRadius: 4, fontSize: 12 }}>⚙️ 控制流 (control_flow)</button>
                  <button onClick={() => createConnection("dependency")} style={{ padding: "8px 16px", background: "#404040", color: "white", border: "none", borderRadius: 4, fontSize: 12 }}>🔗 依赖 (dependency)</button>
                </div>
                <button onClick={() => setPendingWire(null)} style={{ width: "100%", padding: 6, background: "transparent", color: "#a3a3a3", border: "1px solid #404040", borderRadius: 4, fontSize: 11 }}>取消</button>
              </div>
            );
          })()}

          <div style={{ position: "absolute", bottom: 16, right: 16, display: "flex", gap: 4, background: "#171717", border: "1px solid #262626", borderRadius: 4, padding: 4 }}>
            <button onClick={() => setViewport((v) => ({ ...v, scale: Math.max(0.3, v.scale * 0.8) }))} style={{ width: 28, height: 28, background: "transparent", border: "none", color: "#e5e5e5", fontSize: 16 }}>−</button>
            <span style={{ padding: "6px 8px", fontSize: 12, color: "#a3a3a3", minWidth: 50, textAlign: "center" }}>{Math.round(viewport.scale * 100)}%</span>
            <button onClick={() => setViewport((v) => ({ ...v, scale: Math.min(2, v.scale * 1.25) }))} style={{ width: 28, height: 28, background: "transparent", border: "none", color: "#e5e5e5", fontSize: 16 }}>+</button>
            <button onClick={() => setViewport({ x: 0, y: 0, scale: 1 })} style={{ padding: "0 8px", height: 28, background: "transparent", border: "1px solid #404040", borderRadius: 4, color: "#a3a3a3", fontSize: 11, marginLeft: 4 }}>复位</button>
          </div>
        </main>

        {selectedNode && (
          <aside style={{ width: 320, borderLeft: "1px solid #262626", padding: 12, overflowY: "auto", background: "#0a0a0a" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <h3 style={{ fontSize: 14, fontWeight: 500 }}>{NODE_META[selectedNode.type].icon} 节点详情</h3>
              <button onClick={() => setSelectedNodeId(null)} style={{ background: "transparent", border: "none", color: "#737373", fontSize: 16 }}>×</button>
            </div>
            <div style={{ marginBottom: 12 }}>
              <label style={{ fontSize: 11, color: "#737373", display: "block", marginBottom: 4 }}>标题</label>
              <input
                value={selectedNode.title}
                onChange={(e) => setNodes((prev) => prev.map((n) => n.id === selectedNode.id ? { ...n, title: e.target.value } : n))}
                onBlur={(e) => updateNode(selectedNode.id, { title: e.target.value })}
                style={{ width: "100%", padding: 6, background: "#171717", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 3, fontSize: 13 }}
              />
            </div>
            <div style={{ marginBottom: 12, fontSize: 12, color: "#737373" }}>
              <div>类型：<span style={{ color: NODE_META[selectedNode.type].color }}>{selectedNode.type}</span></div>
              <div style={{ marginTop: 4 }}>
                <span style={{ color: "#9ca3af" }}>改类型：</span>
                <select
                  value={selectedNode.type}
                  onChange={async (e) => {
                    const newType = e.target.value as NodeType;
                    if (newType === selectedNode.type) return;
                    try {
                      // P1-UX-7: 改 type 时清空 metadata,避免不同 type
                      // 字段冲突(比如 character 的 name 残留到 image)。
                      const updated = await Nodes.update(selectedNode.id, { type: newType, metadata: {} });
                      setNodes((prev) => prev.map((n) => n.id === updated.id ? updated : n));
                    } catch (e) { alert("改类型失败: " + String(e)); }
                  }}
                  style={{ padding: "3px 6px", borderRadius: 3, border: "1px solid #444", background: "#1a1a24", color: "#fff", fontSize: 11 }}
                >
                  {(Object.keys(NODE_META) as NodeType[]).map((t) => (
                    <option key={t} value={t}>{NODE_META[t].icon} {NODE_META[t].label}</option>
                  ))}
                </select>
              </div>
              <div>位置：({Math.round(selectedNode.position.x)}, {Math.round(selectedNode.position.y)})</div>
              <div>尺寸：{Math.round(selectedNode.size.width)} × {Math.round(selectedNode.size.height)}</div>
              <div>ID：<code style={{ fontSize: 10, color: "#525252" }}>{selectedNode.id.slice(0, 8)}…</code></div>
            </div>

            {/* 2026-07-08 P1-UX-LLM-NodePanel: per-node LLM 选择,独立区块
                - 跟「改类型」一个级别,不再藏在浮动 bar 里
                - 改下拉 → 500ms debounce → PATCH /nodes/{id} 写回 metadata.model_key
                - 展示 cost 提示 + vendor/model 明细
                - 浮动 bar (NodeActions) 改 read-only,只读 nodeModelKey
                2026-07-09 P1-UX-LLM-CustomConfig: 加「自定义 LLM」入口
                - 情形 A: 选预注册模型 → 下拉 + cost 详情(原样)
                - 情形 B: nodeModelKey 是 custom:llm: 前缀 → 显示已保存摘要 + 清除按钮
                - 触发: 下拉选「⚙️ 自定义 LLM...」→ 展开 URL/Key/Model 输入 + 保存到节点
            */}
            <div style={{ marginBottom: 12, padding: 8, background: "#0f0f17", border: "1px solid #1e3a5f", borderRadius: 3 }}>
              <h4 style={{ fontSize: 11, color: "#60a5fa", marginBottom: 6, textTransform: "uppercase" }}>LLM 配置</h4>

              {isCustomLLM ? (
                // 情形 B: 已保存自定义 LLM,显示摘要 + 清除按钮
                <div>
                  <div style={{ fontSize: 10, color: "#a3a3a3", marginBottom: 4 }}>已保存自定义 LLM:</div>
                  <div style={{ fontSize: 10, color: "#10b981", fontFamily: "ui-monospace, monospace", marginBottom: 6, wordBreak: "break-all" }}>
                    {nodeModelKey.slice(0, 60)}…
                  </div>
                  <button
                    onClick={() => {
                      const first = providers.filter((p) => p.type === NODE_PROVIDER_CAP[selectedNode.type])[0];
                      setNodeModelKey(first?.key || "");
                      setCustomLLMOpen(false);
                    }}
                    style={{ width: "100%", padding: 4, background: "#171717", color: "#fbbf24", border: "1px solid #404040", borderRadius: 3, fontSize: 11, cursor: "pointer" }}
                  >
                    清除并改回预注册模型
                  </button>
                </div>
              ) : !customLLMOpen ? (
                // 情形 A: 选预注册模型
                <>
                  <label style={{ fontSize: 10, color: "#a3a3a3", display: "block", marginBottom: 4 }}>
                    模型 (per-node, 类型: {NODE_PROVIDER_CAP[selectedNode.type]})
                  </label>
                  {/* 2026-07-10 P1-UX-ModelSettings-merge: React 自写 dropdown
                      原生 <select> 不能折叠 ai666 35 个 + 不能 disabled custom 3 个
                      改用按钮触发 + 下拉 div, 3 section + ai666 折叠 + custom 标灰 */}
                  {(() => {
                    const cap = selectedNode ? NODE_PROVIDER_CAP[selectedNode.type] : "llm";
                    const realList = providers.filter((p) => p.type === cap);
                    const presetMode = cap === "llm" ? "llm" : cap;
                    const presetList = AI_PRESETS.filter((p) => p.mode === presetMode);
                    // 当前选中的显示文本
                    let currentLabel = "(未选)";
                    if (nodeModelKey) {
                      const realP = realList.find((p) => p.key === nodeModelKey);
                      if (realP) {
                        const hint = realP.cost_unit === "free" ? "免" : `~￥${realP.cost_rmb.toFixed(3)}`;
                        currentLabel = `${realP.vendor} · ${realP.model} (${hint})`;
                      } else if (nodeModelKey.startsWith("preset:")) {
                        const presetKey = nodeModelKey.slice("preset:".length);
                        const preset = presetList.find((p) => p.key === presetKey);
                        if (preset) {
                          const vendor = VENDOR_LABEL[
                            preset.key.startsWith("seedream") || preset.key.startsWith("seedance") ? "volces"
                            : preset.key.startsWith("agnes") ? "agnes"
                            : preset.key.startsWith("ai666") ? "ai666"
                            : preset.key.startsWith("custom") ? "custom"
                            : preset.key.startsWith("dashscope") ? "dashscope" : "preset"
                          ] || preset.key.split("-")[0];
                          currentLabel = `⚡ ${vendor} · ${preset.name}`;
                        }
                      }
                    }
                    // 按 vendor 分 presetList
                    const volcesList = presetList.filter((p) => p.key.startsWith("seedream") || p.key.startsWith("seedance"));
                    const agnesList = presetList.filter((p) => p.key.startsWith("agnes"));
                    const ai666List = presetList.filter((p) => p.key.startsWith("ai666"));
                    const customList = presetList.filter((p) => p.key.startsWith("custom"));
                    const dashscopeList = presetList.filter((p) => p.key.startsWith("dashscope"));
                    return (
                      <div style={{ position: "relative" }}>
                        <button
                          onClick={() => setLlmDropdownOpen(!llmDropdownOpen)}
                          style={{ width: "100%", padding: 6, background: "#171717", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 3, fontSize: 12, cursor: "pointer", textAlign: "left", display: "flex", justifyContent: "space-between", alignItems: "center" }}
                        >
                          <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{currentLabel}</span>
                          <span style={{ color: "#737373" }}>{llmDropdownOpen ? "▲" : "▼"}</span>
                        </button>
                        {llmDropdownOpen && (
                          <div style={{ position: "absolute", top: "100%", left: 0, right: 0, marginTop: 2, background: "#0a0a0a", border: "1px solid #404040", borderRadius: 3, maxHeight: 400, overflowY: "auto", zIndex: 100, fontSize: 11 }}>
                            {/* 真实可调用 provider */}
                            {realList.length > 0 && (
                              <div>
                                <div style={{ padding: "4px 8px", background: "#171717", color: "#10b981", fontSize: 10, fontWeight: "bold" }}>━━ 真实可调用 ({realList.length}) ━━</div>
                                {realList.map((p) => {
                                  const hint = p.cost_unit === "free" ? "免" : `~￥${p.cost_rmb.toFixed(3)}${p.cost_unit === "per_image" ? "/张" : p.cost_unit === "per_5s_video" ? "/5s" : ""}`;
                                  return (
                                    <div
                                      key={p.key}
                                      onClick={() => {
                                        setNodeModelKey(p.key);
                                        setLlmDropdownOpen(false);
                                        setCustomApiKeyInputOpen(false);
                                      }}
                                      style={{ padding: "6px 8px", cursor: "pointer", background: nodeModelKey === p.key ? "#1e3a5f" : "transparent", color: nodeModelKey === p.key ? "#60a5fa" : "#e5e5e5" }}
                                      onMouseEnter={(e) => { (e.currentTarget as HTMLDivElement).style.background = "#262626"; }}
                                      onMouseLeave={(e) => { (e.currentTarget as HTMLDivElement).style.background = nodeModelKey === p.key ? "#1e3a5f" : "transparent"; }}
                                    >
                                      {p.vendor} · {p.model} <span style={{ color: p.cost_unit === "free" ? "#10b981" : "#fbbf24", fontSize: 10 }}>({hint})</span>
                                    </div>
                                  );
                                })}
                              </div>
                            )}
                            {/* 火山豆包直连 (volces) */}
                            {volcesList.length > 0 && (
                              <div>
                                <div style={{ padding: "4px 8px", background: "#171717", color: "#fbbf24", fontSize: 10, fontWeight: "bold" }}>━━ 火山豆包直连 ({volcesList.length}) ━━</div>
                                {volcesList.map((p) => (
                                  <div
                                    key={`preset:${p.key}`}
                                    onClick={() => {
                                      setNodeModelKey(`preset:${p.key}`);
                                      setLlmDropdownOpen(false);
                                      setCustomApiKeyInputOpen(true);
                                    }}
                                    style={{ padding: "6px 8px", cursor: "pointer", background: nodeModelKey === `preset:${p.key}` ? "#5f3a1e" : "transparent", color: nodeModelKey === `preset:${p.key}` ? "#fbbf24" : "#e5e5e5" }}
                                    onMouseEnter={(e) => { (e.currentTarget as HTMLDivElement).style.background = "#262626"; }}
                                    onMouseLeave={(e) => { (e.currentTarget as HTMLDivElement).style.background = nodeModelKey === `preset:${p.key}` ? "#5f3a1e" : "transparent"; }}
                                  >
                                    ⚡ volces · {p.name}
                                  </div>
                                ))}
                              </div>
                            )}
                            {/* Agnes */}
                            {agnesList.length > 0 && (
                              <div>
                                <div style={{ padding: "4px 8px", background: "#171717", color: "#a78bfa", fontSize: 10, fontWeight: "bold" }}>━━ Agnes ({agnesList.length}) ━━</div>
                                {agnesList.map((p) => (
                                  <div
                                    key={`preset:${p.key}`}
                                    onClick={() => {
                                      setNodeModelKey(`preset:${p.key}`);
                                      setLlmDropdownOpen(false);
                                      setCustomApiKeyInputOpen(true);
                                    }}
                                    style={{ padding: "6px 8px", cursor: "pointer", background: nodeModelKey === `preset:${p.key}` ? "#3a1e5f" : "transparent", color: nodeModelKey === `preset:${p.key}` ? "#a78bfa" : "#e5e5e5" }}
                                    onMouseEnter={(e) => { (e.currentTarget as HTMLDivElement).style.background = "#262626"; }}
                                    onMouseLeave={(e) => { (e.currentTarget as HTMLDivElement).style.background = nodeModelKey === `preset:${p.key}` ? "#3a1e5f" : "transparent"; }}
                                  >
                                    ⚡ agnes · {p.name}
                                  </div>
                                ))}
                              </div>
                            )}
                            {/* DashScope 预填 */}
                            {dashscopeList.length > 0 && (
                              <div>
                                <div style={{ padding: "4px 8px", background: "#171717", color: "#60a5fa", fontSize: 10, fontWeight: "bold" }}>━━ DashScope 预填 ({dashscopeList.length}) ━━</div>
                                {dashscopeList.map((p) => (
                                  <div
                                    key={`preset:${p.key}`}
                                    onClick={() => {
                                      setNodeModelKey(`preset:${p.key}`);
                                      setLlmDropdownOpen(false);
                                      setCustomApiKeyInputOpen(true);
                                    }}
                                    style={{ padding: "6px 8px", cursor: "pointer", background: nodeModelKey === `preset:${p.key}` ? "#1e3a5f" : "transparent", color: nodeModelKey === `preset:${p.key}` ? "#60a5fa" : "#e5e5e5" }}
                                    onMouseEnter={(e) => { (e.currentTarget as HTMLDivElement).style.background = "#262626"; }}
                                    onMouseLeave={(e) => { (e.currentTarget as HTMLDivElement).style.background = nodeModelKey === `preset:${p.key}` ? "#1e3a5f" : "transparent"; }}
                                  >
                                    ⚡ dashscope · {p.name}
                                  </div>
                                ))}
                              </div>
                            )}
                            {/* AI X 平台 (ai666) - 35 个默认折叠 */}
                            {ai666List.length > 0 && (
                              <div>
                                <div
                                  onClick={() => setAi666Expanded(!ai666Expanded)}
                                  style={{ padding: "4px 8px", background: "#171717", color: "#f472b6", fontSize: 10, fontWeight: "bold", cursor: "pointer", userSelect: "none" }}
                                >
                                  ━━ AI X 平台 ({ai666List.length}) {ai666Expanded ? "▼" : "▶"} ━━
                                </div>
                                {ai666Expanded && ai666List.map((p) => (
                                  <div
                                    key={`preset:${p.key}`}
                                    onClick={() => {
                                      setNodeModelKey(`preset:${p.key}`);
                                      setLlmDropdownOpen(false);
                                      setCustomApiKeyInputOpen(true);
                                    }}
                                    style={{ padding: "6px 8px", paddingLeft: 20, cursor: "pointer", background: nodeModelKey === `preset:${p.key}` ? "#5f1e3a" : "transparent", color: nodeModelKey === `preset:${p.key}` ? "#f472b6" : "#e5e5e5", fontSize: 10 }}
                                    onMouseEnter={(e) => { (e.currentTarget as HTMLDivElement).style.background = "#262626"; }}
                                    onMouseLeave={(e) => { (e.currentTarget as HTMLDivElement).style.background = nodeModelKey === `preset:${p.key}` ? "#5f1e3a" : "transparent"; }}
                                  >
                                    ⚡ ai666 · {p.name}
                                  </div>
                                ))}
                              </div>
                            )}
                            {/* Custom - 3 个标灰 disabled */}
                            {customList.length > 0 && (
                              <div>
                                <div style={{ padding: "4px 8px", background: "#171717", color: "#737373", fontSize: 10, fontWeight: "bold" }}>━━ Custom (未启用) ━━</div>
                                {customList.map((p) => (
                                  <div
                                    key={`preset:${p.key}`}
                                    title="custom-* 是模板占位, 请用 [自定义 LLM] 入口"
                                    style={{ padding: "6px 8px", color: "#525252", fontSize: 10, cursor: "not-allowed" }}
                                  >
                                    ⚙ {p.name} <span style={{ color: "#525252", fontSize: 9 }}>(灰色, 走自定义入口)</span>
                                  </div>
                                ))}
                              </div>
                            )}
                            {/* 自定义 LLM 入口 */}
                            <div
                              onClick={() => {
                                setCustomLLMOpen(true);
                                setCustomLLMErr("");
                                setLlmDropdownOpen(false);
                              }}
                              style={{ padding: "6px 8px", cursor: "pointer", background: "#171717", color: "#fbbf24", borderTop: "1px solid #262626", fontWeight: "bold" }}
                              onMouseEnter={(e) => { (e.currentTarget as HTMLDivElement).style.background = "#262626"; }}
                              onMouseLeave={(e) => { (e.currentTarget as HTMLDivElement).style.background = "#171717"; }}
                            >
                              ⚙️ 自定义 LLM...
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })()}
                  {/* cost 提示 + vendor/model 详情 */}
                  {nodeModelKey && (() => {
                    const p = providers.find((x) => x.key === nodeModelKey);
                    if (!p) return null;
                    return (
                      <div style={{ marginTop: 6, fontSize: 10, color: "#a3a3a3", fontFamily: "ui-monospace, monospace" }}>
                        <div>vendor: <span style={{ color: "#e5e5e5" }}>{VENDOR_LABEL[p.vendor] || p.vendor}</span></div>
                        <div>model:  <span style={{ color: "#e5e5e5" }}>{p.model}</span></div>
                        <div>cost:   <span style={{ color: p.cost_unit === "free" ? "#10b981" : "#fbbf24" }}>
                          {p.cost_unit === "free" ? "免成本" : `￥${p.cost_rmb.toFixed(3)} / ${p.cost_unit}`}
                        </span></div>
                      </div>
                    );
                  })()}
                </>
              ) : (
                // 自定义 LLM 输入区
                <div>
                  <div style={{ fontSize: 10, color: "#a3a3a3", marginBottom: 6 }}>
                    填入 OpenAI 兼容 API 的 URL/Key/Model,保存后此节点走你提供的端点。
                  </div>
                  <label style={{ fontSize: 10, color: "#a3a3a3", display: "block", marginBottom: 2 }}>API URL</label>
                  <input
                    type="text"
                    value={customApiUrl}
                    onChange={(e) => setCustomApiUrl(e.target.value)}
                    placeholder="https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
                    style={{ width: "100%", padding: 4, marginBottom: 6, background: "#171717", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 3, fontSize: 11, fontFamily: "ui-monospace, monospace" }}
                  />
                  <label style={{ fontSize: 10, color: "#a3a3a3", display: "block", marginBottom: 2 }}>API Key</label>
                  <input
                    type="password"
                    value={customApiKey}
                    onChange={(e) => setCustomApiKey(e.target.value)}
                    placeholder="sk-..."
                    style={{ width: "100%", padding: 4, marginBottom: 6, background: "#171717", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 3, fontSize: 11, fontFamily: "ui-monospace, monospace" }}
                  />
                  <label style={{ fontSize: 10, color: "#a3a3a3", display: "block", marginBottom: 2 }}>Model</label>
                  <input
                    type="text"
                    value={customModel}
                    onChange={(e) => setCustomModel(e.target.value)}
                    placeholder="qwen-plus / gpt-4o / claude-sonnet-4-..."
                    style={{ width: "100%", padding: 4, marginBottom: 6, background: "#171717", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 3, fontSize: 11, fontFamily: "ui-monospace, monospace" }}
                  />
                  {customLLMErr && (
                    <div style={{ fontSize: 10, color: "#f87171", marginBottom: 6 }}>{customLLMErr}</div>
                  )}
                  <div style={{ display: "flex", gap: 4 }}>
                    <button
                      onClick={() => {
                        setCustomLLMErr("");
                        if (!customApiUrl.trim()) { setCustomLLMErr("API URL 必填"); return; }
                        if (!customModel.trim()) { setCustomLLMErr("Model 必填"); return; }
                        // base64 encode: API Key 留空照样存(代理/无认证端点)
                        const cfg = { api_url: customApiUrl.trim(), api_key: customApiKey.trim(), model: customModel.trim() };
                        const cfg_json = JSON.stringify(cfg);
                        const cfg_b64 = btoa(unescape(encodeURIComponent(cfg_json)));
                        const customKey = `custom:llm:${cfg_b64}`;
                        setNodeModelKey(customKey);
                        setCustomLLMOpen(false);
                        // 输入清空(已写入 metadata)
                        setCustomApiUrl("");
                        setCustomApiKey("");
                        setCustomModel("");
                      }}
                      style={{ flex: 1, padding: 4, background: "#1e3a5f", color: "#e5e5e5", border: "1px solid #60a5fa", borderRadius: 3, fontSize: 11, cursor: "pointer" }}
                    >
                      保存到节点
                    </button>
                    <button
                      onClick={() => {
                        setCustomLLMOpen(false);
                        setCustomLLMErr("");
                        setCustomApiUrl("");
                        setCustomApiKey("");
                        setCustomModel("");
                      }}
                      style={{ padding: 4, background: "#171717", color: "#a3a3a3", border: "1px solid #404040", borderRadius: 3, fontSize: 11, cursor: "pointer" }}
                    >
                      取消
                    </button>
                  </div>
                </div>
              )}

              {/* 2026-07-10 P1-UX-ModelSettings-apikey: preset 选完展开 inline apiKey 输入区
                  url/model 已从 AI_PRESETS 自动写入 metadata.api_url/model_id
                  用户只需要填 api_key (preset 的 apiKey 都是空, 真实 key 用户自己拿)
                  写回走 nodeApiKey useEffect 独立管, 不跟 modelKey 同步 */}
              {customApiKeyInputOpen && !isCustomLLM && !customLLMOpen && (
                <div style={{ marginTop: 8, padding: 6, background: "#0a0a0a", border: "1px dashed #404040", borderRadius: 3 }}>
                  <label style={{ fontSize: 10, color: "#fbbf24", display: "block", marginBottom: 4 }}>
                    ⚡ API Key (preset 必需, 500ms 自动保存)
                  </label>
                  <input
                    type="password"
                    value={nodeApiKey}
                    onChange={(e) => setNodeApiKey(e.target.value)}
                    placeholder="从 volces/agnes/ai666 后台获取, e.g. a1b2c3d4-..."
                    style={{ width: "100%", padding: 4, marginBottom: 4, background: "#171717", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 3, fontSize: 11, fontFamily: "ui-monospace, monospace" }}
                  />
                  <div style={{ fontSize: 9, color: "#737373" }}>
                    {nodeApiKey ? "✓ 已填 key, 可点 AI 一键生成" : "✗ 未填 key, 生成会 401"}
                  </div>
                </div>
              )}
            </div>

            <div style={{ marginBottom: 12, padding: 8, background: "#0f0f0f", border: "1px solid #262626", borderRadius: 3 }}>
              <h4 style={{ fontSize: 11, color: "#737373", marginBottom: 6, textTransform: "uppercase" }}>结构化字段</h4>
              {selectedNode.type === "script" && (
                <>
                  <Field label="集号 (episode)" value={String(selectedNode.metadata.episode ?? "")} type="number" onChange={(v) => updateMeta(selectedNode.id, "episode", parseInt(v) || 0)} onCommit={() => commitMeta(selectedNode.id)} />
                  <Field label="时长 (秒)" value={String(selectedNode.metadata.duration_sec ?? "")} type="number" onChange={(v) => updateMeta(selectedNode.id, "duration_sec", parseInt(v) || 0)} onCommit={() => commitMeta(selectedNode.id)} />
                </>
              )}
              {selectedNode.type === "character" && (
                <>
                  <Field label="角色名" value={String(selectedNode.metadata.name ?? "")} onChange={(v) => updateMeta(selectedNode.id, "name", v)} onCommit={() => commitMeta(selectedNode.id)} />
                  <Field label="角色 ID" value={String(selectedNode.metadata.asset_id ?? "")} placeholder="C01" onChange={(v) => updateMeta(selectedNode.id, "asset_id", v)} onCommit={() => commitMeta(selectedNode.id)} />
                </>
              )}
              {selectedNode.type === "scene" && (
                <Field label="场景 ID" value={String(selectedNode.metadata.asset_id ?? "")} placeholder="S01" onChange={(v) => updateMeta(selectedNode.id, "asset_id", v)} onCommit={() => commitMeta(selectedNode.id)} />
              )}
              {selectedNode.type === "prop" && (
                <Field label="道具 ID" value={String(selectedNode.metadata.asset_id ?? "")} placeholder="P01" onChange={(v) => updateMeta(selectedNode.id, "asset_id", v)} onCommit={() => commitMeta(selectedNode.id)} />
              )}
              {selectedNode.type === "image" && (
                <>
                  <Field label="镜头 ID" value={String(selectedNode.metadata.shot_id ?? "")} placeholder="SH01_01" onChange={(v) => updateMeta(selectedNode.id, "shot_id", v)} onCommit={() => commitMeta(selectedNode.id)} />
                  <Field label="时长 (秒)" value={String(selectedNode.metadata.duration_sec ?? "")} type="number" onChange={(v) => updateMeta(selectedNode.id, "duration_sec", parseInt(v) || 0)} onCommit={() => commitMeta(selectedNode.id)} />
                </>
              )}
              {selectedNode.type === "storyboard" && (
                <>
                  <Field label="镜号 (shot_id)" value={String(selectedNode.metadata.shot_id ?? "")} placeholder="SH01_01" onChange={(v) => updateMeta(selectedNode.id, "shot_id", v)} onCommit={() => commitMeta(selectedNode.id)} />
                  <Field label="时长 (秒)" value={String(selectedNode.metadata.duration_sec ?? "")} type="number" onChange={(v) => updateMeta(selectedNode.id, "duration_sec", parseInt(v) || 0)} onCommit={() => commitMeta(selectedNode.id)} />
                  <Field label="运镜 (shot_type)" value={String(selectedNode.metadata.shot_type ?? "")} placeholder="closeup / wide / medium / over-shoulder" onChange={(v) => updateMeta(selectedNode.id, "shot_type", v)} onCommit={() => commitMeta(selectedNode.id)} />
                  <Field label="动作描述" value={String(selectedNode.metadata.action ?? "")} placeholder="陈风侧身躲过飞剑" onChange={(v) => updateMeta(selectedNode.id, "action", v)} onCommit={() => commitMeta(selectedNode.id)} />
                  <Field label="镜头描述 (prompt 主体)" value={String(selectedNode.metadata.description ?? "")} placeholder="月光下少年推窗远望" onChange={(v) => updateMeta(selectedNode.id, "description", v)} onCommit={() => commitMeta(selectedNode.id)} />
                </>
              )}
              {selectedNode.type === "video" && (
                <>
                  <Field label="镜头 ID (shot_id)" value={String(selectedNode.metadata.shot_id ?? "")} placeholder="SH01_01" onChange={(v) => updateMeta(selectedNode.id, "shot_id", v)} onCommit={() => commitMeta(selectedNode.id)} />
                  <Field label="时长 (秒)" value={String(selectedNode.metadata.duration_sec ?? "")} type="number" onChange={(v) => updateMeta(selectedNode.id, "duration_sec", parseInt(v) || 0)} onCommit={() => commitMeta(selectedNode.id)} />
                  <Field label="运镜强度 (0-1)" value={String(selectedNode.metadata.motion_strength ?? "0.5")} type="number" onChange={(v) => updateMeta(selectedNode.id, "motion_strength", parseFloat(v) || 0.5)} onCommit={() => commitMeta(selectedNode.id)} />
                  <Field label="参考图节点 ID" value={String(selectedNode.metadata.ref_image_node_id ?? "")} placeholder="从哪个 image 节点来" onChange={(v) => updateMeta(selectedNode.id, "ref_image_node_id", v)} onCommit={() => commitMeta(selectedNode.id)} />
                  <Field label="运动描述 (prompt)" value={String(selectedNode.metadata.prompt ?? "")} placeholder="少年侧身躲开飞剑，镜头摇过 30 度" onChange={(v) => updateMeta(selectedNode.id, "prompt", v)} onCommit={() => commitMeta(selectedNode.id)} />
                </>
              )}
              {selectedNode.type === "style_baseline" && (
                <Field label="基底 ID" value={String(selectedNode.metadata.baseline_id ?? "3d_chinese_traditional")} onChange={(v) => updateMeta(selectedNode.id, "baseline_id", v)} onCommit={() => commitMeta(selectedNode.id)} />
              )}
            </div>

            <div style={{ marginBottom: 12 }}>
              <label style={{ fontSize: 11, color: "#737373", display: "block", marginBottom: 4 }}>完整 metadata (JSON 高级)</label>
              <textarea rows={4} defaultValue={JSON.stringify(selectedNode.metadata, null, 2)}
                onBlur={(e) => { try { updateNode(selectedNode.id, { metadata: JSON.parse(e.target.value) }); } catch { setError("JSON 格式错误"); } }}
                style={{ width: "100%", padding: 6, background: "#171717", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 3, fontSize: 11, fontFamily: "monospace" }} />
            </div>

            <div style={{ marginBottom: 12 }}>
              <h4 style={{ fontSize: 12, color: "#737373", marginBottom: 6 }}>关联资产 ({selectedAssets.length})</h4>
              {selectedAssets.length === 0 ? (
                <p style={{ fontSize: 12, color: "#525252" }}>暂无资产</p>
              ) : selectedAssets.map((a) => (
                <div key={a.id} style={{ padding: 8, background: "#171717", border: "1px solid #262626", borderRadius: 3, marginBottom: 4 }}>
                  {/* 缩略图（仅 image 类型可显示） */}
                  {a.mime_type?.startsWith("image/") && (
                    <div style={{ marginBottom: 6, background: "#000", borderRadius: 3, overflow: "hidden", minHeight: 80, display: "flex", alignItems: "center", justifyContent: "center" }}>
                      <img src={`/storage/${a.storage_key.replace(/^.*?storage\//, "")}`} alt={a.asset_id}
                           style={{ maxWidth: "100%", maxHeight: 120, objectFit: "contain" }}
                           onError={(e) => { (e.target as HTMLImageElement).style.display = "none"; }} />
                    </div>
                  )}
                  <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
                    <span style={{ color: "#a3a3a3", fontSize: 11 }}>{a.asset_id} v{String(a.version).padStart(3, "0")}</span>
                    <span style={{ color: STATE_COLORS[a.state], fontSize: 11, fontWeight: 500 }}>● {STATE_LABELS[a.state]}</span>
                  </div>
                  <div style={{ color: "#525252", fontSize: 10, marginBottom: 6 }}>{a.model || "—"} · ¥{a.cost_rmb.toFixed(2)} · {a.mime_type || "—"}</div>
                  <div style={{ display: "flex", gap: 2, flexWrap: "wrap" }}>
                    {(["draft", "needs_user_review", "approved", "rejected", "deprecated"] as AssetState[]).map((s) => (
                      <button key={s} disabled={a.state === s} onClick={() => setAssetState(a.id, s)}
                              style={{ padding: "2px 6px", fontSize: 10, background: a.state === s ? "#262626" : "transparent", border: `1px solid ${STATE_COLORS[s]}`, color: STATE_COLORS[s], borderRadius: 3, cursor: a.state === s ? "default" : "pointer", opacity: a.state === s ? 0.5 : 1 }}>
                        {STATE_LABELS[s]}
                      </button>
                    ))}
                  </div>
                </div>
              ))}
            </div>

            {/* 操作按钮：复制 / 删除 */}
            <div style={{ display: "flex", gap: 6 }}>
              <button onClick={copyNode} style={{ flex: 1, padding: 8, background: "transparent", border: "1px solid #3b82f6", color: "#93c5fd", borderRadius: 4, fontSize: 12 }}>📋 复制 (Ctrl+C)</button>
              <button onClick={deleteNode} style={{ flex: 1, padding: 8, background: "transparent", border: "1px solid #7f1d1d", color: "#fca5a5", borderRadius: 4, fontSize: 12 }}>🗑 删除 (Del)</button>
            </div>
            {/* P0-AI-1: AI 一键生成入口 */}
            <div style={{ marginTop: 8 }}>
              <button
                onClick={() => setShowActions((s) => !s)}
                style={{
                  width: "100%",
                  padding: 8,
                  background: showActions ? "#10b981" : "transparent",
                  border: "1px solid #10b981",
                  color: showActions ? "#fff" : "#10b981",
                  borderRadius: 4,
                  fontSize: 12,
                  fontWeight: 600,
                }}
              >
                {showActions ? "✕ 关闭 AI 面板" : "🚀 AI 一键生成 (P0-AI-1)"}
              </button>
            </div>
          </aside>
        )}
        {/* P0-AI-1: AI 生成面板 — fixed 浮动，不占侧边栏位置 */}
        {showActions && selectedNode && (
          <NodeActions
            key={selectedNode.id}
            nodeId={selectedNode.id}
            nodeType={selectedNode.type}
            nodeTitle={selectedNode.title}
            defaultPrompt={String(selectedNode.metadata.prompt ?? "")}
            projectId={projectId}
            // 2026-07-08 P1-UX-LLM-NodePanel: LLM 选择在节点详情面板,
            // 浮动 bar 里 read-only 显示当前 nodeModelKey
            modelKey={nodeModelKey}
              refNodes={nodes
                .filter((n) => ["image", "video", "storyboard"].includes(n.type) && n.id !== selectedNode.id)
                .sort((a, b) => a.id.localeCompare(b.id))
                .map((n) => ({ id: n.id, title: n.title, type: n.type }))}
              // P1-UX-2: 全图传给 NodeActions,它自己算上游资产
              allNodes={nodes}
              allConnections={connections}
              allAssets={assets}
              onTaskStart={(t) => {
                setActiveTaskId(t.id);
                // P0 状态边框: 节点生成开始时立即把 status=running
                // (TaskPanel SSE 收到 running 事件后也会再推一次,以防 setActiveTaskId 后才开订阅)
                // P1-UX-StatusPersist: 同步 PATCH /nodes/{id} 写 metadata.status 到后端,F5 刷新不丢
                if (t?.node_id) {
                  setNodes((prev) => {
                    const updated = prev.map((n) =>
                      n.id === t.node_id
                        ? { ...n, metadata: { ...(n.metadata || {}), status: "running" } }
                        : n
                    );
                    const target = updated.find((n) => n.id === t.node_id);
                    if (target) {
                      // best-effort PATCH,失败不阻塞 UI (status 已在本地写好)
                      Nodes.update(t.node_id, { metadata: target.metadata } as Partial<CanvasNode>).catch((err) => {
                        console.warn("[status-persist] PATCH /nodes failed (running):", err);
                      });
                    }
                    return updated;
                  });
                }
              }}
              onClone={async () => {
                if (!selectedNode) return;
                // P1-UX-7: 复制当前节点的 type/title/metadata/size,
                // position 偏移 +30/+30 避免完全重叠;不复制 id /
                // connections / assets(后端 CreateInput 不接 id,
                // assets 通过节点编辑时手动挂载)。
                const newNode = await Nodes.create({
                  project_id: selectedNode.project_id,
                  type: selectedNode.type,
                  title: selectedNode.title + " (副本)",
                  position: { x: selectedNode.position.x + 30, y: selectedNode.position.y + 30 },
                  size: selectedNode.size,
                  metadata: { ...selectedNode.metadata },
                } as Partial<CanvasNode>);
                setNodes((prev) => [...prev, newNode]);
                // 克隆后自动选中新节点 + 打开 actions
                setSelectedNodeIds(new Set([newNode.id]));
                // setShowActions 不动(用户可能想再克隆一次)
              }}
              onClose={() => setShowActions(false)}
          />
        )}

        {/* P0-AI-4: 右下角浮动任务面板 (SSE 实时进度) */}
        <TaskPanel
          activeTaskId={activeTaskId}
          onTaskDone={(task) => {
            // P0 状态边框自动染色: 把 task 终态写回对应 node 的 metadata.status
            // 节点边框直接用 n.metadata?.status 渲染 (L990-1010)
            // TaskInfo 字段: id, node_id, state, progress, error
            // P1-UX-StatusPersist: 同步 PATCH /nodes/{id} 写终态到后端,F5 刷新保留边框色
            if (task?.node_id) {
              const nodeId = task.node_id;
              const st = task.state; // "succeeded" | "failed"
              setNodes((prev) => {
                const updated = prev.map((n) =>
                  n.id === nodeId
                    ? { ...n, metadata: { ...(n.metadata || {}), status: st } }
                    : n
                );
                const target = updated.find((n) => n.id === nodeId);
                if (target) {
                  Nodes.update(nodeId, { metadata: target.metadata } as Partial<CanvasNode>).catch((err) => {
                    console.warn("[status-persist] PATCH /nodes failed (done):", err);
                  });
                }
                return updated;
              });
            }
            // 闪烁修复 3/4：只在 succeeded 时 load,避免失败时无意义重拉
            // (failed 已有 TaskPanel 红字提示,不需要再 load)
            if (task?.state === "succeeded") {
              load();
            }
            setActiveTaskId(null);
          }}
          onClose={() => setActiveTaskId(null)}
        />

        {/* AI 一键生成面板由 NodeActions 自身处理（点节点时打开），这里不再需要 */}

        {/* 全局模型设置面板 (跟小狐狸画布一致 — 预设所有可用的 LLM/image/video) */}
        <ModelSettingsModal
          open={showModelSettings}
          onClose={() => setShowModelSettings(false)}
          projectId={projectId}
          initialDefaultKeys={project?.default_model_keys}
        />

        {/* V4 预设工作流弹窗 */}
        {showPresetModal && (
          <div style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,0.6)", display: "flex", alignItems: "center", justifyContent: "center", zIndex: 2000 }}
               onClick={() => !presetLoading && setShowPresetModal(false)}>
            <div style={{ background: "#171717", border: "1px solid #404040", borderRadius: 8, padding: 24, width: 560, maxWidth: "90vw", maxHeight: "80vh", overflowY: "auto" }}
                 onClick={(e) => e.stopPropagation()}>
              <h2 style={{ fontSize: 16, color: "#e5e5e5", marginBottom: 16 }}>🚀 全流程工作流</h2>

              <label style={{ fontSize: 12, color: "#a3a3a3", display: "block", marginBottom: 4 }}>选择模板</label>
              <div style={{ display: "flex", gap: 6, marginBottom: 16, alignItems: "center" }}>
                <select value={selectedTemplate} onChange={(e) => setSelectedTemplate(e.target.value)} disabled={presetLoading}
                  style={{ flex: 1, padding: 8, background: "#0a0a0a", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 4, fontSize: 13 }}>
                  {(() => {
                    // 2026-07-11 Commit 2: 按 _group 分组 (V4 系统 / 我的模板)
                    const sys = (templates as unknown as Array<WorkflowTemplate & { _group: string }>).filter((t) => t._group === "V4 系统");
                    const user = (templates as unknown as Array<WorkflowTemplate & { _group: string }>).filter((t) => t._group === "我的模板");
                    return (
                      <>
                        {sys.length > 0 && (
                          <optgroup label="━━ V4 系统 ━━">
                            {sys.map((t) => (
                              <option key={t.id} value={t.id}>{t.name}（{t.node_count} 节点 / {t.edge_count} 边）</option>
                            ))}
                          </optgroup>
                        )}
                        {user.length > 0 && (
                          <optgroup label="━━ 我的模板 ━━">
                            {user.map((t) => (
                              <option key={t.id} value={t.id}>{t.name}（{t.node_count} 节点 / {t.edge_count} 边）</option>
                            ))}
                          </optgroup>
                        )}
                        {sys.length === 0 && user.length === 0 && (
                          <option value="" disabled>（暂无模板）</option>
                        )}
                      </>
                    );
                  })()}
                </select>
                {/* 2026-07-11 Commit 2: 另存为模板 — 拿当前画布全量 snapshot 存到后端 */}
                <button
                  onClick={async () => {
                    if (presetLoading) return;
                    if (nodesRef.current.length === 0) {
                      alert("画布为空, 没有可保存的节点");
                      return;
                    }
                    const name = window.prompt("模板名称", "我的模板 " + new Date().toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }));
                    if (!name) return;
                    const desc = window.prompt("模板描述 (可选)", "") || "";
                    setPresetLoading(true);
                    try {
                      // snapshot 当前画布 (nodes + connections)
                      // 2026-07-11: 后端需 from_index/to_index (n_0/n_1/...)
                      // 用于 apply 时 remap 到新项目节点 ID. 不能只传 UUID
                      // (apply 创建新节点, 跟原 UUID 对不上).
                      const nodeIndex = new Map<string, number>();
                      nodesRef.current.forEach((n, i) => nodeIndex.set(n.id, i));
                      const snapshot = {
                        name,
                        description: desc,
                        nodes: nodesRef.current.map((n) => {
                          // 2026-07-11: CanvasNode 类型不含 model_key 字段,
                          // 走 metadata 拿 (后端会写 node.metadata.model_key).
                          // 旧的 n.model_key 路径以 (n as any).model_key 兜底.
                          const modelKey = (n.metadata as Record<string, unknown>)?.model_key
                            || (n as unknown as { model_key?: string }).model_key
                            || "";
                          return {
                            id: n.id,
                            type: n.type,
                            title: n.title,
                            position: { x: n.position.x, y: n.position.y },
                            size: { width: n.size.width, height: n.size.height },
                            metadata: (n.metadata as Record<string, unknown>) || {},
                            model_key: modelKey as string,
                          };
                        }),
                        connections: connectionsRef.current.map((c) => ({
                          from_node_id: c.from_node_id,
                          to_node_id: c.to_node_id,
                          from_index: nodeIndex.get(c.from_node_id) ?? 0,
                          to_index: nodeIndex.get(c.to_node_id) ?? 0,
                          connection_type: c.connection_type || "data_flow",
                          from_port: c.from_port || "",
                          to_port: c.to_port || "",
                        })),
                      };
                      await UserWorkflowTemplates.create(snapshot);
                      // 刷新模板列表
                      const [sysRes, userRes] = await Promise.all([
                        WorkflowTemplates.list(),
                        UserWorkflowTemplates.list().catch(() => ({ templates: [] })),
                      ]);
                      const all = [
                        ...(sysRes.templates || []).map((t) => ({ ...t, _group: "V4 系统" as const })),
                        ...(userRes.templates || []).map((t) => ({ ...t, _group: "我的模板" as const })),
                      ];
                      setTemplates(all as unknown as WorkflowTemplate[]);
                      alert("模板已保存");
                    } catch (e) {
                      alert("保存失败: " + (e instanceof Error ? e.message : String(e)));
                    } finally {
                      setPresetLoading(false);
                    }
                  }}
                  disabled={presetLoading}
                  title="把当前画布的节点+边另存为可重用模板"
                  style={{ padding: "8px 12px", background: "transparent", color: "#a78bfa", border: "1px solid #4a3a8a", borderRadius: 4, fontSize: 11, cursor: presetLoading ? "not-allowed" : "pointer", whiteSpace: "nowrap" }}
                >
                  💾 另存为
                </button>
                {/* 2026-07-11 Commit 2: 删除 — 只对 user 模板显示 */}
                {(() => {
                  const sel = (templates as unknown as Array<WorkflowTemplate & { _group: string }>).find((t) => t.id === selectedTemplate);
                  if (!sel || sel._group !== "我的模板") return null;
                  return (
                    <button
                      onClick={async () => {
                        if (presetLoading) return;
                        if (!window.confirm("删除模板 “" + sel.name + "” 吗?")) return;
                        setPresetLoading(true);
                        try {
                          await UserWorkflowTemplates.remove(sel.id);
                          const [sysRes, userRes] = await Promise.all([
                            WorkflowTemplates.list(),
                            UserWorkflowTemplates.list().catch(() => ({ templates: [] })),
                          ]);
                          const all = [
                            ...(sysRes.templates || []).map((t) => ({ ...t, _group: "V4 系统" as const })),
                            ...(userRes.templates || []).map((t) => ({ ...t, _group: "我的模板" as const })),
                          ];
                          setTemplates(all as unknown as WorkflowTemplate[]);
                          if (selectedTemplate === sel.id) {
                            setSelectedTemplate(all[0]?.id || "");
                          }
                          alert("已删除");
                        } catch (e) {
                          alert("删除失败: " + (e instanceof Error ? e.message : String(e)));
                        } finally {
                          setPresetLoading(false);
                        }
                      }}
                      disabled={presetLoading}
                      title="删除该用户模板"
                      style={{ padding: "8px 10px", background: "transparent", color: "#f87171", border: "1px solid #5a2a2a", borderRadius: 4, fontSize: 11, cursor: presetLoading ? "not-allowed" : "pointer", whiteSpace: "nowrap" }}
                    >
                      🗑️
                    </button>
                  );
                })()}
              </div>

              {templates.find((t) => t.id === selectedTemplate)?.description && (
                <p style={{ fontSize: 11, color: "#737373", marginBottom: 16, lineHeight: 1.5 }}>
                  {templates.find((t) => t.id === selectedTemplate)?.description}
                </p>
              )}

              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 4 }}>
                <label style={{ fontSize: 12, color: "#a3a3a3" }}>小说原文 (source_text)</label>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <input
                    ref={presetFileInputRef}
                    type="file"
                    accept=".md,.txt,text/markdown,text/plain"
                    onChange={onPresetImportFile}
                    style={{ display: "none" }}
                  />
                  <button
                    onClick={() => presetFileInputRef.current?.click()}
                    disabled={presetLoading}
                    title="选择本地 .md / .txt 文件导入(浏览器内读取,不上传服务器)"
                    style={{
                      background: "transparent",
                      color: "#a78bfa",
                      border: "1px solid #4a3a8a",
                      borderRadius: 4,
                      padding: "4px 10px",
                      fontSize: 11,
                      cursor: presetLoading ? "not-allowed" : "pointer",
                      whiteSpace: "nowrap",
                    }}
                  >
                    📂 导入 .md / .txt
                  </button>
                  {presetImportedFileName && (
                    <span
                      title={presetImportedFileName}
                      style={{
                        fontSize: 11,
                        color: "#10b981",
                        maxWidth: 160,
                        overflow: "hidden",
                        textOverflow: "ellipsis",
                        whiteSpace: "nowrap",
                      }}
                    >
                      📄 {presetImportedFileName}
                    </span>
                  )}
                </div>
              </div>
              <textarea value={presetSourceText} onChange={(e) => {
                setPresetSourceText(e.target.value);
                // 用户手动改文本时,清掉已选文件名标记
                if (presetImportedFileName) {
                  setPresetImportedFileName("");
                  setPresetImportWarning("");
                }
              }} disabled={presetLoading}
                placeholder="粘整本小说或一章均可，或点上方「📂 导入 .md / .txt」选本地文件。Stage 0 会切割成 segments，Stage 0.5 生成集级大纲，Stage 2 抽资产，Stage 4 出 6 镜分镜"
                style={{ width: "100%", height: 160, padding: 8, background: "#0a0a0a", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 4, fontSize: 12, resize: "vertical", fontFamily: "inherit", marginBottom: 16 }} />
              {/* 2026-07-13 P1-MultiEpisode: 集数输入, 1=原行为, 2-10=多集横排, 上限 80 */}
              <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 12, fontSize: 12, color: "#a3a3a3" }}>
                <label style={{ display: "flex", alignItems: "center", gap: 6 }}>
                  <span>集数 N:</span>
                  <input
                    type="number"
                    min={1}
                    max={80}
                    value={episodeCount}
                    onChange={(e) => {
                      const v = parseInt(e.target.value, 10);
                      if (Number.isNaN(v)) return;
                      setEpisodeCount(Math.max(1, Math.min(80, v)));
                    }}
                    disabled={presetLoading}
                    style={{ width: 64, padding: "4px 8px", background: "#0a0a0a", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 4, fontSize: 12 }}
                  />
                  <span style={{ color: "#737373" }}>集</span>
                </label>
                <span style={{ fontSize: 11, color: "#737373" }}>
                  {episodeCount > 1 ? `× 将一次铺 ${episodeCount} 套流水线横排 (每集 ~${episodeCount * 19} 节点), 脚本节点标 [EP1]…[EP${episodeCount}]` : "× 1 集 = 1 套 V4 流水线 (19 节点)"}
                </span>
              </div>
              {(presetImportError || presetImportWarning) ? (
                <div
                  style={{
                    fontSize: 11,
                    marginTop: -12,
                    marginBottom: 16,
                    color: presetImportError ? "#f87171" : "#fbbf24",
                  }}
                >
                  {presetImportError || presetImportWarning}
                </div>
              ) : null}

              <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
                <button onClick={() => setShowPresetModal(false)} disabled={presetLoading}
                  style={{ padding: "8px 16px", background: "transparent", border: "1px solid #404040", color: "#a3a3a3", borderRadius: 4, fontSize: 12, cursor: presetLoading ? "not-allowed" : "pointer" }}>
                  取消
                </button>
                <button
                  onClick={async () => {
                    if (!selectedTemplate) { alert("请选择模板"); return; }
                    if (!presetSourceText.trim()) { alert("请输入小说原文"); return; }
                    if (presetLoading) return;
                    // 2026-07-11 P1-UX-PresetDedup: 画布已有节点时提醒避免重复
                    if (nodesRef.current.length > 5) {
                      const ok = window.confirm(
                        `画布已有 ${nodesRef.current.length} 个节点 + ${connectionsRef.current.length} 条边。\n\n` +
                        "重复铺设 V4 模板会让节点堆叠。\n\n" +
                        "建议: 先点 🎯 整理布局按钮, 再重新点全流程工作流。\n\n" +
                        "继续铺设?"
                      );
                      if (!ok) return;
                    }
                    setPresetLoading(true);
                    setError("");
                    try {
                      // Step 1: 算 origin_y = 当前画布 maxY + 200, 避免 V4 节点跟已有节点重叠
                      const maxY = nodesRef.current.length > 0
                        ? Math.max(...nodesRef.current.map((n) => n.position.y + n.size.height))
                        : 0;
                      const originY = maxY + 200;
                      // Step 2: apply-template 铺 19 节点 + 26 边
                      // 2026-07-11 Commit 2: 按 _group 分流 (system 走原 apply, user 走新 apply)
                      const selTpl = (templates as unknown as Array<WorkflowTemplate & { _group: string }>).find((t) => t.id === selectedTemplate);
                      const result = selTpl?._group === "我的模板"
                        ? await UserWorkflowTemplates.apply(projectId, selectedTemplate, 0, originY, episodeCount)
                        : await WorkflowTemplates.apply(projectId, selectedTemplate, 0, originY, episodeCount);
                      // Step 3: 找 script 节点
                      // 2026-07-13 P1-MultiEpisode: N 集时只跑第 1 集 (EP1) 作为示范,
                      // 后续集点击各自 script 节点跑 (避免一次开 80 个 task 拦截浏览器)
                      const scriptNode = result.nodes?.find((n) => n.type === "script");
                      if (!scriptNode) {
                        // 没找到 script 节点，只刷新画布
                        await load();
                        setShowPresetModal(false);
                        return;
                      }
                      // Step 4: 调 Generate.start 带 source_text 跑流水线
                      const task = await Generate.start(scriptNode.id, {
                        prompt: "",
                        params: { source_text: presetSourceText.trim() },
                      });
                      setActiveTaskId(task.id);
                      setShowPresetModal(false);
                      // 刷新画布显示新节点
                      await load();
                    } catch (e) {
                      setError(String(e));
                      alert("预设工作流失败: " + String(e));
                    } finally {
                      setPresetLoading(false);
                    }
                  }}
                  disabled={presetLoading || !presetSourceText.trim()}
                  style={{
                    padding: "8px 20px",
                    background: presetLoading ? "#1e3a8a80" : "#1e3a8a",
                    color: "white",
                    border: "none",
                    borderRadius: 4,
                    fontSize: 12,
                    cursor: (presetLoading || !presetSourceText.trim()) ? "not-allowed" : "pointer",
                    display: "flex",
                    alignItems: "center",
                    gap: 6,
                  }}
                >
                  {presetLoading ? "⏳ 执行中..." : "🚀 铺节点并生成"}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* P1-UX-8: 画布右键菜单 — 整理布局 */}
        {contextMenu && (
          <div
            style={{ position: "fixed", left: contextMenu.x, top: contextMenu.y, background: "#171717", border: "1px solid #404040", borderRadius: 4, padding: 4, zIndex: 1000, boxShadow: "0 4px 16px rgba(0,0,0,0.5)", minWidth: 160 }}
            onMouseLeave={() => setContextMenu(null)}
          >
            <button
              onClick={applyAutoLayout}
              style={{ display: "block", width: "100%", padding: "6px 12px", background: "transparent", border: "none", color: "#e5e5e5", textAlign: "left", fontSize: 12, cursor: "pointer" }}
              onMouseEnter={(e) => (e.currentTarget.style.background = "#262626")}
              onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
            >
              🎯 整理布局 (按拓扑分层)
            </button>
            <div style={{ height: 1, background: "#262626", margin: "2px 0" }} />
            <button
              onClick={() => { setViewport({ x: 0, y: 0, scale: 1 }); setContextMenu(null); }}
              style={{ display: "block", width: "100%", padding: "6px 12px", background: "transparent", border: "none", color: "#a3a3a3", textAlign: "left", fontSize: 12, cursor: "pointer" }}
              onMouseEnter={(e) => (e.currentTarget.style.background = "#262626")}
              onMouseLeave={(e) => (e.currentTarget.style.background = "transparent")}
            >
              🔄 复位视图
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

function Field({ label, value, onChange, onCommit, type = "text", placeholder }: { label: string; value: string; onChange: (v: string) => void; onCommit: () => void; type?: string; placeholder?: string }) {
  return (
    <div style={{ marginBottom: 6 }}>
      <label style={{ fontSize: 10, color: "#737373", display: "block", marginBottom: 2 }}>{label}</label>
      <input type={type} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} onBlur={onCommit}
             style={{ width: "100%", padding: 4, background: "#171717", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 3, fontSize: 12 }} />
    </div>
  );
}
