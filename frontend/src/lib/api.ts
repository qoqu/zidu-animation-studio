// v5.0 后端 API 封装（21 端点）
// Project(4) + Node(5) + Connection(3) + Asset(5) + 状态机 + 列表过滤
//
// P0-AI-5 added Providers(1) = 22 endpoints total.
// 1个端点：GET /providers 列出全部已注册 provider + model + capabilities

export type Project = {
  id: string;
  title: string;
  description: string;
  source_type: "novel" | "script" | "image" | "manual";
  source_ref: string;
  style_baseline_id: string;
  default_model_keys?: Record<string, string>;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type NodeType =
  | "script" | "episode_plan" | "style_baseline"
  | "character" | "scene" | "prop" | "storyboard"
  | "image" | "video" | "subtitles" | "concatenate"
  | "empty";   // P1-UX-7: 空盒节点(占位,等用户改 type)

export type Position = { x: number; y: number };
export type Size = { width: number; height: number };

export type CanvasNode = {
  id: string;
  project_id: string;
  type: NodeType;
  title: string;
  position: Position;
  size: Size;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type ConnectionType = "data_flow" | "control_flow" | "dependency";

export type Connection = {
  id: string;
  project_id: string;
  from_node_id: string;
  from_port: string;
  to_node_id: string;
  to_port: string;
  connection_type: ConnectionType;
  created_at: string;
};

export type AssetType = "character" | "scene" | "prop" | "storyboard" | "image" | "video" | "subtitles";
export type AssetState = "draft" | "needs_user_review" | "approved" | "rejected" | "deprecated";

export type Asset = {
  id: string;
  project_id: string;
  node_id: string;
  type: AssetType;
  asset_id: string;
  version: number;
  state: AssetState;
  storage_key: string;
  prompt: string;
  model: string;
  cost_rmb: number;
  bytes: number;
  mime_type: string;
  width: number;
  height: number;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

const BASE = "/api/v1";

async function http<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(BASE + path, {
    method,
    headers: { "Content-Type": "application/json; charset=utf-8" },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${method} ${path} -> ${res.status}: ${text}`);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

// === Project ===
export const Projects = {
  list: () => http<{ projects: Project[] }>("GET", "/projects"),
  create: (data: Partial<Project>) => http<Project>("POST", "/projects", data),
  get: (id: string) => http<Project>("GET", `/projects/${id}`),
  update: (id: string, data: Partial<Project>) => http<Project>("PATCH", `/projects/${id}`, data),
  delete: (id: string) => http<void>("DELETE", `/projects/${id}`),
};

// === Node ===
export const Nodes = {
  list: (project_id: string) => http<{ nodes: CanvasNode[] }>("GET", `/nodes?project_id=${project_id}`),
  create: (data: Partial<CanvasNode>) => http<CanvasNode>("POST", `/nodes`, data),
  get: (id: string) => http<CanvasNode>("GET", `/nodes/${id}`),
  update: (id: string, data: Partial<CanvasNode>) => http<CanvasNode>("PATCH", `/nodes/${id}`, data),
  delete: (id: string) => http<void>("DELETE", `/nodes/${id}`),
};

// === Connection ===
export const Connections = {
  list: (project_id: string) => http<{ connections: Connection[] }>("GET", `/connections?project_id=${project_id}`),
  create: (data: Partial<Connection>) => http<Connection>("POST", `/connections`, data),
  delete: (id: string) => http<void>("DELETE", `/connections/${id}`),
};

// === Asset ===
export const Assets = {
  list: (project_id: string, asset_id?: string) => {
    const q = asset_id ? `&asset_id=${asset_id}` : "";
    return http<{ assets: Asset[] }>("GET", `/assets?project_id=${project_id}${q}`);
  },
  create: (data: Partial<Asset>) => http<Asset>("POST", `/assets`, data),
  get: (id: string) => http<Asset>("GET", `/assets/${id}`),
  update: (id: string, data: Partial<Asset>) => http<Asset>("PATCH", `/assets/${id}`, data),
  delete: (id: string) => http<void>("DELETE", `/assets/${id}`),
};

// === 11 类节点显示名 + 颜色（画布渲染用） ===
export const NODE_META: Record<NodeType, { label: string; color: string; icon: string }> = {
  script: { label: "剧本", color: "#6366f1", icon: "📜" },
  episode_plan: { label: "集级大纲", color: "#8b5cf6", icon: "📋" },
  style_baseline: { label: "美术基底", color: "#ec4899", icon: "🎨" },
  character: { label: "角色", color: "#f59e0b", icon: "👤" },
  scene: { label: "场景", color: "#10b981", icon: "🏛️" },
  prop: { label: "道具", color: "#14b8a6", icon: "🗝️" },
  storyboard: { label: "故事板", color: "#0ea5e9", icon: "🎬" },
  image: { label: "镜头图", color: "#06b6d4", icon: "🖼️" },
  video: { label: "镜头视频", color: "#3b82f6", icon: "🎥" },
  subtitles: { label: "字幕", color: "#a855f7", icon: "💬" },
  concatenate: { label: "视频拼接", color: "#ef4444", icon: "🔗" },
  empty: { label: "空盒", color: "#525252", icon: "📦" },   // P1-UX-7: 占位节点
};

// === History (undo/redo) — ARCHITECTURE 8.7 ===
export type HistoryActionType =
  | "create_node" | "update_node" | "delete_node"
  | "create_connection" | "delete_connection"
  | "update_asset" | "update_state";

export type HistoryAction = {
  id: string;
  project_id: string;
  action_type: HistoryActionType;
  target_id: string;
  before: Record<string, unknown>;
  after: Record<string, unknown>;
  timestamp: string;
  user_id?: string;
  cursor: number;
};

export type StackView = {
  undo: HistoryAction[];
  redo: HistoryAction[];
  cursor: number;
};

export const History = {
  list: (projectId: string) =>
    http<StackView>("GET", `/projects/${projectId}/history`),
  undo: (projectId: string) =>
    http<StackView>("POST", `/projects/${projectId}/history/undo`),
  redo: (projectId: string) =>
    http<StackView>("POST", `/projects/${projectId}/history/redo`),
};

// === Provider (P0-AI-5 模型选择器源) ===
// 后端 GET /api/v1/providers 返回所有 init() 自注册的 provider。
// v5 不限定模型/厂家：dashscope / openai / volces / mock 都能进。
// 节点编辑面板用 type 字段分组 (image / video / llm / audio) 渲染下拉。

export type ProviderType = "image" | "video" | "llm" | "audio";

export type ProviderInfo = {
  key: string;          // 完整 registry key, e.g. "image:dashscope:qwen-image-plus"
  type: ProviderType;
  vendor: string;       // "dashscope" / "openai" / "volces" / "mock"
  model: string;        // "qwen-image-plus" / "wan2.2-i2v-flash" / ...
  capabilities: string[]; // ["text2image","i2i","multi_image_ref"] etc.
  cost_rmb: number;     // P0-AI-5: 预调用估算成本
  cost_unit: string;    // P0-AI-5: "per_image" / "per_5s_video" / "per_call" / "free"
};

export type ProvidersResponse = {
  providers: ProviderInfo[];
  count: number;
};

export const Providers = {
  list: () => http<ProvidersResponse>("GET", "/providers"),
};

// === AI 一键生成 (P0-AI-1) ===
// POST /api/v1/nodes/{id}/generate 创建异步任务，返回 task_id。
// GET /api/v1/tasks/{id} 轮询任务状态 (running/succeeded/failed)。
// P0-AI-4 会用 SSE 替换轮询；本块先做"能跑"版本。

export type GenerateRequest = {
  model_key?: string;   // 不传走 resolver 4 层 fallback
  prompt?: string;      // 可选覆盖节点 metadata.prompt
  ref_assets?: string[]; // 关联资产 ID 列表 (P0-AI-2 参考模式)
  params?: Record<string, unknown>;
};

export type TaskInfo = {
  id: string;
  node_id: string;
  state: "pending" | "running" | "succeeded" | "failed";
  progress: number;  // 0-100, P0-AI-4 SSE 推送
  model_key: string;
  error: string;
  output_asset_id: string;
  output_url: string;
  cost_rmb: number;
  duration_ms: number;
  created_at: string;
  finished_at: string;
};

export const Generate = {
  start: (nodeId: string, req: GenerateRequest) =>
    http<TaskInfo>("POST", `/nodes/${nodeId}/generate`, req),
  get: (taskId: string) =>
    http<TaskInfo>("GET", `/tasks/${taskId}`),
  // P0-AI-4: SSE 事件流。返回 EventSource,调用方负责 close。
  // 事件格式: data: {state, progress, output_url, error, ...}
  events: (taskId: string): EventSource =>
    new EventSource(`${BASE}/tasks/${taskId}/events`),
};

// === Workflow (B1-B4) ===
// 后端 4 个端点：list stages / project state / run stage / get run
// 16 个 Stage 全部有真实实现 (B4 完成后 0 placeholder)

export type StageID =
  | "stage_0" | "stage_0_5" | "stage_1" | "stage_2"
  | "stage_3a" | "stage_3b" | "stage_3c" | "stage_4"
  | "stage_5" | "stage_6" | "stage_7" | "stage_8"
  | "stage_9" | "stage_10" | "stage_11" | "stage_12";

export type StageInfo = {
  id: StageID;
  display_name: string;
  description: string;
};

export type RunState = "pending" | "running" | "succeeded" | "failed";

export type WorkflowRun = {
  id: string;
  project_id: string;
  stage_id: StageID;
  state: RunState;
  output_json: string;
  gate_json: string;
  error: string;
  started_at: string;
  finished_at: string;
};

export type WorkflowState = {
  project_id: string;
  runs: WorkflowRun[];
};

export type StageRunResponse = {
  run: WorkflowRun;
};

export const Workflow = {
  listStages: () => http<{ stages: StageInfo[]; count: number }>("GET", "/workflow/stages"),
  getState: (projectId: string) => http<WorkflowState>("GET", `/workflow/projects/${projectId}/state`),
  runStage: (projectId: string, stageId: StageID, params?: Record<string, unknown>) =>
    http<StageRunResponse>("POST", `/workflow/projects/${projectId}/stages/${stageId}`, { params: params || {} }),
  getRun: (runId: string) => http<WorkflowRun>("GET", `/workflow/runs/${runId}`),
};

// 16 Stage 显示元数据（前端本地，跟后端 display_name 对齐）
export const STAGE_META: Record<StageID, { label: string; icon: string; color: string; desc: string }> = {
  stage_0:   { label: "剧本拆解", icon: "📜", color: "#6366f1", desc: "LLM 拆分小说为分集剧本" },
  stage_0_5: { label: "集级大纲", icon: "📋", color: "#8b5cf6", desc: "LLM 生成分集计划" },
  stage_1:   { label: "项目初始化", icon: "⚙️", color: "#64748b", desc: "初始化项目配置" },
  stage_2:   { label: "资产提取", icon: "🏗️", color: "#f59e0b", desc: "LLM 提取角色/场景/道具" },
  stage_3a:  { label: "角色 Prompt", icon: "👤", color: "#f59e0b", desc: "编译角色生成提示词" },
  stage_3b:  { label: "场景 Prompt", icon: "🏛️", color: "#10b981", desc: "编译场景生成提示词" },
  stage_3c:  { label: "道具 Prompt", icon: "🗝️", color: "#14b8a6", desc: "编译道具生成提示词" },
  stage_4:   { label: "分镜面板", icon: "🎬", color: "#0ea5e9", desc: "LLM 生成分镜面板" },
  stage_5:   { label: "镜头图生成", icon: "🖼️", color: "#06b6d4", desc: "生成每镜图片" },
  stage_6:   { label: "镜头视频生成", icon: "🎥", color: "#3b82f6", desc: "生成每镜视频" },
  stage_7:   { label: "QA 质检", icon: "🔍", color: "#a855f7", desc: "视觉一致性/音频同步检查" },
  stage_8:   { label: "字幕生成", icon: "💬", color: "#a855f7", desc: "LLM 生成 SRT 字幕" },
  stage_9:   { label: "视频拼接", icon: "🔗", color: "#ef4444", desc: "ffmpeg 拼接每集" },
  stage_10:  { label: "字幕烧入", icon: "🔥", color: "#ef4444", desc: "ffmpeg 烧入字幕" },
  stage_11:  { label: "终稿输出", icon: "📦", color: "#6366f1", desc: "打包交付物 + manifest" },
  stage_12:  { label: "数据复盘", icon: "📊", color: "#64748b", desc: "pipeline 指标 + 市场反馈" },
};

// Stage 执行顺序（用于流水线 UI）
export const STAGE_ORDER: StageID[] = [
  "stage_0", "stage_0_5", "stage_1", "stage_2",
  "stage_3a", "stage_3b", "stage_3c", "stage_4",
  "stage_5", "stage_6", "stage_7", "stage_8",
  "stage_9", "stage_10", "stage_11", "stage_12",
];
