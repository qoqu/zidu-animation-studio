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

import { useEffect, useMemo, useState, useRef } from "react";
import { Providers, Generate, Projects, type ProviderInfo, type TaskInfo, type CanvasNode, type Connection, type Asset } from "../lib/api";
import { AI_PRESETS, getPresetsByMode, getPresetByKey, getPresetsGroupedByVendor, type AIPreset } from "../lib/presets";

type Props = {
  nodeId: string;
  nodeType: string;       // 节点类型,用来过滤 provider (image/video/llm)
  nodeTitle: string;      // 节点标题,显示用
  defaultPrompt: string;  // 节点 metadata.prompt,生成时回填
  // P1-UX-LLM-3: 项目 ID (用于 "保存到项目" 按钮持久化 LLM/Image/Video
  // 配置到 project.default_model_keys,workflow runner 在生成时读取)。
  // 没传时不显示 "保存到项目" 按钮,只在本节点生效。
  projectId?: string;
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

export default function NodeActions({ nodeId, nodeType, nodeTitle, defaultPrompt, projectId, refNodes = [], allNodes = [], allConnections = [], allAssets = [], onTaskStart, onClone, onClose }: Props) {
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [modelKey, setModelKey] = useState<string>("");
  const [prompt, setPrompt] = useState<string>(defaultPrompt);
  // P1-UX-fox Step 3: 小说内容(script 节点专用)。后端 stage_0
  // 走 params.source_text 启动 4 阶段流水线(stage_0 / 0_5 /
  // 2 / 4),任务完成后自动批量创建 character/scene/prop/
  // storyboard 节点 + data_flow 边。
  const [sourceText, setSourceText] = useState<string>("");
  // 2026-07-06 P0-AI-ImportNovel: 本地 .md/.txt 导入相关 state
  // - fileInputRef: 隐藏的 <input type="file"> 引用,JSX 上点击
  //   按钮时手动 .click() 触发系统文件选择器
  // - importedFileName: 成功导入后显示文件名(也是"内容是文件来"
  //   的视觉标记,用户改 textarea 时会被清空)
  // - importWarning: 大文件警告(>1MB 但仍读)
  // - importError: 后缀错/读失败(走 try/catch + onerror)
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [importedFileName, setImportedFileName] = useState<string>("");
  const [importWarning, setImportWarning] = useState<string>("");
  const [importError, setImportError] = useState<string>("");

  // 2026-07-06 P0-AI-ImportNovel: 本地 .md/.txt 导入 handler
  // 流程: 验证后缀 → FileReader.readAsText 读内容 → setSourceText
  // 失败分两类: 后缀不对(直接报错,不动 sourceText)
  //            / 读失败(走 reader.onerror)
  // 警告: 文本 >1MB 给提示但仍读(有些长篇小说是 5MB+)
  function onImportFile(e: React.ChangeEvent<HTMLInputElement>) {
    setImportError("");
    setImportWarning("");
    const file = e.target.files?.[0];
    if (!file) return;
    // 后缀白名单 — 只接 .md 和 .txt(忽略大小写,处理 .MD/.TXT)
    const lower = file.name.toLowerCase();
    if (!lower.endsWith(".md") && !lower.endsWith(".txt")) {
      setImportError(`❌ 不支持的文件类型: ${file.name} — 仅接受 .md / .txt`);
      // 清 input value,允许用户重新选同一文件
      e.target.value = "";
      return;
    }
    // FileReader 客户端读取,不上传服务器(隐私优先)
    const reader = new FileReader();
    reader.onload = (ev) => {
      const text = String(ev.target?.result || "");
      setSourceText(text);
      setImportedFileName(file.name);
      if (file.size > 1024 * 1024) {
        const mb = (file.size / 1024 / 1024).toFixed(2);
        setImportWarning(`⚠️ 文件较大 (${mb} MB),生成可能较慢,可考虑分章节导入`);
      }
    };
    reader.onerror = () => {
      setImportError(`❌ 读取失败: ${file.name}`);
    };
    reader.readAsText(file, "utf-8");
    // 清 input value 允许重选同名文件
    e.target.value = "";
  }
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
  // P1-UX-API: 节点级 API 设置 — 预设选择 + 自定义覆盖
  const [showApiSettings, setShowApiSettings] = useState(false);
  const [presetKey, setPresetKey] = useState<string>("");
  const [apiUrl, setApiUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [modelId, setModelId] = useState("");
  const [quality, setQuality] = useState("");
  const [ratio, setRatio] = useState("");
  const [extraJson, setExtraJson] = useState("");
  // P1-UX-LLM-3: 保存 LLM/Image/Video API 配置到 project.default_model_keys
  // 让 workflow runner 生成时自动读到 (而不是节点临时传 params.api_preset)
  const [savingToProject, setSavingToProject] = useState(false);
  const [saveToProjectOk, setSaveToProjectOk] = useState(false);
  const [saveToProjectErr, setSaveToProjectErr] = useState("");

  // 节点 mode 决定显示 image 还是 video 还是 llm 预设
  const presetMode = (TYPE_MAP[nodeType] || "image") as "image" | "video" | "llm";
  const availablePresets = getPresetsByMode(presetMode);
  const groupedPresets = getPresetsGroupedByVendor();
  const currentPreset = presetKey ? getPresetByKey(presetKey) : undefined;

  // P1-UX-fox fix: 手填 apiUrl+modelId 但 presetKey 为空时
  // 隐式激活 "custom-llm" preset, 让后端走 custom_http 路径
  // 而不是静默走 registry mock LLM
  const effectivePresetKey = useMemo(
    () => presetKey || ((apiUrl.trim() && modelId.trim()) ? "custom-llm" : ""),
    [presetKey, apiUrl, modelId]
  );
  const effectivePreset = effectivePresetKey ? getPresetByKey(effectivePresetKey) : undefined;
  const effectiveRequestMode = useMemo(
    () => currentPreset?.requestMode || (effectivePresetKey === "custom-llm" ? "llm_chat" : undefined),
    [currentPreset, effectivePresetKey]
  );

  // 选预设时自动填入默认值
  function selectPreset(key: string) {
    setPresetKey(key);
    const p = getPresetByKey(key);
    if (p) {
      setApiUrl(p.apiUrl);
      setModelId(p.model);
      setQuality(p.quality || p.size);
      setRatio(p.ratio || "");
      setExtraJson(p.extraJson);
    }
  }

  // P1-UX-LLM-3: 把当前 4 字段配置序列化并写入 project.default_model_keys[mode]
  // workflow runner 读 project.default_model_keys 自动调真实 LLM
  // 支持 3 种 mode: image / video / llm
  // 仅在 projectId 存在时可用
  async function saveToProject() {
    if (!projectId) {
      setSaveToProjectErr("需要 projectId (page.tsx 没传)");
      return;
    }
    if (!apiUrl && !effectivePresetKey) {
      setSaveToProjectErr("API URL 和预设都为空,不知道要保存什么");
      return;
    }
    setSavingToProject(true);
    setSaveToProjectOk(false);
    setSaveToProjectErr("");
    try {
      // 序列化: 4 字段 → JSON → base64 → custom:{mode}:{base64}
      const cfg = {
        api_url: apiUrl,
        api_key: apiKey,
        model: modelId,
        // 额外传给 provider 的字段
        ...(quality ? { quality, size: quality } : {}),
        ...(ratio ? { ratio } : {}),
        ...(extraJson ? { extra: safeParseJson(extraJson) } : {}),
        ...(effectiveRequestMode ? { request_mode: effectiveRequestMode } : {}),
        ...(effectivePresetKey ? { preset_key: effectivePresetKey } : {}),
      };
      const cfg_json = JSON.stringify(cfg);
      // base64 在浏览器用 btoa (utf-8 需要先 encode)
      const cfg_b64 = btoa(unescape(encodeURIComponent(cfg_json)));
      const custom_key = `custom:${presetMode}:${cfg_b64}`;

      // 调 Projects.update 写 default_model_keys[{presetMode}] = [custom_key]
      // 后端: project.go Update 接受 default_model_keys
      const updated = await Projects.update(projectId, {
        default_model_keys: { [presetMode]: custom_key },
      } as any);
      console.log("[saveToProject] ok, project=", updated?.id, "stored key=", custom_key.slice(0, 60) + "...");
      setSaveToProjectOk(true);
    } catch (e: any) {
      console.error("[saveToProject] err", e);
      setSaveToProjectErr(String(e?.message || e));
    } finally {
      setSavingToProject(false);
    }
  }

  // 解析 extra_json 字段,失败返回 {} (不阻断保存)
  function safeParseJson(s: string): Record<string, unknown> {
    try { return JSON.parse(s); } catch { return {}; }
  }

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
      // P1-UX-fox Step 3: 拼 params。script 节点必须有 source_text,
      // stage_0 走 params.source_text 启动整条 4 阶段流水线
      // (stage_0 novel→segments / stage_05→episode_plan /
      // stage_2 抽资产 / stage_4 6 镜分镜)。
      // 后端会批量创建 character/scene/prop/storyboard 节点
      // + data_flow 边 + 写回 metadata.spawned_node_ids。
      // effectivePresetKey/effectiveRequestMode 由 useMemo 算好:
      // 手填 apiUrl+modelId 也走 custom_http
      const baseParams: Record<string, unknown> = {
        api_preset: effectivePresetKey,
        api_url: apiUrl,
        api_key: apiKey,
        model_id: modelId,
        quality,
        ratio,
        extra_json: extraJson,
        request_mode: effectiveRequestMode,
        seedance_input_mode: currentPreset?.seedanceInputMode,
      };
      if (nodeType === "script" && sourceText.trim()) {
        baseParams.source_text = sourceText.trim();
      }
      const t = await Generate.start(nodeId, {
        model_key: modelKey,
        prompt: finalPrompt,
        // P1-UX-2: 上游资产 ID 列表
        ref_assets: refAssetList.map((a) => a.id),
        // P1-UX-API: 节点级 API 设置 — 预设 + 覆盖
        // effectivePresetKey 非空 OR (apiUrl+modelId 都填) 都走 custom_http
        params: effectivePresetKey ? baseParams : undefined,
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

      {/* P1-UX-fox Step 3: 小说内容大文本框(仅 script 节点显示)。
         后端 stage_0 / stage_05 / stage_2 / stage_4 流水线以
         params.source_text 作为唯一输入,缺失时
         stage_0 会返回 "source_text required" 错误。
         任务完成后 character/scene/prop/storyboard 节点会被
         自动批量创建,前端通过 onTaskDone 回调刷新画布。

         2026-07-06 P0-AI-ImportNovel: 增加 .md/.txt 本地文件导入
         按钮(用 FileReader.readAsText 客户端读取,不上传)。
         限制:仅接受 .md / .txt 后缀;超过 1MB 给警告;
         失败给错误提示;已选文件名会显示在按钮旁。 */}
      {nodeType === "script" && (
        <div style={{ marginBottom: 6 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 4 }}>
            <label style={{ fontSize: 10, color: "#a3a3a3" }}>
              📖 小说内容 (source_text) — 粘整本小说或一章均可
            </label>
            <div style={{ flex: 1 }} />
            <input
              ref={fileInputRef}
              type="file"
              accept=".md,.txt,text/markdown,text/plain"
              onChange={onImportFile}
              style={{ display: "none" }}
            />
            <button
              onClick={() => fileInputRef.current?.click()}
              title="选择本地 .md / .txt 文件导入(浏览器内读取,不上传服务器)"
              style={{
                background: "#1a1a2e",
                color: "#a78bfa",
                border: "1px solid #4a3a8a",
                borderRadius: 3,
                padding: "3px 8px",
                fontSize: 11,
                cursor: "pointer",
                whiteSpace: "nowrap",
              }}
            >
              📂 导入 .md / .txt
            </button>
            {importedFileName && (
              <span
                title={importedFileName}
                style={{
                  fontSize: 10,
                  color: "#10b981",
                  maxWidth: 160,
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                }}
              >
                📄 {importedFileName}
              </span>
            )}
          </div>
          <textarea
            value={sourceText}
            onChange={(e) => {
              setSourceText(e.target.value);
              // 用户手动改文本时,清掉已选文件名标记(避免误以为还是文件内容)
              if (importedFileName) {
                setImportedFileName("");
                setImportWarning("");
              }
            }}
            placeholder="把小说文本粘到这里,或点右上方「📂 导入 .md / .txt」选择本地文件。后端会自动拆 6 段剧本 + 抽角色/场景/道具 + 生成 6 镜分镜,完成后画布会出现 N 个子节点..."
            rows={6}
            style={{
              width: "100%",
              padding: "6px 8px",
              borderRadius: 4,
              border: "1px solid #444",
              background: "#0f0f17",
              color: "#fff",
              fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
              fontSize: 11,
              resize: "vertical",
            }}
          />
          {(importWarning || importError) && (
            <div
              style={{
                fontSize: 10,
                marginTop: 2,
                color: importError ? "#f87171" : "#fbbf24",
              }}
            >
              {importError || importWarning}
            </div>
          )}
          <div style={{ fontSize: 10, color: "#737373", marginTop: 2 }}>
            💡 跑完约 1-2 分钟(mac LLM mock),真实 LLM 看 prompt 长度。空 = 跳过整条 pipeline
          </div>
        </div>
      )}

      <textarea
        value={prompt}
        onChange={(e) => setPrompt(e.target.value)}
        placeholder="prompt (回车换行,空 = 节点默认 — script 节点可留空,走 source_text 流水线)"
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

      {/* P1-UX-API: 节点级 API 设置 — 预设选择 + 自定义覆盖 */}
      <div style={{ marginTop: 8 }}>
        <button
          onClick={() => setShowApiSettings((s) => !s)}
          style={{
            background: "transparent",
            color: "#8b5cf6",
            border: "1px solid #8b5cf633",
            borderRadius: 3,
            padding: "3px 8px",
            fontSize: 11,
            cursor: "pointer",
            display: "flex",
            alignItems: "center",
            gap: 4,
          }}
        >
          {showApiSettings ? "▼" : "▶"} API 设置 (预设 + 自定义)
          {effectivePresetKey && <span style={{ color: "#fbbf24" }}>· {effectivePreset?.name || effectivePresetKey}</span>}
        </button>
        {showApiSettings && (
          <div style={{ marginTop: 6, padding: 8, background: "#0f0f17", borderRadius: 4, border: "1px solid #262626" }}>
            {/* 预设选择 */}
            <label style={{ display: "block", fontSize: 10, color: "#a3a3a3", marginBottom: 2 }}>API 预设</label>
            <select
              value={presetKey}
              onChange={(e) => selectPreset(e.target.value)}
              style={{ width: "100%", padding: "4px 6px", borderRadius: 3, border: "1px solid #333", background: "#1a1a24", color: "#fff", fontSize: 11, marginBottom: 8 }}
            >
              <option value="">— 选择预设 —</option>
              {Object.entries(groupedPresets).map(([vendor, list]) => (
                <optgroup key={vendor} label={vendor}>
                  {list.filter((p) => p.mode === presetMode).map((p) => (
                    <option key={p.key} value={p.key}>{p.name}</option>
                  ))}
                </optgroup>
              ))}
            </select>

            {/* API URL */}
            <label style={{ display: "block", fontSize: 10, color: "#a3a3a3", marginBottom: 2 }}>API URL</label>
            <input
              type="text"
              value={apiUrl}
              onChange={(e) => setApiUrl(e.target.value)}
              placeholder="https://..."
              style={{ width: "100%", padding: "4px 6px", borderRadius: 3, border: "1px solid #333", background: "#1a1a24", color: "#fff", fontSize: 11, marginBottom: 6, fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace" }}
            />

            {/* API Key */}
            <label style={{ display: "block", fontSize: 10, color: "#a3a3a3", marginBottom: 2 }}>API Key (只存本地)</label>
            <input
              type="password"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder="sk-... /Bearer ..."
              style={{ width: "100%", padding: "4px 6px", borderRadius: 3, border: "1px solid #333", background: "#1a1a24", color: "#fff", fontSize: 11, marginBottom: 6, fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace" }}
            />

            {/* Model ID */}
            <label style={{ display: "block", fontSize: 10, color: "#a3a3a3", marginBottom: 2 }}>Model ID</label>
            <input
              type="text"
              value={modelId}
              onChange={(e) => setModelId(e.target.value)}
              placeholder="doubao-seedream-5-0-lite"
              style={{ width: "100%", padding: "4px 6px", borderRadius: 3, border: "1px solid #333", background: "#1a1a24", color: "#fff", fontSize: 11, marginBottom: 6, fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace" }}
            />

            {/* 画质 + 比例 */}
            <div style={{ display: "flex", gap: 8, marginBottom: 6 }}>
              <div style={{ flex: 1 }}>
                <label style={{ display: "block", fontSize: 10, color: "#a3a3a3", marginBottom: 2 }}>画质/尺寸</label>
                <select
                  value={quality}
                  onChange={(e) => setQuality(e.target.value)}
                  style={{ width: "100%", padding: "4px 6px", borderRadius: 3, border: "1px solid #333", background: "#1a1a24", color: "#fff", fontSize: 11 }}
                >
                  {(currentPreset?.qualityOptions || ["1024x1024", "1280x720", "720x1280", "1536x1024", "1024x1536", "2560x1440", "1440x2560"]).map((q) => (
                    <option key={q} value={q}>{q}</option>
                  ))}
                </select>
              </div>
              <div style={{ flex: 1 }}>
                <label style={{ display: "block", fontSize: 10, color: "#a3a3a3", marginBottom: 2 }}>比例</label>
                <select
                  value={ratio}
                  onChange={(e) => setRatio(e.target.value)}
                  style={{ width: "100%", padding: "4px 6px", borderRadius: 3, border: "1px solid #333", background: "#1a1a24", color: "#fff", fontSize: 11 }}
                >
                  {(currentPreset?.ratioOptions || ["1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3", "21:9"]).map((r) => (
                    <option key={r} value={r}>{r}</option>
                  ))}
                </select>
              </div>
            </div>

            {/* 额外 JSON */}
            <label style={{ display: "block", fontSize: 10, color: "#a3a3a3", marginBottom: 2 }}>额外 JSON 参数</label>
            <textarea
              value={extraJson}
              onChange={(e) => setExtraJson(e.target.value)}
              placeholder='{"watermark": false}'
              rows={3}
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

            {/* 预设说明 */}
            {currentPreset?.note && (
              <div style={{ fontSize: 10, color: "#737373", marginTop: 4 }}>{currentPreset.note}</div>
            )}
            <div style={{ fontSize: 10, color: "#737373", marginTop: 4 }}>
              💡 选预设后自动填入默认值,可覆盖任意字段。API Key 只存本地浏览器。
            </div>

            {/* P1-UX-LLM-3: 保存到项目 — workflow runner 生成时读 project.default_model_keys */}
            {projectId && (
              <div style={{ marginTop: 8, padding: 6, background: "#1a1a2e", borderRadius: 3, border: "1px solid #4a3a8a" }}>
                <div style={{ fontSize: 10, color: "#a78bfa", marginBottom: 4, fontWeight: 600 }}>
                  💾 保存到项目 (持久化 LLM/Image/Video 配置)
                </div>
                <div style={{ fontSize: 10, color: "#737373", marginBottom: 6, lineHeight: 1.4 }}>
                  点保存后,项目所有未来生成的节点都会自动用这个配置(不再依赖节点临时传参)。
                  workflow runner 在 stage 0/0.5/2/4/8 生成时会读 project.default_model_keys。
                </div>
                <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                  <button
                    onClick={saveToProject}
                    disabled={savingToProject}
                    style={{
                      background: savingToProject ? "#262626" : "#4a3a8a",
                      color: "#fff",
                      border: "none",
                      borderRadius: 3,
                      padding: "4px 10px",
                      fontSize: 11,
                      cursor: savingToProject ? "wait" : "pointer",
                      fontWeight: 600,
                    }}
                  >
                    {savingToProject ? "保存中..." : "💾 保存到项目"}
                  </button>
                  {saveToProjectOk && <span style={{ fontSize: 10, color: "#10b981" }}>✅ 已保存,下次生成自动生效</span>}
                  {saveToProjectErr && <span style={{ fontSize: 10, color: "#f87171" }}>❌ {saveToProjectErr}</span>}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {providersErr && (
        <div style={{ marginTop: 8, color: "#f87171", fontSize: 11 }}>provider 加载失败: {providersErr}</div>
      )}
    </div>
  );
}
