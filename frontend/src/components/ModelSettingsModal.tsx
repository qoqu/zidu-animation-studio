"use client";

/**
 * ModelSettingsModal.tsx — 抄小狐狸画布 (D:\Desktop\小狐狸画布)
 * 两栏 AI 接入设置弹窗.
 *
 * 2026-07-14 P2-AISettings-Revived:
 *   - 左栏: 模型预设列表 (47 内置 + 用户自加)
 *   - 右栏: 8 字段接入参数
 *   - 底部: 保存 AI 设置 / 测试请求 / 关闭
 *   - 左栏底部: 7 个外链 + 打开 API Key 管理
 *
 * **注意: 整个项目没用 Tailwind, 全部走内联 style. 这版
 * 把所有 className 换成 style={{...}} 才能正常显示. **
 */

import { useCallback, useEffect, useMemo, useState } from "react";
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
}

interface ProjectDTO {
  id: string;
  default_model_keys?: Record<string, string>;
  ai_settings?: Record<string, unknown>;
}

// systemSettings 是首页 "AI 接入设置" 传进来的全系统默认。
// shape: { default_model_keys: {...}, ai_settings: {cap: {field: ...}} }
// 在 modal 里表现为 "项目", 后端 GET /projects/{id} 的合并后形态。
type SystemSettingsProp = {
  default_model_keys?: Record<string, string>;
  ai_settings?: Record<string, Record<string, unknown>>;
} | null;

interface Props {
  // projectId 是 project 模式必填; system 模式可不传.
  // 保持必填 (TS) 但 system 模式使用者在 prop 里传 undefined 即可.
  projectId?: string;
  onClose: () => void;
  // 两种模式:
  //   - mode="project" (默认): 传 projectId, modal 走
  //     GET/PATCH /projects/{id}, 后端在 Get 时自动合并 system.
  //   - mode="system": 传 systemSettings, modal 走
  //     GET/PUT /system/ai-settings/. 首页使用.
  mode?: "project" | "system";
  systemSettings?: SystemSettingsProp;
}

// ── 调色板 (跟 page.tsx 已有配色一致) ────────────────────────
const C = {
  bg: "#1a1a1a",
  bgPanel: "#161616",
  bgRow: "#1f1f1f",
  bgRowActive: "#2a3a4a",
  border: "#2a2a2a",
  borderStrong: "#404040",
  text: "#e5e5e5",
  textDim: "#a3a3a3",
  textFaint: "#737373",
  accent: "#4a9eff",
  accentSoft: "#1a2a3a",
  danger: "#7f1d1d",
  success: "#1d3a23",
  successBorder: "#3a7a4a",
  dangerBorder: "#7a3a3a",
  link: "#4a9eff",
};

const REQUEST_MODE_OPTIONS: { value: RequestMode; label: string }[] = [
  { value: "image_generation", label: "图片生成 (image_generation)" },
  { value: "video_task", label: "视频任务 (video_task, 自动轮询)" },
  { value: "agnes_image_generation", label: "Agnes 图片风格" },
  { value: "agnes_video_task", label: "Agnes 视频任务风格" },
  { value: "ai666_video_task", label: "AI 666 视频任务风格" },
  { value: "llm_chat", label: "LLM 聊天 (OpenAI 兼容)" },
  { value: "custom", label: "高级自定义代码" },
];

const CAPABILITY_TYPES = ["llm", "image", "video"] as const;
type Capability = (typeof CAPABILITY_TYPES)[number];

const CAPABILITY_LABEL: Record<Capability, string> = {
  llm: "LLM / 文本",
  image: "图片生成",
  video: "视频生成",
};

const CAPABILITY_MATCH: Record<Capability, Mode> = {
  llm: "text",
  image: "image",
  video: "video",
};

// ── 主组件 ──────────────────────────────────────────────────────

export function ModelSettingsModal({
  projectId,
  onClose,
  mode = "project",
  systemSettings = null,
}: Props) {
  const [project, setProject] = useState<ProjectDTO | null>(null);
  const [presets, setPresets] = useState<Preset[]>([]);
  const [activeCap, setActiveCap] = useState<Capability>("image");
  const [activePresetKey, setActivePresetKey] = useState<string>("custom");
  const [settings, setSettings] = useState<AISettings>(emptySettings());
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{
    ok: boolean;
    latency_ms: number;
    error?: string;
    output?: string;
  } | null>(null);
  const [showKeyMgr, setShowKeyMgr] = useState(false);
  const [page, setPage] = useState<"summary" | "edit" | "add">("summary");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [storedKeys, setStoredKeys] = useState<StoredApiKey[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);

  // 加载项目 + 预设
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const presetRes = await fetch("/api/v1/provider-presets").catch(() => null);
        if (presetRes && presetRes.ok) {
          const j = (await presetRes.json()) as { presets: Preset[] };
          if (j.presets?.length) setPresets(j.presets);
        }
        setStoredKeys(readStoredApiKeys());

        if (mode === "system") {
          // 系统模式: prop 传入的 systemSettings 作为 "项目" 视图。
          // shape 转换: { ai_settings: { cap: { ... } } } → ProjectDTO 同形。
          if (cancelled) return;
          if (systemSettings) {
            const p: ProjectDTO = {
              id: "system",
              default_model_keys: systemSettings.default_model_keys,
              ai_settings: systemSettings.ai_settings as Record<string, unknown> | undefined,
            };
            setProject(p);
            const cap = (["image", "video", "llm"] as Capability[]).find((c) => {
              const entry = p.ai_settings?.[c] as { preset_key?: string } | undefined;
              return !!entry?.preset_key;
            }) ?? "image";
            setActiveCap(cap);
            const rawEntry = p.ai_settings?.[cap] as Record<string, unknown> | undefined;
            if (rawEntry) {
              const fromSettings = aiSettingsFromBackend(rawEntry);
              setSettings(fromSettings);
              setActivePresetKey(fromSettings.presetKey || "custom");
            } else {
              const fromKey = p.default_model_keys?.[cap];
              if (fromKey && fromKey.startsWith("preset:")) {
                setActivePresetKey(fromKey.slice("preset:".length));
              }
            }
          }
          return;
        }

        // project 模式: 走 GET /projects/{id}
        const pRes = projectId
          ? await fetch(`/api/v1/projects/${encodeURIComponent(projectId)}`).catch(() => null)
          : null;
        if (cancelled) return;
        if (pRes && pRes.ok) {
          const p = (await pRes.json()) as ProjectDTO;
          setProject(p);
          // 默认 cap: 找 ai_settings 里有 preset_key 的
          const cap = (["image", "video", "llm"] as Capability[]).find((c) => {
            const entry = p.ai_settings?.[c] as { preset_key?: string } | undefined;
            return !!entry?.preset_key;
          }) ?? "image";
          setActiveCap(cap);
          const rawEntry = p.ai_settings?.[cap] as Record<string, unknown> | undefined;
          if (rawEntry) {
            const fromSettings = aiSettingsFromBackend(rawEntry);
            setSettings(fromSettings);
            setActivePresetKey(fromSettings.presetKey || "custom");
          } else {
            const fromKey = p.default_model_keys?.[cap];
            if (fromKey && fromKey.startsWith("preset:")) {
              setActivePresetKey(fromKey.slice("preset:".length));
            }
          }
        } else if (pRes && !pRes.ok) {
          setLoadError(`加载项目失败: ${pRes.status}`);
        }
      } catch (e) {
        setLoadError(e instanceof Error ? e.message : String(e));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [projectId, mode, systemSettings]);

  // cap 切换时回填
  useEffect(() => {
    if (!project) return;
    const rawEntry = project.ai_settings?.[activeCap] as Record<string, unknown> | undefined;
    if (rawEntry) {
      setSettings(aiSettingsFromBackend(rawEntry));
      const pk = aiSettingsFromBackend(rawEntry).presetKey;
      setActivePresetKey(pk || "custom");
    } else {
      setSettings(emptySettings());
      setActivePresetKey("custom");
    }
    setTestResult(null);
  }, [activeCap, project]);

  const activePreset = useMemo(
    () => presets.find((p) => p.key === activePresetKey) ?? null,
    [presets, activePresetKey]
  );
  const isBuiltin = !!activePreset && !activePreset.userCreated;

  // 当前 cap 下的 preset 列表
  const visiblePresets = useMemo(
    () => presets.filter((p) => p.mode === CAPABILITY_MATCH[activeCap]),
    [presets, activeCap]
  );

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

  function applyStoredKey(vendor: string) {
    const k = storedKeys.find((s) => s.vendor === vendor);
    if (k) setSettings((s) => ({ ...s, apiKey: k.apiKey }));
  }

  async function handleRestoreGlobalDefault() {
    if (mode !== "project" || !projectId) return;
    if (!confirm("确认清空本项目本 cap 的设置, 恢复为系统默认? 其他 cap 不动。")) return;
    setSaving(true);
    try {
      // 读出本项目现状, 把当前 cap 的 ai_settings / default_model_keys 删掉,
      // 再 PATCH. 后端 Get 时会自动填 system 层的值.
      const cur = await fetch(`/api/v1/projects/${encodeURIComponent(projectId)}`).then((r) => r.json()) as ProjectDTO;
      const nextAISettings = { ...(cur.ai_settings ?? {}) };
      delete nextAISettings[activeCap];
      const nextDMK = { ...(cur.default_model_keys ?? {}) };
      delete nextDMK[activeCap];
      const res = await fetch(`/api/v1/projects/${encodeURIComponent(projectId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          default_model_keys: nextDMK,
          ai_settings: nextAISettings,
        }),
      });
      if (res.ok) {
        const updated = (await res.json()) as ProjectDTO;
        setProject(updated);
        const raw = updated.ai_settings?.[activeCap] as Record<string, unknown> | undefined;
        if (raw) {
          setSettings(aiSettingsFromBackend(raw));
        } else {
          // 后端没填上 system: 项目本身没东西 + system 也没东西
          // 保持当前 settings 不动 (避免误清空用户正在编辑的内容)
        }
        alert("已恢复为系统默认 (若系统未设置, 则本 cap 为空)。");
      } else {
        const t = await res.text();
        alert("恢复失败: " + t);
      }
    } catch (e) {
      alert("恢复失败: " + (e instanceof Error ? e.message : String(e)));
    } finally {
      setSaving(false);
    }
  }

  async function handleSave() {
    if (!project) {
      setLoadError("未加载, 请稍后再试");
      return;
    }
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

      if (mode === "system") {
        // 系统模式: PUT /system/ai-settings/, 全量覆盖。
        const res = await fetch("/api/v1/system/ai-settings/", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            default_model_keys: next.default_model_keys,
            ai_settings: next.ai_settings,
          }),
        });
        if (res.ok) {
          setProject(next);
          alert("已保存到系统默认。所有项目会看到本配置（项目级覆盖仍优先）。");
        } else {
          const t = await res.text();
          alert("保存失败: " + t);
        }
        return;
      }

      // project 模式: PATCH /projects/{id}
      if (!projectId) {
        setLoadError("未传 projectId");
        setSaving(false);
        return;
      }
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
        alert("已保存");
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

  // ── 渲染 ──────────────────────────────────────────────────
  return (
    <div
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 50,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: "rgba(0,0,0,0.55)",
      }}
    >
      <div
        style={{
          width: "min(1100px, 95vw)",
          height: "min(720px, 90vh)",
          background: C.bg,
          color: C.text,
          border: `1px solid ${C.border}`,
          borderRadius: 12,
          boxShadow: "0 20px 60px rgba(0,0,0,0.6)",
          display: "flex",
          flexDirection: "column",
          overflow: "hidden",
        }}
      >
        {/* Header */}
        <div
          style={{
            display: "flex",
            alignItems: "flex-start",
            justifyContent: "space-between",
            gap: 12,
            padding: "16px 20px",
            borderBottom: `1px solid ${C.border}`,
            background: C.bgPanel,
          }}
        >
          <h2 style={{ fontSize: 18, fontWeight: 600, color: C.text, margin: 0 }}>
            AI 模型总览
          </h2>
          <p
            style={{
              fontSize: 12,
              marginTop: 6,
              color: C.textDim,
              lineHeight: 1.5,
            }}
          >
            这里不内置任何人的 Key。用户自己填写 API URL、API Key、Model ID 后, 才能调用自己的模型额度。
            火山与 Agnes 模型名已经做成预设, 但最终 Model ID 以对应平台开通页面为准。
          </p>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0 }}>
            {page !== "summary" && (
              <button
                onClick={() => setPage("summary")}
                style={{
                  background: "transparent",
                  border: `1px solid ${C.border}`,
                  borderRadius: 6,
                  padding: "4px 10px",
                  color: C.textDim,
                  fontSize: 12,
                  cursor: "pointer",
                }}
              >
                ← 返回
              </button>
            )}
            {page === "summary" && (
              <button
                onClick={() => setPage("add")}
                style={{
                  background: C.accent,
                  color: "#fff",
                  border: "none",
                  borderRadius: 6,
                  padding: "6px 12px",
                  fontSize: 12,
                  cursor: "pointer",
                  fontWeight: 500,
                }}
              >
                + 添加
              </button>
            )}
          </div>
        </div>

        {/* Page switch: summary / add / edit */}
        {page === "summary" && (
          <SummaryPage
            project={project}
            presets={presets}
            onPickCap={(c) => {
              setActiveCap(c);
              setPage("edit");
            }}
          />
        )}
        {page === "add" && (
          <AddPage
            presets={presets}
            onPickPreset={(cap, preset) => {
              setActiveCap(cap);
              selectPreset(preset.key);
              setPage("edit");
            }}
          />
        )}
        {page === "edit" && (
        <>

        {/* Capability tabs */}
        <div
          style={{
            display: "flex",
            borderBottom: `1px solid ${C.border}`,
            background: C.bgPanel,
            paddingLeft: 4,
          }}
        >
          {CAPABILITY_TYPES.map((c) => {
            const active = activeCap === c;
            return (
              <button
                key={c}
                onClick={() => setActiveCap(c)}
                style={{
                  padding: "10px 20px",
                  fontSize: 13,
                  background: "transparent",
                  border: "none",
                  color: active ? C.text : C.textDim,
                  borderBottom: active ? `2px solid ${C.accent}` : "2px solid transparent",
                  fontWeight: active ? 600 : 400,
                  cursor: "pointer",
                  marginBottom: -1,
                }}
              >
                {CAPABILITY_LABEL[c]}
              </button>
            );
          })}
        </div>

        {/* Body: 两栏 grid */}
        <div
          style={{
            flex: 1,
            display: "grid",
            gridTemplateColumns: "minmax(280px, 1fr) minmax(360px, 2fr)",
            overflow: "hidden",
          }}
        >
          {/* 左栏: 预设列表 */}
          <div
            style={{
              borderRight: `1px solid ${C.border}`,
              background: C.bgPanel,
              overflowY: "auto",
              padding: 16,
              display: "flex",
              flexDirection: "column",
              gap: 12,
            }}
          >
            <div>
              <h3
                style={{
                  fontSize: 13,
                  fontWeight: 600,
                  color: C.text,
                  marginBottom: 10,
                }}
              >
                模型预设 / 用户自定义模型
              </h3>
              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                {visiblePresets.length === 0 && (
                  <div style={{ fontSize: 12, color: C.textFaint, padding: 8 }}>
                    暂无 {CAPABILITY_LABEL[activeCap]} 预设
                  </div>
                )}
                {visiblePresets.map((p) => {
                  const active = p.key === activePresetKey;
                  return (
                    <button
                      key={p.key}
                      onClick={() => selectPreset(p.key)}
                      style={{
                        textAlign: "left",
                        padding: "8px 10px",
                        borderRadius: 6,
                        background: active ? C.bgRowActive : C.bgRow,
                        border: `1px solid ${active ? C.accent : "transparent"}`,
                        color: C.text,
                        cursor: "pointer",
                        fontSize: 12,
                        lineHeight: 1.4,
                      }}
                    >
                      <div style={{ fontWeight: 500 }}>{p.name}</div>
                      {p.notes && (
                        <div
                          style={{
                            fontSize: 11,
                            color: C.textDim,
                            marginTop: 3,
                          }}
                        >
                          {p.notes}
                        </div>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>

            <p
              style={{
                fontSize: 11,
                color: C.textFaint,
                lineHeight: 1.5,
                marginTop: 4,
              }}
            >
              预设只帮你快速填入常用类型和参考地址; 如果平台更新 Model ID, 你直接覆盖 Model ID 即可。
              Agnes 预设默认走本地 server 代理, 避免浏览器跨域。
            </p>

            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <span style={{ fontSize: 11, color: C.textFaint }}>外链文档</span>
              <Link href="https://console.volcengine.com/ark/region:ark+cn-beijing/apiKey">
                打开 API Key 管理 (火山方舟)
              </Link>
              <Link href="https://console.volcengine.com/ark/region:ark+cn-beijing/model">
                打开模型开通 / 模型列表
              </Link>
              <Link href="https://www.volcengine.com/docs/82379">火山方舟快速入门</Link>
              <Link href="https://www.volcengine.com/docs/82379/1541523">Seedream 图片生成教程</Link>
              <Link href="https://www.volcengine.com/docs/82379/1521309">Seedance 视频生成 API</Link>
              <Link href="https://agnes-ai.com/docs">Agnes 快速接入文档</Link>
              <button
                onClick={() => setShowKeyMgr(true)}
                style={{
                  textAlign: "left",
                  background: "transparent",
                  border: "none",
                  color: C.link,
                  fontSize: 12,
                  padding: 0,
                  cursor: "pointer",
                  marginTop: 4,
                }}
              >
                🔑 打开 API Key 管理 (本地)
              </button>
            </div>
          </div>

          {/* 右栏: 接入参数 */}
          <div
            style={{
              overflowY: "auto",
              padding: 20,
              display: "flex",
              flexDirection: "column",
              gap: 12,
            }}
          >
            <h3
              style={{
                fontSize: 13,
                fontWeight: 600,
                color: C.text,
                margin: 0,
              }}
            >
              当前接入参数
            </h3>

            {loadError && (
              <div
                style={{
                  fontSize: 12,
                  color: "#fca5a5",
                  background: C.danger,
                  padding: "6px 10px",
                  borderRadius: 4,
                }}
              >
                {loadError}
              </div>
            )}

            {/* 模型类型 / 请求模式 — 内置预设锁定, 仅以标签显示; 自定义 / user 预设才出现下拉 */}
            {!isBuiltin && (
              <FieldRow>
                <Field label="模型类型">
                  <Select
                    value={settings.mode}
                    onChange={(v) => setSettings((s) => ({ ...s, mode: v as Mode }))}
                  >
                    <option value="image">生图片 / 图生图片</option>
                    <option value="video">生视频 / 图生视频</option>
                    <option value="text">LLM / 文本</option>
                  </Select>
                </Field>
                <Field label="请求模式">
                  <Select
                    value={settings.requestMode}
                    onChange={(v) =>
                      setSettings((s) => ({ ...s, requestMode: v as RequestMode }))
                    }
                  >
                    {REQUEST_MODE_OPTIONS.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))}
                  </Select>
                </Field>
              </FieldRow>
            )}
            {isBuiltin && (
              <div
                style={{
                  display: "flex",
                  gap: 12,
                  fontSize: 11,
                  color: C.textFaint,
                }}
              >
                <span>
                  类型:{" "}
                  <span style={{ color: C.text }}>
                    {settings.mode === "image"
                      ? "生图片 / 图生图片"
                      : settings.mode === "video"
                      ? "生视频 / 图生视频"
                      : "LLM / 文本"}
                  </span>
                </span>
                <span>
                  请求模式:{" "}
                  <span style={{ color: C.text }}>
                    {REQUEST_MODE_OPTIONS.find((o) => o.value === settings.requestMode)?.label ??
                      settings.requestMode}
                  </span>
                </span>
              </div>
            )}

            <Field label="API URL" full>
              <Input
                value={settings.apiUrl}
                onChange={(v) => setSettings((s) => ({ ...s, apiUrl: v }))}
                placeholder={
                  settings.mode === "text"
                    ? "例如: https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
                    : "例如: https://ark.cn-beijing.volces.com/api/v3/images/generations; Agnes 推荐用 /api/agnes/images/generations 或 /api/agnes/videos"
                }
              />
            </Field>

            <Field label="API Key" full>
              <div style={{ display: "flex", gap: 8 }}>
                <Input
                  type="password"
                  value={settings.apiKey}
                  onChange={(v) => setSettings((s) => ({ ...s, apiKey: v }))}
                  placeholder="Bearer Key, 只保存在用户自己的本地数据文件里"
                  style={{ flex: 1 }}
                />
                {storedKeys.length > 0 && (
                  <Select
                    onChange={(v) => {
                      if (v) {
                        applyStoredKey(v);
                      }
                    }}
                    defaultValue=""
                    style={{ maxWidth: 200 }}
                  >
                    <option value="" disabled>
                      应用已存 key
                    </option>
                    {storedKeys.map((k) => (
                      <option key={k.vendor} value={k.vendor}>
                        {k.vendor}
                      </option>
                    ))}
                  </Select>
                )}
              </div>
            </Field>

            <Field label="Model ID / Endpoint ID" full>
              <Input
                value={settings.model}
                onChange={(v) => setSettings((s) => ({ ...s, model: v }))}
                placeholder={
                  settings.mode === "text"
                    ? "例如: qwen3.7-plus, qwen3.7-coder, gpt-4o-mini, claude-3-5-sonnet"
                    : "例如: doubao-seedream-5-0-lite, agnes-image-2.1-flash, agnes-video-v2.0"
                }
              />
            </Field>

            {/* 画质 / 比例 / Seedance / 额外 JSON — 仅图片/视频模式需要, LLM 隐藏 */}
            {settings.mode !== "text" && (
              <>
                <FieldRow>
                  <Field label="画质 / 清晰度">
                    <Input
                      value={settings.quality}
                      onChange={(v) => setSettings((s) => ({ ...s, quality: v }))}
                      placeholder="例如: 2K, 1080p, 1024x768, 1152x768"
                    />
                  </Field>
                  <Field label="生成比例">
                    <Input
                      value={settings.ratio}
                      onChange={(v) => setSettings((s) => ({ ...s, ratio: v }))}
                      placeholder="例如: 1:1, 16:9; Agnes 可保留默认"
                    />
                  </Field>
                </FieldRow>

                {settings.requestMode === "video_task" && (
                  <Field label="Seedance 参考模式" full>
                    <Select
                      value={settings.seedanceInputMode}
                      onChange={(v) =>
                        setSettings((s) => ({
                          ...s,
                          seedanceInputMode: v as "reference" | "first_last",
                        }))
                      }
                    >
                      <option value="reference">reference (参考图)</option>
                      <option value="first_last">first_last (首尾帧)</option>
                    </Select>
                  </Field>
                )}

                <Field label="额外 JSON 参数, 会合并进请求体" full>
                  <textarea
                    value={settings.extraJson}
                    onChange={(e) => setSettings((s) => ({ ...s, extraJson: e.target.value }))}
                    placeholder='例如火山: {"watermark":false,"duration":5,"ratio":"16:9"}; Agnes 图片: {"extra_body":{"response_format":"url"}}; Agnes 视频: {"width":1152,"height":768,"num_frames":121,"frame_rate":24}'
                    rows={6}
                    style={{
                      width: "100%",
                      padding: "6px 10px",
                      fontSize: 12,
                      fontFamily: "monospace",
                      borderRadius: 4,
                      border: `1px solid ${C.border}`,
                      background: C.bgRow,
                      color: C.text,
                      outline: "none",
                      resize: "vertical",
                      minHeight: 100,
                      boxSizing: "border-box",
                    }}
                  />
                </Field>
              </>
            )}

            {/* 高级用户 */}
            <div>
              <button
                onClick={() => setShowAdvanced((s) => !s)}
                style={{
                  background: "transparent",
                  border: "none",
                  color: C.text,
                  fontSize: 13,
                  fontWeight: 600,
                  padding: "6px 0",
                  cursor: "pointer",
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                }}
              >
                <span>{showAdvanced ? "▼" : "▶"}</span>
                高级用户: 自己写接入代码
              </button>
              {showAdvanced && (
                <div style={{ marginTop: 8 }}>
                  <p
                    style={{
                      fontSize: 11,
                      color: C.textFaint,
                      lineHeight: 1.5,
                      marginBottom: 6,
                    }}
                  >
                    当「请求模式」选择「高级自定义代码」时, 下方代码会在用户自己的浏览器里运行。
                    你可以自由接入任何支持浏览器请求的 AI 服务。代码里可用变量: ctx, 需要 return 媒体数组、单个 URL、或任意 JSON。
                  </p>
                  <textarea
                    value={settings.customCode}
                    onChange={(e) =>
                      setSettings((s) => ({ ...s, customCode: e.target.value }))
                    }
                    rows={8}
                    placeholder="// async function handler(ctx) { return { url: '...' } }"
                    style={{
                      width: "100%",
                      padding: "6px 10px",
                      fontSize: 12,
                      fontFamily: "monospace",
                      borderRadius: 4,
                      border: `1px solid ${C.border}`,
                      background: C.bgRow,
                      color: C.text,
                      outline: "none",
                      resize: "vertical",
                      minHeight: 140,
                      boxSizing: "border-box",
                    }}
                  />
                </div>
              )}
            </div>

            {/* 测试结果 */}
            {testResult && (
              <div
                style={{
                  marginTop: 8,
                  padding: 12,
                  borderRadius: 4,
                  fontSize: 12,
                  background: testResult.ok ? C.success : C.danger,
                  border: `1px solid ${testResult.ok ? C.successBorder : C.dangerBorder}`,
                  color: testResult.ok ? "#bbf7d0" : "#fecaca",
                  lineHeight: 1.5,
                }}
              >
                {testResult.ok ? (
                  <span>
                    ✅ 测试成功 ({testResult.latency_ms}ms){" "}
                    {testResult.output && (
                      <span style={{ opacity: 0.7 }}>— {testResult.output}</span>
                    )}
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

        </>
        )}

        {/* Footer */}
        <div
          style={{
            padding: "12px 20px",
            borderTop: `1px solid ${C.border}`,
            background: C.bgPanel,
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
          }}
        >
          <div style={{ fontSize: 11, color: C.textFaint }}>
            当前选中: {activePreset?.name ?? "无"} ({activePresetKey})
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            {mode === "project" && (
              <button
                onClick={handleRestoreGlobalDefault}
                disabled={saving}
                style={{
                  padding: "8px 16px",
                  borderRadius: 4,
                  border: `1px solid ${C.border}`,
                  background: "transparent",
                  color: C.textFaint,
                  fontSize: 12,
                  cursor: saving ? "not-allowed" : "pointer",
                }}
                title="清空本项目本 cap, 恢复为系统默认"
              >
                恢复全局默认
              </button>
            )}
            <button
              onClick={handleSave}
              disabled={saving}
              style={{
                padding: "8px 16px",
                borderRadius: 4,
                border: "none",
                background: C.accent,
                color: "#fff",
                fontSize: 12,
                fontWeight: 500,
                cursor: saving ? "not-allowed" : "pointer",
                opacity: saving ? 0.6 : 1,
              }}
            >
              {saving ? "保存中..." : "保存 AI 设置"}
            </button>
            <button
              onClick={handleTest}
              disabled={testing}
              style={{
                padding: "8px 16px",
                borderRadius: 4,
                border: `1px solid ${C.border}`,
                background: C.bgRow,
                color: C.text,
                fontSize: 12,
                cursor: testing ? "not-allowed" : "pointer",
                opacity: testing ? 0.6 : 1,
              }}
            >
              {testing ? "测试中..." : "测试请求"}
            </button>
            <button
              onClick={onClose}
              style={{
                padding: "8px 16px",
                borderRadius: 4,
                border: `1px solid ${C.border}`,
                background: "transparent",
                color: C.text,
                fontSize: 12,
                cursor: "pointer",
              }}
            >
              关闭
            </button>
          </div>
        </div>
      </div>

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

// ── 小工具组件 ──────────────────────────────────────────────────

function Link({
  href,
  children,
}: {
  href: string;
  children: React.ReactNode;
}) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener"
      style={{
        color: C.link,
        fontSize: 11,
        textDecoration: "none",
        lineHeight: 1.6,
      }}
      onMouseEnter={(e) => (e.currentTarget.style.textDecoration = "underline")}
      onMouseLeave={(e) => (e.currentTarget.style.textDecoration = "none")}
    >
      {children}
    </a>
  );
}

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
    <div
      style={{
        display: "flex",
        flexDirection: "column",
        gap: 4,
        gridColumn: full ? "1 / -1" : undefined,
      }}
    >
      <label style={{ fontSize: 11, color: C.textDim }}>{label}</label>
      {children}
    </div>
  );
}

function FieldRow({ children }: { children: React.ReactNode }) {
  return (
    <div
      style={{
        display: "grid",
        gridTemplateColumns: "1fr 1fr",
        gap: 12,
      }}
    >
      {children}
    </div>
  );
}

function Input({
  value,
  onChange,
  placeholder,
  type,
  style: extraStyle,
}: {
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  type?: string;
  style?: React.CSSProperties;
}) {
  return (
    <input
      type={type ?? "text"}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      style={{
        width: "100%",
        padding: "6px 10px",
        fontSize: 12,
        borderRadius: 4,
        border: `1px solid ${C.border}`,
        background: C.bgRow,
        color: C.text,
        outline: "none",
        boxSizing: "border-box",
        ...extraStyle,
      }}
    />
  );
}

function Select({
  value,
  onChange,
  disabled,
  defaultValue,
  children,
  style: extraStyle,
}: {
  value?: string;
  defaultValue?: string;
  onChange: (v: string) => void;
  disabled?: boolean;
  children: React.ReactNode;
  style?: React.CSSProperties;
}) {
  // Controlled vs uncontrolled: 如果传 defaultValue 用 uncontrol, 否则 control
  if (defaultValue !== undefined) {
    return (
      <select
        defaultValue={defaultValue}
        onChange={(e) => onChange(e.target.value)}
        disabled={disabled}
        style={{
          width: "100%",
          padding: "6px 10px",
          fontSize: 12,
          borderRadius: 4,
          border: `1px solid ${C.border}`,
          background: C.bgRow,
          color: C.text,
          outline: "none",
          cursor: disabled ? "not-allowed" : "pointer",
          opacity: disabled ? 0.5 : 1,
          boxSizing: "border-box",
          ...extraStyle,
        }}
      >
        {children}
      </select>
    );
  }
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      disabled={disabled}
      style={{
        width: "100%",
        padding: "6px 10px",
        fontSize: 12,
        borderRadius: 4,
        border: `1px solid ${C.border}`,
        background: C.bgRow,
        color: C.text,
        outline: "none",
        cursor: disabled ? "not-allowed" : "pointer",
        opacity: disabled ? 0.5 : 1,
        boxSizing: "border-box",
        ...extraStyle,
      }}
    >
      {children}
    </select>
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

// aiSettingsToBackend converts the in-component camelCase
// AISettings shape to the snake_case shape the Go backend
// AISettingEntry expects.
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

// ── 子组件: 汇总页 ─────────────────────────────────────────
// 显示 3 类 cap (LLM / 生图 / 生视频) 已配模型列表。
// 每行: 状态点 (绿=有key / 灰=空) + 服务商名 + 平台 + Model ID + URL。
// 点击行进入编辑页。
// ─────────────────────────────────────────────────────────
function SummaryPage(props: {
  project: ProjectDTO | null;
  presets: Preset[];
  onPickCap: (c: Capability) => void;
}) {
  const { project, presets, onPickCap } = props;

  function describeCap(c: Capability): {
    configured: boolean;
    presetName: string;
    vendor: string;
    model: string;
    apiUrl: string;
    hasKey: boolean;
  } | null {
    if (!project) return null;
    const entry = project.ai_settings?.[c] as Record<string, unknown> | undefined;
    if (!entry || Object.keys(entry).length === 0) return null;
    const presetKey = (entry.preset_key as string) || "";
    const preset = presets.find((p) => p.key === presetKey);
    return {
      configured: true,
      presetName: preset?.name ?? presetKey ?? "自定义",
      vendor: preset?.notes ?? "",
      model: (entry.model as string) ?? "",
      apiUrl: (entry.api_url as string) ?? "",
      hasKey: !!(entry.api_key as string)?.length,
    };
  }

  function renderGroup(c: Capability, label: string, emoji: string) {
    const info = describeCap(c);
    const filled = !!info?.configured;
    return (
      <div
        key={c}
        style={{
          display: "flex",
          flexDirection: "column",
          gap: 8,
          marginBottom: 24,
        }}
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            fontSize: 13,
            fontWeight: 600,
            color: C.text,
          }}
        >
          <span style={{ fontSize: 16 }}>{emoji}</span>
          <span>{label}</span>
          <span
            style={{
              fontSize: 11,
              color: filled ? C.textDim : C.textFaint,
              fontWeight: 400,
              marginLeft: 4,
            }}
          >
            ({filled ? "已配" : "未配"})
          </span>
        </div>

        {filled && info ? (
          <button
            onClick={() => onPickCap(c)}
            style={{
              display: "flex",
              alignItems: "center",
              gap: 14,
              padding: "14px 18px",
              background: C.bgRow,
              border: `1px solid ${C.border}`,
              borderRadius: 8,
              cursor: "pointer",
              textAlign: "left",
              color: C.text,
            }}
            onMouseEnter={(e) => (e.currentTarget.style.background = C.bgRowActive)}
            onMouseLeave={(e) => (e.currentTarget.style.background = C.bgRow)}
          >
            <span
              style={{
                width: 10,
                height: 10,
                borderRadius: "50%",
                background: info.hasKey ? "#22c55e" : "#737373",
                flexShrink: 0,
              }}
            />
            <div style={{ flex: 1, minWidth: 0 }}>
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                  marginBottom: 4,
                }}
              >
                <span style={{ fontSize: 14, fontWeight: 500 }}>{info.presetName}</span>
                {info.vendor && (
                  <span
                    style={{
                      fontSize: 11,
                      color: C.textDim,
                      background: C.accentSoft,
                      padding: "1px 6px",
                      borderRadius: 3,
                    }}
                  >
                    {info.vendor}
                  </span>
                )}
              </div>
              <div
                style={{
                  fontSize: 12,
                  color: C.textDim,
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                }}
              >
                {info.apiUrl || "(未填 URL)"} · {info.model || "(未填 Model)"}
              </div>
            </div>
            <span style={{ fontSize: 14, color: C.textFaint }}>›</span>
          </button>
        ) : (
          <button
            onClick={() => onPickCap(c)}
            style={{
              padding: "14px 18px",
              background: "transparent",
              border: `1px dashed ${C.borderStrong}`,
              borderRadius: 8,
              color: C.textDim,
              cursor: "pointer",
              fontSize: 13,
              textAlign: "left",
            }}
          >
            + 暂无{label}, 点击配置
          </button>
        )}
      </div>
    );
  }

  return (
    <div
      style={{
        flex: 1,
        overflowY: "auto",
        padding: "24px 28px",
        background: C.bg,
      }}
    >
      {renderGroup("llm", "文本模型 (LLM)", "💬")}
      {renderGroup("image", "生图模型", "🎨")}
      {renderGroup("video", "生视频模型", "🎬")}

      <div
        style={{
          borderTop: `1px solid ${C.border}`,
          paddingTop: 16,
          marginTop: 8,
          fontSize: 11,
          color: C.textFaint,
          lineHeight: 1.6,
        }}
      >
        绿色圆点 = API Key 已配; 灰色圆点 = Key 未填。点击行修改该 cap。
        系统默认 (首页 AI 接入设置) 可被项目级覆盖; 项目级清空可恢复系统默认。
      </div>
    </div>
  );
}

// ── 子组件: 添加服务商页 ───────────────────────────────────
// 选 cap (文本/生图/生视频) + 选 preset (内置/用户) → 进编辑页填字段。
// ─────────────────────────────────────────────────────────
function AddPage(props: {
  presets: Preset[];
  onPickPreset: (cap: Capability, preset: Preset) => void;
}) {
  const { presets, onPickPreset } = props;
  const [addCap, setAddCap] = useState<Capability>("llm");

  const candidates = presets
    .filter((p) => p.mode === CAPABILITY_MATCH[addCap])
    .slice(0, 30);

  return (
    <div
      style={{
        flex: 1,
        overflowY: "auto",
        padding: "20px 28px",
        background: C.bg,
      }}
    >
      <div style={{ marginBottom: 18 }}>
        <div
          style={{
            fontSize: 12,
            color: C.textDim,
            marginBottom: 8,
          }}
        >
          1. 选择能力类型
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          {CAPABILITY_TYPES.map((c) => {
            const active = addCap === c;
            return (
              <button
                key={c}
                onClick={() => setAddCap(c)}
                style={{
                  flex: 1,
                  padding: "10px 14px",
                  background: active ? C.bgRowActive : C.bgRow,
                  border: `1px solid ${active ? C.accent : C.border}`,
                  borderRadius: 6,
                  color: active ? C.text : C.textDim,
                  fontSize: 13,
                  fontWeight: active ? 600 : 400,
                  cursor: "pointer",
                }}
              >
                {c === "llm" ? "💬 文本" : c === "image" ? "🎨 生图" : "🎬 生视频"}
              </button>
            );
          })}
        </div>
      </div>

      <div>
        <div
          style={{
            fontSize: 12,
            color: C.textDim,
            marginBottom: 8,
          }}
        >
          2. 选择预设 (内置 / 用户自建)
        </div>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))",
            gap: 8,
          }}
        >
          {candidates.map((p) => (
            <button
              key={p.key}
              onClick={() => onPickPreset(addCap, p)}
              style={{
                padding: "10px 12px",
                background: C.bgRow,
                border: `1px solid ${C.border}`,
                borderRadius: 6,
                color: C.text,
                cursor: "pointer",
                textAlign: "left",
                fontSize: 12,
                lineHeight: 1.5,
              }}
            >
              <div style={{ fontWeight: 500 }}>{p.name}</div>
              {p.notes && (
                <div style={{ fontSize: 11, color: C.textDim, marginTop: 2 }}>
                  {p.notes}
                </div>
              )}
            </button>
          ))}
          {candidates.length === 0 && (
            <div style={{ fontSize: 12, color: C.textFaint, padding: 12 }}>
              暂无 {CAPABILITY_LABEL[addCap]} 预设
            </div>
          )}
        </div>
      </div>

      <div
        style={{
          marginTop: 18,
          padding: "10px 14px",
          background: C.bgRow,
          border: `1px solid ${C.border}`,
          borderRadius: 6,
          fontSize: 11,
          color: C.textDim,
          lineHeight: 1.6,
        }}
      >
        点击预设后, 进入编辑页, 你需要填入 API Key 与 Model ID (Model ID 默认从预设带入, 可改)。
        如预设列表里没有, 进编辑页后选 "Custom" 即可手动填。
      </div>
    </div>
  );
}

export default ModelSettingsModal;
