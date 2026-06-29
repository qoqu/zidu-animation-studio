// NodeActions.tsx — P0-AI-1 + P0-AI-5 组合组件
//
// 浮动 action bar,选中节点时显示在节点上方/下方,包含:
//   1. 模型选择下拉 (P0-AI-5) — 从 GET /api/v1/providers 拉
//   2. 一键生成按钮 (P0-AI-1) — 调 POST /api/v1/nodes/{id}/generate
//   3. 任务状态展示 — 调 GET /api/v1/tasks/{id} 轮询(简化版;P0-AI-4 改 SSE)
//
// 设计原则:
//   - 不修改 page.tsx,这是独立组件,page.tsx 通过 props 传入选中节点
//   - 样式 inline (跟 page.tsx 风格一致)
//   - 类型来自 lib/api.ts (ProviderInfo / TaskInfo / GenerateRequest)

"use client";

import { useEffect, useState, useRef } from "react";
import { useMemo } from "react";
import { Providers, Generate, type ProviderInfo, type TaskInfo, type CanvasNode, type Connection, type Asset } from "../lib/api";

type Props = {
  nodeId: string;
  nodeType: string;       // 节点类型,用来过滤 provider (image/video/llm)
  nodeTitle: string;      // 节点标题,显示用
  defaultPrompt: string;  // 节点 metadata.prompt,生成时回填
  refNodes?: { id: string; title: string; type: string }[];  // P0-AI-3: 项目内可被 @引用的节点
  // P1-UX-2: reference-mode picker. We need the full canvas
  // graph (all nodes + connections + assets) to compute which
  // upstream assets to feed as ReferenceImages.
  allNodes?: CanvasNode[];
  allConnections?: Connection[];
  allAssets?: Asset[];
  onTaskStart?: (task: TaskInfo) => void;  // P0-AI-4: 启动任务后回调,父组件负责 TaskPanel
  onClone?: () => void;   // P1-UX-7: 克隆节点(父组件拿到 nodeId 后调后端)
  onClose: () => void;    // 关闭按钮
};

const TYPE_MAP: Record<string, string> = {
  image: "image",
  character: "image",
  scene: "image",
  prop: "image",
  storyboard: "image",
  video: "video",
  script: "llm",
  episode_plan: "llm",
  subtitles: "llm",
  style_baseline: "llm",
  concatenate: "video",
};

// P0-AI-2: 5 字段结构化输入(camera/shots/duration/notes/dialogue)
// 初值从 node.metadata 读,改完回写到 metadata,生成时拼到 prompt 末尾
const FIELDS = [
  { key: "shots",    label: "镜头数",   placeholder: "例:3",        type: "number" as const, full: false },
  { key: "duration", label: "时长(秒)", placeholder: "例:5",        type: "number" as const, full: false },
  { key: "camera",   label: "运镜",     placeholder: "推/拉/摇/移/固定", type: "text" as const,   full: false },
  { key: "notes",    label: "动作/备注", placeholder: "动作/构图/情绪",  type: "text" as const,   full: true  },
  { key: "dialogue", label: "对话/旁白", placeholder: "本镜台词(留空=无)", type: "text" as const,  full: true  },
];

export default function NodeActions({ nodeId, nodeType, nodeTitle, defaultPrompt, refNodes = [], allNodes = [], allConnections = [], allAssets = [], onTaskStart, onClone, onClose }: Props) {
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [modelKey, setModelKey] = useState<string>("");
  const [prompt, setPrompt] = useState<string>(defaultPrompt);
  const [submitting, setSubmitting] = useState(false);
  const [providersErr, setProvidersErr] = useState<string>("");
  const [showFields, setShowFields] = useState(false);
  // 5 字段本地 state — 初值从 defaultPrompt 解析不到,留空,等用户填
  // (更好的做法是 page.tsx 把 node.metadata 一并传过来,但避免接口扩张,先留空)
  const [fields, setFields] = useState<Record<string, string>>({});
  // P1-UX-2: reference-mode picker. "smart" sends all upstream
  // image-type assets; "first_last" sends only the first and
  // last; "none" sends none. Default per node type: video →
  // first_last (matches 小狐狸 chooseSeedanceInputPlan default);
  // image/character/scene/prop/storyboard → none.
  type RefMode = "smart" | "first_last" | "none";
  const defaultRefMode: RefMode = nodeType === "video" ? "first_last" : "none";
  const [refMode, setRefMode] = useState<RefMode>(defaultRefMode);
  const submitErrRef = useRef<string>("");

  // P0-AI-3: @引用 — 从 prompt 中提取所有 @N 并显示对应节点
  // refNodes 已经按 id 排序在 page.tsx 那边做,这里只做解析和渲染
  const usedRefs = (() => {
    const matches = prompt.match(/@(\d+)/g) || [];
    const indices = [...new Set(matches.map((m) => parseInt(m.slice(1))))].sort((a, b) => a - b);
    return indices
      .map((i) => {
        const n = refNodes[i - 1];
        if (!n) return null;
        return { idx: i, id: n.id, title: n.title, type: n.type };
      })
      .filter((x): x is { idx: number; id: string; title: string; type: string } => x !== null);
  })();

  const insertRef = (idx: number) => {
    setPrompt((p) => `${p}${p && !p.endsWith(" ") ? " " : ""}@${idx} `);
  };

  // 加载 provider 列表
  useEffect(() => {
    Providers.list()
      .then((res) => {
        setProviders(res.providers);
        // 默认选第一个匹配 type 的 provider
        const wantType = TYPE_MAP[nodeType] || "image";
        const first = res.providers.find((p) => p.type === wantType);
        if (first) setModelKey(first.key);
      })
      .catch((e) => setProvidersErr(String(e)));
  }, [nodeType]);

  // P1-UX-2: compute the upstream asset list for the current
  // refMode. "Smart" returns every approved/needs_user_review
  // image-type asset attached to upstream nodes; "first_last"
  // returns only the first and last by upstream order;
  // "none" returns [].
  const refAssetList = useMemo<Asset[]>(() => {
    if (refMode === "none") return [];
    // 1) find upstream nodes: connections where to_node_id =
    //    current node. Keep the graph-direction stable.
    const upstreamNodeIds = allConnections
      .filter((c) => c.to_node_id === nodeId)
      .map((c) => c.from_node_id);
    // de-dupe, but preserve order so "first_last" is deterministic
    const seen = new Set<string>();
    const orderedUpstream: string[] = [];
    for (const id of upstreamNodeIds) {
      if (!seen.has(id)) { seen.add(id); orderedUpstream.push(id); }
    }
    if (orderedUpstream.length === 0) return [];
    // 2) only image-type upstream nodes (image / character /
    //    scene / prop / storyboard / style_baseline) — these
    //    are the ones whose assets are useful as references
    const IMAGE_TYPES = new Set([
      "image", "character", "scene", "prop", "storyboard", "style_baseline",
    ]);
    const upstreamNodes = orderedUpstream
      .map((id) => allNodes.find((n) => n.id === id))
      .filter((n): n is CanvasNode => n != null && IMAGE_TYPES.has(n.type));
    // 3) collect assets of those nodes that are usable as
    //    refs (approved or needs_user_review, not draft /
    //    rejected / deprecated)
    const usableStates = new Set(["approved", "needs_user_review"]);
    const all = upstreamNodes.flatMap((n) =>
      allAssets.filter((a) => a.node_id === n.id && usableStates.has(a.state))
    );
    if (refMode === "smart") return all;
    // first_last: first + last (still ordered by upstream order)
    if (all.length === 0) return [];
    return all.length === 1 ? all : [all[0], all[all.length - 1]];
  }, [refMode, allConnections, allNodes, allAssets, nodeId]);

  // 任务轮询 (P0-AI-4 替换为 SSE — 父组件管理 TaskPanel)
  useEffect(() => {}, []); // 保留以避免 hooks 顺序问题

  const filteredProviders = providers.filter((p) => {
    const want = TYPE_MAP[nodeType] || "image";
    return p.type === want;
  });

  // P0-AI-5: 按 vendor 分组用于 optgroup (阿里/火山/豆包/Mock)
  const groupedByVendor = filteredProviders.reduce<Record<string, typeof filteredProviders>>((acc, p) => {
    const k = p.vendor || "other";
    if (!acc[k]) acc[k] = [];
    acc[k].push(p);
    return acc;
  }, {});

  // P0-AI-5: 计算当前选中模型的预计成本
  const selectedProvider = providers.find((p) => p.key === modelKey);
  const estimatedCost = selectedProvider?.cost_rmb ?? 0;
  const estimatedCostLabel = selectedProvider
    ? `≈¥${estimatedCost.toFixed(3)}${
        selectedProvider.cost_unit === "per_image" ? "/张" :
        selectedProvider.cost_unit === "per_5s_video" ? "/5s" :
        selectedProvider.cost_unit === "free" ? " (mock)" : ""
      }`
    : "";

  // P0-AI-5: vendor 友好名
  const VENDOR_LABEL: Record<string, string> = {
    dashscope: "🔥 阿里百炼",
    openai: "OpenAI",
    volces: "🌋 火山",
    mock: "🧪 Mock",
  };

  async function handleGenerate() {
    if (!modelKey) {
      alert("请先选择模型");
      return;
    }
    if (!prompt) {
      alert("prompt 不能为空");
      return;
    }
    if (submitting) return;
    setSubmitting(true);
    submitErrRef.current = "";
    try {
      // P0-AI-2: 5 字段拼到 prompt 末尾(用换行分隔,让 LLM 一眼看到结构)
      const fieldLines = FIELDS
        .map((f) => {
          const v = fields[f.key]?.trim();
          if (!v) return "";
          return `${f.label}: ${v}`;
        })
        .filter(Boolean);
      const finalPrompt = fieldLines.length > 0
        ? `${prompt}\n\n--- 结构化字段 ---\n${fieldLines.join("\n")}`
        : prompt;
      const t = await Generate.start(nodeId, {
        model_key: modelKey,
        prompt: finalPrompt,
        // P1-UX-2: 上游资产 ID 列表(后端 generate_handler
        // 查 storage_key 转 URL 填 ReferenceImages 调 provider)
        ref_assets: refAssetList.map((a) => a.id),
      });
      onTaskStart?.(t);
    } catch (e) {
      submitErrRef.current = String(e);
      alert("生成失败: " + String(e));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      style={{
        position: "fixed",
        bottom: 24,
        left: "50%",
        transform: "translateX(-50%)",
        background: "rgba(20, 20, 28, 0.95)",
        color: "#fff",
        padding: "14px 18px",
        borderRadius: 12,
        boxShadow: "0 8px 32px rgba(0,0,0,0.4)",
        zIndex: 1000,
        minWidth: 540,
        maxWidth: 720,
        fontFamily: "system-ui, -apple-system, sans-serif",
        fontSize: 13,
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
        <div style={{ fontWeight: 600, fontSize: 14 }}>
          🎯 {nodeTitle} ({nodeType})
        </div>
        {/* P1-UX-7: 克隆节点按钮 — 调 onClone,父组件负责
            POST /api/v1/nodes 复用当前节点的 type/title/metadata,
            position 在原位置 +30/+30。 */}
        {onClone && (
          <button
            onClick={onClone}
            title="克隆节点 (复制 type/title/metadata,位置 +30/+30)"
            style={{ background: "transparent", color: "#10b981", border: "none", cursor: "pointer", fontSize: 14, lineHeight: 1, marginRight: 6 }}
          >
            📋
          </button>
        )}
        <button
          onClick={onClose}
          style={{ background: "transparent", color: "#999", border: "none", cursor: "pointer", fontSize: 18, lineHeight: 1 }}
        >
          ×
        </button>
      </div>

      <div style={{ display: "flex", gap: 8, marginBottom: 8 }}>
        <select
          value={modelKey}
          onChange={(e) => setModelKey(e.target.value)}
          style={{ flex: 1, padding: "6px 8px", borderRadius: 4, border: "1px solid #444", background: "#1a1a24", color: "#fff" }}
        >
          {filteredProviders.length === 0 && <option value="">(无匹配模型)</option>}
          {Object.entries(groupedByVendor).map(([vendor, list]) => (
            <optgroup key={vendor} label={VENDOR_LABEL[vendor] || vendor}>
              {list.map((p) => {
                const costHint = p.cost_unit === "free" ? "(免费)" :
                  `~¥${p.cost_rmb.toFixed(3)}${p.cost_unit === "per_image" ? "/张" : p.cost_unit === "per_5s_video" ? "/5s" : ""}`;
                return (
                  <option key={p.key} value={p.key}>
                    {p.model} {costHint}
                  </option>
                );
              })}
            </optgroup>
          ))}
        </select>
        <button
          onClick={handleGenerate}
          disabled={submitting || !modelKey}
          style={{
            padding: "6px 16px",
            background: submitting ? "#555" : "#10b981",
            color: "#fff",
            border: "none",
            borderRadius: 4,
            cursor: submitting ? "wait" : "pointer",
            fontWeight: 600,
            whiteSpace: "nowrap",
          }}
        >
          {submitting ? "提交中..." : "🚀 一键生成"}
        </button>
      </div>

      {/* P0-AI-5: cost 估算提示行 — 选中模型后显示 */}
      {selectedProvider && (
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            marginBottom: 8,
            fontSize: 11,
            color: "#a3a3a3",
            background: "#0f0f17",
            padding: "4px 8px",
            borderRadius: 3,
            border: "1px solid #262626",
          }}
        >
          <span>
            {selectedProvider.vendor} · {selectedProvider.model}
            {selectedProvider.cost_unit === "free" && <span style={{ marginLeft: 6, color: "#10b981" }}>✓ 免成本</span>}
          </span>
          {selectedProvider.cost_unit !== "free" && (
            <span style={{ color: "#fbbf24", fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace" }}>
              {estimatedCostLabel}
            </span>
          )}
        </div>
      )}

      {/* P1-UX-2: 参考模式下拉 + 上游资产预览。video 节点
          默认 first_last,其他默认 none(不传 ref_assets)。 */}
      {(["image", "video", "character", "scene", "prop", "storyboard", "style_baseline"].includes(nodeType)) && (
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            marginBottom: 8,
            fontSize: 11,
            color: "#a3a3a3",
            background: "#0f0f17",
            padding: "4px 8px",
            borderRadius: 3,
            border: "1px solid #262626",
          }}
        >
          <span>📎 参考模式</span>
          <select
            value={refMode}
            onChange={(e) => setRefMode(e.target.value as RefMode)}
            style={{ padding: "3px 6px", borderRadius: 3, border: "1px solid #444", background: "#1a1a24", color: "#fff", fontSize: 11 }}
          >
            <option value="none">不用参考</option>
            <option value="first_last">首尾模式 (首+尾)</option>
            <option value="smart">智能参考 (全部上游)</option>
          </select>
          {refMode !== "none" && (
            <span style={{ color: refAssetList.length > 0 ? "#10b981" : "#f59e0b" }}>
              {refAssetList.length > 0
                ? `→ ${refAssetList.length} 张图`
                : "⚠️ 无上游可用资产"}
            </span>
          )}
        </div>
      )}

      {/* P0-AI-3: @引用图例 — 实时显示 prompt 里的 @N 对应哪个节点 */}
      {refNodes.length > 0 && (
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: 6,
            marginBottom: 6,
            fontSize: 11,
            maxHeight: 60,
            overflowY: "auto",
          }}
        >
          {refNodes.map((n, i) => {
            const idx = i + 1;
            const isUsed = usedRefs.some((u) => u.idx === idx);
            return (
              <span
                key={n.id}
                onClick={() => insertRef(idx)}
                title={`点击插入 @${idx} 到 prompt`}
                style={{
                  cursor: "pointer",
                  padding: "2px 6px",
                  borderRadius: 3,
                  border: "1px solid " + (isUsed ? "#10b981" : "#404040"),
                  background: isUsed ? "#10b98122" : "transparent",
                  color: isUsed ? "#10b981" : "#a3a3a3",
                }}
              >
                @{idx} · {n.title} <span style={{ opacity: 0.5 }}>({n.type})</span>
              </span>
            );
          })}
        </div>
      )}

      {/* P0-AI-3: 当前引用的节点详情 */}
      {usedRefs.length > 0 && (
        <div style={{ fontSize: 10, color: "#737373", marginBottom: 4 }}>
          引用中:
          {usedRefs.map((r) => (
            <span key={r.idx} style={{ marginLeft: 6, color: "#10b981" }}>
              @{r.idx}={r.id.slice(0, 8)}
            </span>
          ))}
        </div>
      )}

      <textarea
        value={prompt}
        onChange={(e) => setPrompt(e.target.value)}
        placeholder="prompt (回车换行,空 = 节点默认)"
        rows={2}
        style={{
          width: "100%",
          padding: "6px 8px",
          borderRadius: 4,
          border: "1px solid #444",
          background: "#1a1a24",
          color: "#fff",
          fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
          fontSize: 12,
          resize: "vertical",
        }}
      />

      {/* P0-AI-2: 5 字段折叠面板 — 默认收起,展开后输入结构化信息 */}
      <div style={{ marginTop: 8 }}>
        <button
          onClick={() => setShowFields((s) => !s)}
          style={{
            background: "transparent",
            color: "#10b981",
            border: "1px solid #10b98133",
            borderRadius: 3,
            padding: "3px 8px",
            fontSize: 11,
            cursor: "pointer",
            display: "flex",
            alignItems: "center",
            gap: 4,
          }}
        >
          {showFields ? "▼" : "▶"} 5 字段结构化输入 (P0-AI-2)
          {Object.values(fields).some((v) => v?.trim()) && (
            <span style={{ color: "#fbbf24" }}>· 已填 {Object.values(fields).filter((v) => v?.trim()).length}/5</span>
          )}
        </button>
        {showFields && (
          <div style={{ marginTop: 6, padding: 8, background: "#0f0f17", borderRadius: 4, border: "1px solid #262626" }}>
            {FIELDS.map((f) => (
              <div key={f.key} style={{ marginBottom: 6 }}>
                <label style={{ display: "block", fontSize: 10, color: "#a3a3a3", marginBottom: 2 }}>
                  {f.label}
                </label>
                {f.full ? (
                  <textarea
                    value={fields[f.key] || ""}
                    onChange={(e) => setFields((prev) => ({ ...prev, [f.key]: e.target.value }))}
                    placeholder={f.placeholder}
                    rows={2}
                    style={{
                      width: "100%",
                      padding: "4px 6px",
                      borderRadius: 3,
                      border: "1px solid #333",
                      background: "#1a1a24",
                      color: "#fff",
                      fontSize: 11,
                      fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
                      resize: "vertical",
                    }}
                  />
                ) : (
                  <input
                    type={f.type}
                    value={fields[f.key] || ""}
                    onChange={(e) => setFields((prev) => ({ ...prev, [f.key]: e.target.value }))}
                    placeholder={f.placeholder}
                    style={{
                      width: "100%",
                      padding: "4px 6px",
                      borderRadius: 3,
                      border: "1px solid #333",
                      background: "#1a1a24",
                      color: "#fff",
                      fontSize: 11,
                    }}
                  />
                )}
              </div>
            ))}
            <div style={{ fontSize: 10, color: "#737373", marginTop: 4 }}>
              💡 这些字段在生成时会拼到 prompt 末尾(用换行分隔),LLM 看到结构化信息后输出更可控
            </div>
          </div>
        )}
      </div>

      {providersErr && (
        <div style={{ marginTop: 8, color: "#f87171", fontSize: 11 }}>provider 加载失败: {providersErr}</div>
      )}
    </div>
  );
}
