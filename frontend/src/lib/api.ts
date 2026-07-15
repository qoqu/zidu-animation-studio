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
  | "post"   // 2026-07-08 P1-UX-stage7: 后期超分/转场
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
  post: { label: "后期", color: "#f97316", icon: "🎬" },   // 2026-07-08 P1-UX-stage7: 超分/转场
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

// === SystemSettings (P2-AISettings-Global) ===
// 跨项目默认 AI 设置，存于 system_settings.ai_settings_global。
// GET 返回空对象表示从未设置；PUT 整体覆盖。
// 加载 /projects/{id} 时后端会拿 system.ai_settings 填项目里没有的字段
// (项目级覆盖，系统级充底)。
export type SystemAISettings = {
  default_model_keys?: Record<string, string>;
  ai_settings?: Record<string, Record<string, unknown>>;
};

export const SystemSettings = {
  getAI: () =>
    http<SystemAISettings>("GET", "/system/ai-settings/"),
  putAI: (body: SystemAISettings) =>
    http<SystemAISettings>("PUT", "/system/ai-settings/", body),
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

// === Workflow Templates (P1-UX-fox Step 2) ===
// GET /api/v1/workflow-templates 列出可用蓝图
// POST /api/v1/projects/{id}/apply-template 一键铺节点+边

export type WorkflowTemplate = {
  id: string;
  name: string;
  description: string;
  source: string;
  node_count: number;
  edge_count: number;
};

export type ApplyTemplateResponse = {
  nodes: CanvasNode[];
  connections: Connection[];
};

export const WorkflowTemplates = {
  list: () => http<{ templates: WorkflowTemplate[] }>("GET", "/workflow-templates"),
  // 2026-07-13 多集支持: episodeCount >= 2 时后端铺 N 套横排 (脚本节点带 [EP_N] 前缀)
  apply: (projectId: string, templateId: string, originX?: number, originY?: number, episodeCount?: number) =>
    http<ApplyTemplateResponse>("POST", `/projects/${projectId}/apply-template`, {
      template_id: templateId,
      origin_x: originX ?? 0,
      origin_y: originY ?? 0,
      episode_count: episodeCount ?? 1,
    }),
};

// 2026-07-11 Commit 2: user-saved workflow templates.
// 后端 in-memory store, 重启丢失 (v5.1 接 SQLite).
// 跟 WorkflowTemplates 一样的 list 响应格式 (templates[]), 复用 WorkflowTemplate 类型.
export type UserTemplateCreate = {
  name: string;
  description?: string;
  // 节点 / 边的全量 snapshot (从当前画布抓)
  nodes: Array<{
    id: string;
    type: string;
    title: string;
    position: { x: number; y: number };
    size: { width: number; height: number };
    metadata?: Record<string, unknown>;
    model_key?: string;
  }>;
  connections: Array<{
    from_node_id: string;
    to_node_id: string;
    connection_type?: string;
    from_port?: string;
    to_port?: string;
  }>;
};

export const UserWorkflowTemplates = {
  list: () => http<{ templates: WorkflowTemplate[] }>("GET", "/user-workflow-templates"),
  get: (tid: string) => http<WorkflowTemplate & { nodes: unknown[]; connections: unknown[] }>("GET", `/user-workflow-templates/${tid}`),
  create: (body: UserTemplateCreate) =>
    http<{ id: string; name: string; created_at: string; node_count: number; edge_count: number }>(
      "POST",
      "/user-workflow-templates",
      body,
    ),
  remove: (tid: string) => http<void>("DELETE", `/user-workflow-templates/${tid}`),
  apply: (projectId: string, tid: string, originX?: number, originY?: number, episodeCount?: number) =>
    http<ApplyTemplateResponse>(
      "POST",
      `/projects/${projectId}/user-workflow-templates/${tid}/apply`,
      // 2026-07-13 多集支持: 后端 user_workflow_templates.go 暂未支持 N 集 (TODO),
      // 前端参数先留着透传, 等后端补上
      { origin_x: originX ?? 0, origin_y: originY ?? 0, episode_count: episodeCount ?? 1 },
    ),
};