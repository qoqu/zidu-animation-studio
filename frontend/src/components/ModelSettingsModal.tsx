"use client";

/**
 * ModelSettingsModal.tsx — 抄小狐狸画布 (D:\Desktop\小狐狸画布)
 * 两栏 AI 接入设置弹窗.
 *
 * 2026-07-14 P2-AISettings-Revived:
 *   - 左栏: 模型预设列表 (47 个内置 preset + 用户自加)
 *   - 右栏: 当前接入参数 8 字段 (模型类型 / 请求模式 / API URL /
 *           API Key / Model ID / 画质 / 比例 / 额外 JSON)
 *   - 高级用户: 自己写接入代码 (可折叠)
 *   - Seedance 视频: 参考模式 (reference / first_last)
 *   - 底部按钮: 保存 AI 设置 / 测试请求 / 关闭
 *   - 左栏底部: 打开 API Key 管理 (弹 APIKeyManager) + 文档外链
 *
 * 内置 preset 的 mode / request_mode 字段在右侧禁用 (锁死),
 * 但 URL / Model / Quality / Ratio / ExtraJson 可改 (跟小狐狸
 * 一致).  自加 (userCreated) 的 preset 所有字段可改.
 *
 * 保存:  把右栏 8 字段写到 `project.default_model_keys[type]`
 *        (向后兼容) + 新 `project.ai_settings[type]` 结构 (本次新增).
 *        后端 `generate_handler.runGenerate` 优先读 ai_settings.
 * 测试:  POST /api/v1/providers/test, 30s 超时, 返回 ok/latency/status.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { APIKeyManager, readStoredApiKeys, type StoredApiKey } from "./APIKeyManager";

// ── 类型定义 ──────────────────────────────────────────────────

type Mode = "image" | "video" | "text";
type RequestMode =
  | "image_generation"
  | "video_task"
  | "agnes_image_generation"
  | "agnes_video_task"
  | "ai666_video_task"
  | "llm_chat"
  | "custom";

interface Preset {
  key: string;
  name: string;
  mode: Mode;
  requestMode: RequestMode;
  apiUrl: string;
  model: string;
  quality?: string;
  ratio?: string;
  extraJson?: string;
  notes?: string;
  userCreated?: boolean;
}

interface AISettings {
  mode: Mode;
  requestMode: RequestMode;
  userModelName: string;
  apiUrl: string;
  apiKey: string;
  model: string;
  quality: string;
  ratio: string;
  extraJson: string;
  seedanceInputMode: "reference" | "first_last";
  customCode: string;
  presetKey: string;
  // preset_key 是后端 snake_case 别名, 前后端互转用
  preset_key?: string;
}

interface ProjectDTO {
  id: string;
  default_model_keys?: Record<string, string>;
  // ai_settings values come from the backend in snake_case
  // (api_key / api_url / request_mode / ...). The modal's
  // AISettings is camelCase for ergonomic React state. The
  // helpers in this file bridge the two.
  ai_settings?: Record<string, unknown>;
}

interface Props {
  projectId: string;
  onClose: () => void;
}

// ── 内置预设 (抄小狐狸画布 47 个) ──────────────────────────────
// 注: 实际运行中通过 fetch('/api/v1/provider-presets') 拉取, 这里
// 写死一份兜底, 后端 500 时降级使用.
const FALLBACK_PRESETS: Preset[] = [
  // Agnes
  { key: "agnes-image-2-flash", name: "Agnes Image 2.0 Flash", mode: "image", requestMode: "agnes_image_generation", apiUrl: "https://apihub.agnes-ai.com/api/agnes/images/generations", model: "agnes-image-2.0-flash", notes: "Agnes 图片预设: 偏复杂场景/高信息密度文生图, 也支持携带参考图做图生图. 默认走本地代理, 填 Agnes API Key 即可." },
  { key: "agnes-video-v2", name: "Agnes Video V2.0", mode: "video", requestMode: "agnes_video_task", apiUrl: "https://apihub.agnes-ai.com/v1/videos", model: "agnes-video-v2.0", notes: "Agnes 视频预设: 支持文生视频、图生视频、多图/关键帧工作流; 会自动轮询任务结果. 默认走本地代理." },
  // 火山方舟 (AI X 平台)
  { key: "volces-gpt-image-2", name: "AI X 平台 gpt-image-2", mode: "image", requestMode: "image_generation", apiUrl: "https://ark.cn-beijing.volces.com/api/v3/images/generations", model: "gpt-image-2" },
  { key: "volces-jimeng-4.0", name: "AI X 平台 即梦 jimeng-4.0", mode: "image", requestMode: "image_generation", apiUrl: "https://ark.cn-beijing.volces.com/api/v3/images/generations", model: "jimeng-4.0" },
  { key: "volces-jimeng-4.5", name: "AI X 平台 即梦 jimeng-4.5", mode: "image", requestMode: "image_generation", apiUrl: "https://ark.cn-beijing.volces.com/api/v3/images/generations", model: "jimeng-4.5" },
  { key: "volces-doubao-seedream-5-lite", name: "AI X 平台 doubao-seedream-5-0-lite (图)", mode: "image", requestMode: "image_generation", apiUrl: "https://ark.cn-beijing.volces.com/api/v3/images/generations", model: "doubao-seedream-5-0-lite" },
  { key: "volces-doubao-seedance-lite-i2v", name: "AI X 平台 doubao-seedance-lite-i2v (视频)", mode: "video", requestMode: "video_task", apiUrl: "https://ark.cn-beijing.volces.com/api/v3/videos", model: "doubao-seedance-lite-i2v" },
  { key: "volces-doubao-seedance-pro", name: "AI X 平台 doubao-seedance-pro (视频)", mode: "video", requestMode: "video_task", apiUrl: "https://ark.cn-beijing.volces.com/api/v3/videos", model: "doubao-seedance-pro" },
  { key: "volces-wan2.5-t2v", name: "AI X 平台 wan2.5-t2v (视频)", mode: "video", requestMode: "video_task", apiUrl: "https://ark.cn-beijing.volces.com/api/v3/videos", model: "wan2.5-t2v" },
  { key: "volces-wan2.2-i2v-flash", name: "AI X 平台 wan2.2-i2v-flash (图生视频)", mode: "video", requestMode: "video_task", apiUrl: "https://ark.cn-beijing.volces.com/api/v3/videos", model: "wan2.2-i2v-flash" },
  // DashScope
  { key: "dashscope-qwen-image-plus", name: "DashScope qwen-image-plus (图)", mode: "image", requestMode: "image_generation", apiUrl: "https://dashscope.aliyuncs.com/api/v1/services/aigc/text2image/image-synthesis", model: "qwen-image-plus" },
  { key: "dashscope-wan2.2-t2v", name: "DashScope wan2.2-t2v (视频)", mode: "video", requestMode: "video_task", apiUrl: "https://dashscope.aliyuncs.com/api/v1/services/aigc/video-generation/video-synthesis", model: "wan2.2-t2v" },
  { key: "dashscope-qwen3.7-plus", name: "DashScope qwen3.7-plus (LLM)", mode: "text", requestMode: "llm_chat", apiUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions", model: "qwen3.7-plus" },
  // 其他
  { key: "ai666-video", name: "AI 666 (火山第三方代理视频)", mode: "video", requestMode: "ai666_video_task", apiUrl: "https://ai666.example.com/v1/videos", model: "ai666-default" },
  { key: "custom", name: "+ 自定义 (用户填全部)", mode: "image", requestMode: "image_generation", apiUrl: "", model: "" },
];

// 请求模式下拉选项
const REQUEST_MODE_OPTIONS: { value: RequestMode; label: string }[] = [
  { value: "image_generation", label: "图片生成 (image_generation)" },
  { value: "video_task", label: "视频任务 (video_task, 自动轮询)" },
  { value: "agnes_image_generation", label: "Agnes 图片风格" },
  { value: "agnes_video_task", label: "Agnes 视频任务风格" },
  { value: "ai666_video_task", label: "AI 666 视频任务风格" },
  { value: "llm_chat", label: "LLM 聊天 (OpenAI 兼容)" },
  { value: "custom", label: "高级自定义代码" },
];

// 能力 (跟 backend capabilityForNodeType 对齐)
const CAPABILITY_TYPES = ["llm", "image", "video"] as const;
type Capability = (typeof CAPABILITY_TYPES)[number];

const CAPABILITY_LABEL: Record<Capability, string> = {
  llm: "LLM / 文本",
  image: "图片生成",
  video: "视频生成",
};

// ── 主组件 ──────────────────────────────────────────────────────

export function ModelSettingsModal({ projectId, onClose }: Props) {
  const router = useRouter();
  const [project, setProject] = useState<ProjectDTO | null>(null);
  const [presets, setPresets] = useState<Preset[]>(FALLBACK_PRESETS);
  const [activeCap, setActiveCap] = useState<Capability>("image");
  const [activePresetKey, setActivePresetKey] = useState<string>("custom");
  const [settings, setSettings] = useState<AISettings>(emptySettings());
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ ok: boolean; latency_ms: number; error?: string; output?: string } | null>(null);
  const [showKeyMgr, setShowKeyMgr] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [storedKeys, setStoredKeys] = useState<StoredApiKey[]>([]);

  // 加载项目 + 预设
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [pRes, presetRes] = await Promise.all([
          fetch(`/api/v1/projects/${encodeURIComponent(projectId)}`),
          fetch("/api/v1/provider-presets").catch(() => null),
        ]);
        if (cancelled) return;
        if (pRes.ok) {
          const p = (await pRes.json()) as ProjectDTO;
          setProject(p);
          // 默认选 image, 找 image 类型下第一个有 key 的
          const cap = (["image", "video", "llm"] as Capability[]).find(
            (c) => {
              const entry = p.ai_settings?.[c] as { preset_key?: string } | undefined;
              return !!entry?.preset_key;
            }
          ) ?? "image";
          setActiveCap(cap);
          const rawEntry = p.ai_settings?.[cap] as Record<string, unknown> | undefined;
          if (rawEntry) {
            const fromSettings = aiSettingsFromBackend(rawEntry);
            setSettings(fromSettings);
            setActivePresetKey(fromSettings.presetKey || "custom");
          } else {
            const fromKey = p.default_model_keys?.[cap];
            if (fromKey && fromKey.startsWith("preset:")) {
              const name = fromKey.slice("preset:".length);
              setActivePresetKey(name);
            }
          }
        }
        if (presetRes && presetRes.ok) {
          const j = (await presetRes.json()) as { presets: Preset[] };
          if (j.presets?.length) setPresets(j.presets);
        }
        setStoredKeys(readStoredApiKeys());
      } catch (e) {
        // 兜底保留 fallback
        console.error("[ModelSettings] load failed:", e);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  // 当前 capability 下的 settings (init 后回填)
  useEffect(() => {
    if (!project) return;
    const rawEntry = project.ai_settings?.[activeCap] as Record<string, unknown> | undefined;
    if (rawEntry) {
      const fromSettings = aiSettingsFromBackend(rawEntry);
      setSettings(fromSettings);
      setActivePresetKey(fromSettings.presetKey || "custom");
    } else {
      setSettings(emptySettings());
      setActivePresetKey("custom");
    }
    setTestResult(null);
  }, [activeCap, project]);

  // 当前 activePreset
  const activePreset = useMemo(
    () => presets.find((p) => p.key === activePresetKey) ?? null,
    [presets, activePresetKey]
  );
  const isBuiltin = !!activePreset && !activePreset.userCreated;

  // preset 变化 → 预填右栏
  function applyPresetToForm(p: Preset | null) {
    if (!p) {
      setSettings(emptySettings());
      return;
    }
    setSettings((s) => ({
      ...s,
      mode: p.mode,
      requestMode: p.requestMode,
      apiUrl: p.apiUrl,
      model: p.model,
      quality: p.quality ?? s.quality,
      ratio: p.ratio ?? s.ratio,
      extraJson: p.extraJson ?? s.extraJson,
      presetKey: p.key,
    }));
  }

  function selectPreset(key: string) {
    setActivePresetKey(key);
    const p = presets.find((x) => x.key === key) ?? null;
    applyPresetToForm(p);
    setTestResult(null);
  }

  // 一键应用 vendor 的 key (来自 APIKeyManager)
  function applyStoredKey(vendor: string) {
    const k = storedKeys.find((s) => s.vendor === vendor);
    if (k) {
      setSettings((s) => ({ ...s, apiKey: k.apiKey }));
    }
  }

  // 保存
  async function handleSave() {
    if (!project) return;
    setSaving(true);
    setTestResult(null);
    try {
      const backendEntry = aiSettingsToBackend(settings, activePreset?.key ?? activePresetKey);
      const next: ProjectDTO = {
        ...project,
        ai_settings: {
          ...(project.ai_settings ?? {}),
          [activeCap]: backendEntry,
        },
        default_model_keys: {
          ...(project.default_model_keys ?? {}),
          [activeCap]: `preset:${activePreset?.key ?? activePresetKey}`,
        },
      };
      const res = await fetch(`/api/v1/projects/${encodeURIComponent(projectId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          default_model_keys: next.default_model_keys,
          ai_settings: next.ai_settings,
        }),
      });
      if (res.ok) {
        setProject(next);
      } else {
        const t = await res.text();
        alert("保存失败: " + t);
      }
    } catch (e) {
      alert("保存失败: " + (e instanceof Error ? e.message : String(e)));
    } finally {
      setSaving(false);
    }
  }

  // 测试请求
  async function handleTest() {
    setTesting(true);
    setTestResult(null);
    try {
      const res = await fetch("/api/v1/providers/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          api_url: settings.apiUrl,
          api_key: settings.apiKey,
          model: settings.model,
          request_mode: settings.requestMode,
          quality: settings.quality,
          ratio: settings.ratio,
          extra_json: settings.extraJson,
          seedance_input_mode: settings.seedanceInputMode,
          mode: settings.mode,
        }),
      });
      const j = (await res.json()) as {
        ok: boolean;
        latency_ms: number;
        status: number;
        output?: string;
        error?: string;
      };
      setTestResult(j);
    } catch (e) {
      setTestResult({
        ok: false,
        latency_ms: 0,
        error: e instanceof Error ? e.message : String(e),
      });
    } finally {
      setTesting(false);
    }
  }

  // 自加 preset (走 APIKeyManager 的 [+])
  // 那边写 localStorage 然后这里 useEffect 重新拉取 presets
  const refreshPresets = useCallback(async () => {
    try {
      const res = await fetch("/api/v1/provider-presets");
      if (res.ok) {
        const j = (await res.json()) as { presets: Preset[] };
        if (j.presets?.length) setPresets(j.presets);
      }
    } catch {}
  }, []);

  useEffect(() => {
    if (!showKeyMgr) return;
    setStoredKeys(readStoredApiKeys());
  }, [showKeyMgr]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center"
      style={{ background: "rgba(0,0,0,0.55)" }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className="rounded-2xl shadow-2xl flex flex-col"
        style={{
          width: "min(1100px, 95vw)",
          height: "min(720px, 90vh)",
          background: "var(--app-panel, #1a1d23)",
          color: "var(--app-text, #e6e6e6)",
        }}
      >
        {/* Header */}
        <div className="px-6 py-4 border-b" style={{ borderColor: "var(--app-split, #2a2d33)" }}>
          <h2 className="text-lg font-semibold">AI 接入设置</h2>
          <p className="text-xs mt-1 opacity-70">
            这里不内置任何人的 Key. 用户自己填写 API URL、API Key、Model ID 后, 才能调用自己的模型额度.
            火山与 Agnes 模型名已经做成预设, 但最终 Model ID 以对应平台开通页面为准.
          </p>
        </div>

        {/* Capability tabs (上方一排) */}
        <div className="flex border-b" style={{ borderColor: "var(--app-split, #2a2d33)" }}>
          {CAPABILITY_TYPES.map((c) => (
            <button
              key={c}
              onClick={() => setActiveCap(c)}
              className="px-5 py-2 text-sm"
              style={{
                background: activeCap === c ? "var(--app-accent-soft, #2a323c)" : "transparent",
                borderBottom: activeCap === c ? "2px solid var(--app-accent, #4a9eff)" : "2px solid transparent",
              }}
            >
              {CAPABILITY_LABEL[c]}
            </button>
          ))}
        </div>

        {/* Body: 两栏 */}
        <div className="flex-1 grid grid-cols-[minmax(280px,1fr)_minmax(360px,2fr)] overflow-hidden">
          {/* 左栏: 预设列表 */}
          <div
            className="overflow-y-auto p-4 border-r flex flex-col gap-3"
            style={{ borderColor: "var(--app-split, #2a2d33)" }}
          >
            <div>
              <h3 className="text-sm font-semibold mb-2">模型预设 / 用户自定义模型</h3>
              <div className="flex flex-col gap-2">
                {presets
                  .filter((p) => capMatchesMode(p.mode, activeCap))
                  .map((p) => {
                    const active = p.key === activePresetKey;
                    return (
                      <button
                        key={p.key}
                        onClick={() => selectPreset(p.key)}
                        className="text-left px-3 py-2 rounded-md transition"
                        style={{
                          background: active ? "var(--app-accent-soft, #2a323c)" : "var(--app-row, #22262d)",
                          border: active ? "1px solid var(--app-accent, #4a9eff)" : "1px solid transparent",
                        }}
                      >
                        <div className="text-sm font-medium">{p.name}</div>
                        {p.notes && <div className="text-xs opacity-60 mt-1">{p.notes}</div>}
                      </button>
                    );
                  })}
              </div>
            </div>
            <p className="text-xs opacity-60">
              预设只帮你快速填入常用类型和参考地址; 如果平台更新模型 ID, 你直接覆盖 Model ID 即可.
              Agnes 预设默认走本地 server 代理, 避免浏览器跨域.
            </p>
            <div className="flex flex-col gap-1.5 text-xs">
              <a
                className="text-blue-400 hover:underline"
                href="https://console.volcengine.com/ark/region:ark+cn-beijing/apiKey"
                target="_blank"
                rel="noopener"
              >
                打开 API Key 管理 (火山方舟)
              </a>
              <a
                className="text-blue-400 hover:underline"
                href="https://console.volcengine.com/ark/region:ark+cn-beijing/model"
                target="_blank"
                rel="noopener"
              >
                打开模型开通 / 模型列表
              </a>
              <a
                className="text-blue-400 hover:underline"
                href="https://www.volcengine.com/docs/82379"
                target="_blank"
                rel="noopener"
              >
                火山方舟快速入门
              </a>
              <a
                className="text-blue-400 hover:underline"
                href="https://www.volcengine.com/docs/82379/1541523"
                target="_blank"
                rel="noopener"
              >
                Seedream 图片生成教程
              </a>
              <a
                className="text-blue-400 hover:underline"
                href="https://www.volcengine.com/docs/82379/1521309"
                target="_blank"
                rel="noopener"
              >
                Seedance 视频生成 API
              </a>
              <a
                className="text-blue-400 hover:underline"
                href="https://agnes-ai.com/docs"
                target="_blank"
                rel="noopener"
              >
                Agnes 快速接入文档
              </a>
              <button
                onClick={() => setShowKeyMgr(true)}
                className="text-left text-blue-400 hover:underline"
              >
                🔑 打开 API Key 管理 (本地)
              </button>
            </div>
          </div>

          {/* 右栏: 接入参数 */}
          <div className="overflow-y-auto p-5 flex flex-col gap-3">
            <h3 className="text-sm font-semibold">当前接入参数 ({CAPABILITY_LABEL[activeCap]})</h3>

            {/* Row 1: 模型类型 + 请求模式 */}
            <div className="grid grid-cols-2 gap-3">
              <Field label="模型类型">
                <select
                  value={settings.mode}
                  onChange={(e) => setSettings((s) => ({ ...s, mode: e.target.value as Mode }))}
                  disabled={isBuiltin}
                  className={inputCls}
                >
                  <option value="image">生图片 / 图生图片</option>
                  <option value="video">生视频 / 图生视频</option>
                  <option value="text">LLM / 文本</option>
                </select>
              </Field>
              <Field label="请求模式">
                <select
                  value={settings.requestMode}
                  onChange={(e) =>
                    setSettings((s) => ({ ...s, requestMode: e.target.value as RequestMode }))
                  }
                  disabled={isBuiltin}
                  className={inputCls}
                >
                  {REQUEST_MODE_OPTIONS.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </Field>
            </div>

            {/* Row 2: API URL (full) */}
            <Field label="API URL" full>
              <input
                value={settings.apiUrl}
                onChange={(e) => setSettings((s) => ({ ...s, apiUrl: e.target.value }))}
                placeholder="例如: https://ark.cn-beijing.volces.com/api/v3/images/generations; Agnes 推荐用 /api/agnes/images/generations 或 /api/agnes/videos"
                className={inputCls}
              />
            </Field>

            {/* Row 3: API Key (with vendor 快捷选择) */}
            <Field label="API Key" full>
              <div className="flex gap-2">
                <input
                  type="password"
                  value={settings.apiKey}
                  onChange={(e) => setSettings((s) => ({ ...s, apiKey: e.target.value }))}
                  placeholder="Bearer Key, 只保存在用户自己的本地数据文件里"
                  className={inputCls}
                />
                {storedKeys.length > 0 && (
                  <select
                    onChange={(e) => {
                      if (e.target.value) {
                        applyStoredKey(e.target.value);
                        e.target.value = "";
                      }
                    }}
                    className={inputCls}
                    style={{ maxWidth: 180 }}
                    defaultValue=""
                  >
                    <option value="" disabled>
                      应用已存 key
                    </option>
                    {storedKeys.map((k) => (
                      <option key={k.vendor} value={k.vendor}>
                        {k.vendor}
                      </option>
                    ))}
                  </select>
                )}
              </div>
            </Field>

            {/* Row 4: Model ID + 画质 */}
            <div className="grid grid-cols-2 gap-3">
              <Field label="Model ID / Endpoint ID">
                <input
                  value={settings.model}
                  onChange={(e) => setSettings((s) => ({ ...s, model: e.target.value }))}
                  placeholder="例如: doubao-seedream-5-0-lite, agnes-image-2.1-flash, agnes-video-v2.0"
                  className={inputCls}
                />
              </Field>
              <Field label="画质 / 清晰度">
                <input
                  value={settings.quality}
                  onChange={(e) => setSettings((s) => ({ ...s, quality: e.target.value }))}
                  placeholder="例如: 2K, 1080p, 1024x768, 1152x768"
                  className={inputCls}
                />
              </Field>
            </div>

            {/* Row 5: 比例 + (Seedance 模式) */}
            <div className="grid grid-cols-2 gap-3">
              <Field label="生成比例">
                <input
                  value={settings.ratio}
                  onChange={(e) => setSettings((s) => ({ ...s, ratio: e.target.value }))}
                  placeholder="例如: 1:1, 16:9; Agnes 可保留默认"
                  className={inputCls}
                />
              </Field>
              {settings.requestMode === "video_task" && (
                <Field label="Seedance 参考模式">
                  <select
                    value={settings.seedanceInputMode}
                    onChange={(e) =>
                      setSettings((s) => ({
                        ...s,
                        seedanceInputMode: e.target.value as "reference" | "first_last",
                      }))
                    }
                    className={inputCls}
                  >
                    <option value="reference">reference (参考图)</option>
                    <option value="first_last">first_last (首尾帧)</option>
                  </select>
                </Field>
              )}
            </div>

            {/* Row 6: 额外 JSON (full) */}
            <Field label="额外 JSON 参数, 会合并进请求体" full>
              <textarea
                value={settings.extraJson}
                onChange={(e) => setSettings((s) => ({ ...s, extraJson: e.target.value }))}
                placeholder='例如火山: {"watermark":false,"duration":5,"ratio":"16:9"}; Agnes 图片: {"extra_body":{"response_format":"url"}}; Agnes 视频: {"width":1152,"height":768,"num_frames":121,"frame_rate":24}'
                rows={6}
                className={inputCls + " font-mono text-xs"}
                style={{ resize: "vertical", minHeight: 100 }}
              />
            </Field>

            {/* 高级用户: 自己写接入代码 */}
            <details
              className="mt-2"
              open={showAdvanced}
              onToggle={(e) => setShowAdvanced((e.target as HTMLDetailsElement).open)}
            >
              <summary className="cursor-pointer text-sm font-semibold py-1.5">
                高级用户: 自己写接入代码
              </summary>
              <p className="text-xs opacity-60 my-2">
                当"请求模式"选择"高级自定义代码"时, 下方代码会在用户自己的浏览器里运行.
                你可以自由接入任何支持浏览器请求的 AI 服务. 代码里可用变量: <code>ctx</code>,
                需要 return 媒体数组、单个 URL、或任意 JSON.
              </p>
              <textarea
                value={settings.customCode}
                onChange={(e) => setSettings((s) => ({ ...s, customCode: e.target.value }))}
                rows={8}
                placeholder="// async function handler(ctx) { return { url: '...' } }"
                className={inputCls + " font-mono text-xs"}
                style={{ resize: "vertical", minHeight: 140 }}
              />
            </details>

            {/* 测试结果 */}
            {testResult && (
              <div
                className="mt-2 p-3 rounded text-xs"
                style={{
                  background: testResult.ok ? "#1d3a23" : "#3a1d1d",
                  border: `1px solid ${testResult.ok ? "#3a7a4a" : "#7a3a3a"}`,
                }}
              >
                {testResult.ok ? (
                  <span>
                    ✅ 测试成功 ({testResult.latency_ms}ms){" "}
                    {testResult.output && <span className="opacity-70">— {testResult.output}</span>}
                  </span>
                ) : (
                  <span>
                    ❌ 测试失败 ({testResult.latency_ms}ms): {testResult.error ?? "未知错误"}
                  </span>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div
          className="px-6 py-3 border-t flex justify-between items-center"
          style={{ borderColor: "var(--app-split, #2a2d33)" }}
        >
          <div className="text-xs opacity-60">
            当前选中: {activePreset?.name ?? "无"} ({activePresetKey})
          </div>
          <div className="flex gap-2">
            <button
              onClick={handleSave}
              disabled={saving}
              className="px-4 py-1.5 rounded text-sm font-medium"
              style={{ background: "var(--app-accent, #4a9eff)", color: "#fff" }}
            >
              {saving ? "保存中..." : "保存 AI 设置"}
            </button>
            <button
              onClick={handleTest}
              disabled={testing}
              className="px-4 py-1.5 rounded text-sm"
              style={{ background: "var(--app-row, #2a2d33)" }}
            >
              {testing ? "测试中..." : "测试请求"}
            </button>
            <button
              onClick={onClose}
              className="px-4 py-1.5 rounded text-sm"
              style={{ background: "transparent", border: "1px solid var(--app-split, #2a2d33)" }}
            >
              关闭
            </button>
          </div>
        </div>
      </div>

      {/* APIKeyManager 弹窗 */}
      {showKeyMgr && (
        <APIKeyManager
          onClose={() => setShowKeyMgr(false)}
          onKeysChanged={() => {
            setStoredKeys(readStoredApiKeys());
            refreshPresets();
          }}
        />
      )}
    </div>
  );
}

const inputCls =
  "w-full px-2.5 py-1.5 text-sm rounded border outline-none " +
  "bg-[var(--app-row,#22262d)] border-[var(--app-split,#2a2d33)] " +
  "focus:border-[var(--app-accent,#4a9eff)] disabled:opacity-50";

function Field({
  label,
  children,
  full,
}: {
  label: string;
  children: React.ReactNode;
  full?: boolean;
}) {
  return (
    <div className={"flex flex-col gap-1 " + (full ? "col-span-2" : "")}>
      <label className="text-xs opacity-70">{label}</label>
      {children}
    </div>
  );
}

function emptySettings(): AISettings {
  return {
    mode: "image",
    requestMode: "image_generation",
    userModelName: "",
    apiUrl: "",
    apiKey: "",
    model: "",
    quality: "",
    ratio: "",
    extraJson: "",
    seedanceInputMode: "reference",
    customCode: "",
    presetKey: "",
  };
}

function capMatchesMode(mode: Mode, cap: Capability): boolean {
  if (cap === "llm") return mode === "text";
  if (cap === "image") return mode === "image";
  if (cap === "video") return mode === "video";
  return false;
}

// aiSettingsToBackend converts the in-component camelCase
// AISettings shape to the snake_case shape the Go backend
// AISettingEntry expects. Empty fields are dropped via
// JSON.stringify omit.
//
// Frontend form state and backend row schema are decoupled
// on purpose — the modal can rename / split fields without
// touching the API. Backend is the source of truth on the
// wire format; this function is the only place that knows
// the mapping.
function aiSettingsToBackend(
  s: AISettings,
  presetKey: string
): Record<string, unknown> {
  return {
    mode: s.mode,
    request_mode: s.requestMode,
    user_model_name: s.userModelName,
    api_url: s.apiUrl,
    api_key: s.apiKey,
    model: s.model,
    quality: s.quality,
    ratio: s.ratio,
    extra_json: s.extraJson,
    seedance_input_mode: s.seedanceInputMode,
    custom_code: s.customCode,
    preset_key: presetKey,
  };
}

// aiSettingsFromBackend is the inverse of aiSettingsToBackend.
// It picks each field from a snake_case backend row, falling
// back to the emptySettings() defaults so the React form
// never has undefined / null holes.
function aiSettingsFromBackend(raw: Record<string, unknown>): AISettings {
  const e = emptySettings();
  const str = (k: string): string => {
    const v = raw[k];
    return typeof v === "string" ? v : "";
  };
  e.mode = (str("mode") as Mode) || e.mode;
  e.requestMode = (str("request_mode") as RequestMode) || e.requestMode;
  e.userModelName = str("user_model_name");
  e.apiUrl = str("api_url");
  e.apiKey = str("api_key");
  e.model = str("model");
  e.quality = str("quality");
  e.ratio = str("ratio");
  e.extraJson = str("extra_json");
  const sMode = str("seedance_input_mode");
  e.seedanceInputMode = sMode === "first_last" ? "first_last" : "reference";
  e.customCode = str("custom_code");
  e.presetKey = str("preset_key");
  return e;
}

export default ModelSettingsModal;
