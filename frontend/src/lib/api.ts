// v5.0 后端 API 封装（21 端点）
// Project(4) + Node(5) + Connection(3) + Asset(5) + 状态机 + 列表过滤

export type Project = {
  id: string;
  title: string;
  description: string;
  source_type: "novel" | "script" | "image" | "manual";
  source_ref: string;
  style_baseline_id: string;
  metadata: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};

export type NodeType =
  | "script" | "episode_plan" | "style_baseline"
  | "character" | "scene" | "prop" | "storyboard"
  | "image" | "video" | "subtitles" | "concatenate";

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
