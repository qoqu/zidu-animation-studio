"use client";
/**
 * ModelSettingsModal - 全局模型设置面板 (跟小狐狸画布一致)
 *
 * 47 个 AI_PRESETS (custom_http) + 12 个真实 provider (dashscope + mock) 全部预置,
 * 用户在每个 type (LLM/image/video/audio) 下选一个默认,
 * 持久化到 project.default_model_keys[type]。
 *
 * 节点级 model_key 下拉从此面板消费已配置的默认, 不再每个节点重复配。
 *
 * 数据源:
 *   1. 前端 AI_PRESETS (47 个, src/lib/presets.ts)  - 跟小狐狸画布完全一致
 *   2. 后端 GET /api/v1/providers (12 个) - 真实可调用的 dashscope + mock
 *
 * 持久化: PATCH /api/v1/projects/{id} default_model_keys: { type: key }
 *   - 真实 provider: key 形如 "image:dashscope:qwen-image-plus"
 *   - 预设: key 形如 "preset:seedream-5-lite" (前端识别 prefix, 节点级展开成 api_preset)
 */
import { useEffect, useMemo, useState } from "react";
import { Providers, Projects, type ProviderInfo, type ProviderType } from "@/lib/api";
import { AI_PRESETS, getPresetsGroupedByVendor, type AIPreset, type PresetMode } from "@/lib/presets";

/** 一个统一条目的形状, 来自 provider 或 preset */
type Entry = {
  /** modelKey 写盘时用 */
  key: string;
  /** UI 展示名 (model 名) */
  model: string;
  /** 来源标签 (dashscope / 火山豆包直连 / Agnes / AI X平台 / 自定义) */
  vendor: string;
  /** 类型 */
  type: ProviderType;
  /** 提示 */
  note: string;
  /** 费用文本 (跟 provider 一致; preset 没有价格显示 N/A) */
  cost: string;
  /** 能力标签 */
  caps: string[];
  /** 来源: real (后端 init 注册) 或 preset (前端静态) */
  source: "real" | "preset";
};

const VENDOR_LABEL: Record<string, string> = {
  dashscope: "阿里 DashScope",
  volces: "火山豆包直连",
  agnes: "Agnes",
  ai666: "AI X平台",
  custom: "自定义",
  openai: "OpenAI",
  mock: "本地 Mock",
  preset: "小狐狸预设", // 容器
  // 2026-07-11 新增国内大厂 + 聚合
  zhipu: "智谱 GLM",
  moonshot: "月之暗面 Kimi",
  deepseek: "DeepSeek",
  doubao: "字节豆包 LLM",
  siliconflow: "硅基流动",
  openrouter: "OpenRouter",
  anthropic: "Anthropic Claude",
};

const TYPE_LABEL: Record<ProviderType, string> = {
  llm: "🧠 LLM 模型",
  image: "🎨 图像模型",
  video: "🎬 视频模型",
  audio: "🔊 音频模型",
};

const TYPE_ORDER: ProviderType[] = ["llm", "image", "video", "audio"];

/** preset.key → 容器 vendor */
function presetVendor(key: string): string {
  if (key.startsWith("seedream") || key.startsWith("seedance") || key.startsWith("doubao-llm")) return "volces";
  if (key.startsWith("agnes")) return "agnes";
  if (key.startsWith("ai666")) return "ai666";
  if (key.startsWith("zhipu")) return "zhipu";
  if (key.startsWith("kimi") || key.startsWith("moonshot")) return "moonshot";
  if (key.startsWith("deepseek")) return "deepseek";
  if (key.startsWith("siliconflow")) return "siliconflow";
  if (key.startsWith("openrouter")) return "openrouter";
  if (key.startsWith("anthropic") || key.startsWith("custom-anthropic")) return "anthropic";
  if (key.startsWith("custom")) return "custom";
  if (key.startsWith("dashscope")) return "dashscope";
  return "preset";
}

function presetCost(_p: AIPreset): string {
  // 预设走 custom_http, 价格跟用户实际账户挂钩, UI 不报价
  return "N/A";
}

/** 2026-07-11 P1-UX-AddPreset: 把 model 名字转成 key 友好的 slug
 * 保留 a-z0-9- 中文保留, 空格/斜杠/点变 dash, 全小写 */
function slugifyModel(s: string): string {
  return s.trim().toLowerCase()
    .replace(/\s+/g, "-")
    .replace(/[/.]/g, "-")
    .replace(/[^a-z0-9\u4e00-\u9fa5-]/g, "")
    .replace(/-+/g, "-")
    .replace(/^-|-$/g, "");
}

/** 从 vendor 找该 vendor 的现有 preset 作模板
 * 优先级: 系统预设同 vendor > custom-llm (完全空白模板) */
function findTemplateForVendor(vendor: string, systemPresets: AIPreset[]): AIPreset {
  // volces 容器: seedream/seedance/doubao-llm
  if (vendor === "volces") {
    const d = systemPresets.find(p => p.key === "dashscope-llm");
    if (d) return d;
  }
  // 同 vendor 的第一个 preset 作模板
  const same = systemPresets.find(p => presetVendor(p.key) === vendor);
  if (same) return same;
  // fallback 到 custom-llm
  const fallback = systemPresets.find(p => p.key === "custom-llm");
  if (!fallback) throw new Error("custom-llm template missing");
  return fallback;
}

/** vendor 的 key 前缀 (跟 presetVendor 反向) */
function vendorKeyPrefix(vendor: string): string {
  switch (vendor) {
    case "volces": return "doubao";
    case "moonshot": return "kimi";
    case "anthropic": return "anthropic";
    case "custom": return "custom";
    default: return vendor; // zhipu/deepseek/siliconflow/openrouter/dashscope
  }
}

function providerToEntry(p: ProviderInfo): Entry {
  const cost = (() => {
    if (p.cost_unit === "free" || p.cost_rmb === 0) return "免费";
    if (p.cost_unit === "per_image") return `¥${p.cost_rmb.toFixed(3)}/张`;
    if (p.cost_unit === "per_5s_video") return `¥${p.cost_rmb.toFixed(2)}/5s`;
    if (p.cost_unit === "per_call") return `¥${p.cost_rmb.toFixed(3)}/次`;
    return `¥${p.cost_rmb.toFixed(3)}`;
  })();
  return {
    key: p.key,
    model: p.model,
    vendor: p.vendor,
    type: p.type,
    note: "",
    cost,
    caps: p.capabilities || [],
    source: "real",
  };
}

function presetToEntry(p: AIPreset): Entry {
  const type: ProviderType = p.mode === "llm" ? "llm" : p.mode === "image" ? "image" : "video";
  return {
    key: `preset:${p.key}`,
    model: p.name,
    vendor: presetVendor(p.key),
    type,
    note: p.note,
    cost: presetCost(p),
    caps: p.mode ? [p.requestMode] : [],
    source: "preset",
  };
}

type Props = {
  open: boolean;
  onClose: () => void;
  projectId?: string;
  initialDefaultKeys?: Record<string, string>;
};

export default function ModelSettingsModal({ open, onClose, projectId, initialDefaultKeys }: Props) {
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  // selected: { type: modelKey } - 每个 type 单选一个默认
  const [selected, setSelected] = useState<Partial<Record<ProviderType, string>>>({});
  const [saving, setSaving] = useState(false);
  const [search, setSearch] = useState("");
  const [showSource, setShowSource] = useState<"all" | "real" | "preset">("all");

  // 2026-07-11 P1-UX-AddPreset: 用户自添加预设 (localStorage 持久化)
  // 每个 vendor 标题旁 + 号 → 加该 vendor 的一个新 model preset
  const [userPresets, setUserPresets] = useState<AIPreset[]>(() => {
    if (typeof window === "undefined") return [];
    try {
      const raw = localStorage.getItem("zidu_user_presets_v1");
      if (!raw) return [];
      const arr = JSON.parse(raw);
      return Array.isArray(arr) ? (arr as AIPreset[]) : [];
    } catch {
      return [];
    }
  });
  const [addPresetOpen, setAddPresetOpen] = useState<string | null>(null);
  const [addPresetModel, setAddPresetModel] = useState("");
  const [addPresetNote, setAddPresetNote] = useState("");

  // 全部 entries
  const allEntries = useMemo(() => {
    const real = providers.map(providerToEntry);
    const allPresets = [...AI_PRESETS, ...userPresets];
    const preset = allPresets.map(presetToEntry);
    return [...real, ...preset];
  }, [providers, userPresets]);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    setError("");
    Providers.list()
      .then((res) => {
        setProviders(res.providers || []);
        const init: Partial<Record<ProviderType, string>> = { ...(initialDefaultKeys || {}) };
        const fixed: Partial<Record<ProviderType, string>> = {};
        for (const t of TYPE_ORDER) {
          if (init[t]) {
            // 验证: 是真实 provider 或预设都接受
            const ok = (res.providers || []).some((p) => p.key === init[t])
              || AI_PRESETS.some((p) => `preset:${p.key}` === init[t]);
            if (ok) {
              fixed[t] = init[t];
              continue;
            }
          }
          // 选默认值: 优先真实 (dashscope), 否则第一个
          const real = (res.providers || []).find((p) => p.type === t);
          const preset = AI_PRESETS.find((p) => p.mode === (t === "llm" ? "llm" : t));
          fixed[t] = real?.key || (preset ? `preset:${preset.key}` : "");
        }
        setSelected(fixed);
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setLoading(false));
  }, [open, initialDefaultKeys]);

  // 按 type 分组
  const grouped = useMemo(() => {
    const q = search.trim().toLowerCase();
    let list = allEntries;
    if (q) {
      list = list.filter((e) =>
        e.model.toLowerCase().includes(q) ||
        e.key.toLowerCase().includes(q) ||
        (VENDOR_LABEL[e.vendor] || e.vendor).toLowerCase().includes(q) ||
        e.note.toLowerCase().includes(q)
      );
    }
    if (showSource !== "all") list = list.filter((e) => e.source === showSource);
    // groupBy type -> vendor -> entries
    const byType: Record<ProviderType, Record<string, Entry[]>> = {
      llm: {}, image: {}, video: {}, audio: {},
    };
    for (const e of list) {
      if (!byType[e.type][e.vendor]) byType[e.type][e.vendor] = [];
      byType[e.type][e.vendor].push(e);
    }
    return byType;
  }, [allEntries, search, showSource]);

  const setFor = (type: ProviderType, key: string) => {
    setSelected((prev) => ({ ...prev, [type]: key }));
  };

  // 2026-07-11 P1-UX-AddPreset: 提交添加预设
  const submitAddPreset = () => {
    const model = addPresetModel.trim();
    if (!model) {
      setError("Model 名字不能为空");
      return;
    }
    if (!addPresetOpen) return;
    const vendor = addPresetOpen;
    const tmpl = findTemplateForVendor(vendor, AI_PRESETS);
    const slug = slugifyModel(model);
    if (!slug) {
      setError("Model 名字无法转成 key (转 slugify 后为空)");
      return;
    }
    const prefix = vendorKeyPrefix(vendor);
    const newKey = `${prefix}-${slug}`;
    // 冲撞检查 (系统预设 + 已加 user preset)
    const allKeys = new Set([...AI_PRESETS.map(p => p.key), ...userPresets.map(p => p.key)]);
    if (allKeys.has(newKey)) {
      setError(`Key 冲突: ${newKey} 已存在, 换个 model 名字`);
      return;
    }
    const newPreset: AIPreset = {
      ...tmpl,
      key: newKey,
      name: model,
      model: model,
      note: addPresetNote.trim() || `用户自加 (${VENDOR_LABEL[vendor] || vendor})`,
    };
    const next = [...userPresets, newPreset];
    setUserPresets(next);
    try {
      localStorage.setItem("zidu_user_presets_v1", JSON.stringify(next));
    } catch {
      // localStorage 满或禁止, 不阻塞 UI
    }
    setError("");
    setAddPresetOpen(null);
    setAddPresetModel("");
    setAddPresetNote("");
  };

  // 2026-07-11 P1-UX-AddPreset: 删除用户自加预设
  const removeUserPreset = (key: string, type: ProviderType) => {
    const next = userPresets.filter(p => p.key !== key);
    setUserPresets(next);
    try {
      localStorage.setItem("zidu_user_presets_v1", JSON.stringify(next));
    } catch {}
    if (selected[type] === key) {
      const cleared = { ...selected };
      delete cleared[type];
      setSelected(cleared);
    }
  };

  const userPresetKeys = useMemo(() => new Set(userPresets.map(p => p.key)), [userPresets]);

  const save = async () => {
    if (!projectId) {
      onClose();
      return;
    }
    setSaving(true);
    setError("");
    try {
      await Projects.update(projectId, { default_model_keys: selected as Record<string, string> });
      onClose();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  if (!open) return null;

  const totalCount = allEntries.length;
  const realCount = allEntries.filter((e) => e.source === "real").length;
  const presetCount = allEntries.filter((e) => e.source === "preset").length;

  return (
    <div style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,0.7)", display: "flex", alignItems: "center", justifyContent: "center", zIndex: 200 }}>
      <div style={{ background: "#171717", border: "1px solid #404040", borderRadius: 8, width: "min(900px, 96vw)", maxHeight: "90vh", display: "flex", flexDirection: "column" }}>
        <header style={{ padding: "16px 20px", borderBottom: "1px solid #262626", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div>
            <h2 style={{ fontSize: 16, fontWeight: 600, margin: 0 }}>⚙️ 模型设置</h2>
            <p style={{ fontSize: 12, color: "#737373", marginTop: 4 }}>
              {loading ? "加载中..." : `共 ${totalCount} 个模型 (${realCount} 真实可调 + ${presetCount} 小狐狸预设)`}
              {projectId ? " · 当前项目默认" : " · (只读模式, 进入项目后可保存)"}
            </p>
          </div>
          <button onClick={onClose} style={{ background: "transparent", color: "#a3a3a3", border: "none", fontSize: 20, cursor: "pointer" }}>×</button>
        </header>

        <div style={{ padding: "10px 20px", borderBottom: "1px solid #262626", display: "flex", gap: 8, alignItems: "center" }}>
          <input
            placeholder="搜索模型名 / key / 厂商 / 备注..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ flex: 1, padding: "8px 12px", background: "#0a0a0a", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 4, fontSize: 13 }}
          />
          <select value={showSource} onChange={(e) => setShowSource(e.target.value as "all" | "real" | "preset")}
                  style={{ padding: "8px 12px", background: "#0a0a0a", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 4, fontSize: 12 }}>
            <option value="all">全部</option>
            <option value="real">仅真实 ({realCount})</option>
            <option value="preset">仅预设 ({presetCount})</option>
          </select>
        </div>

        {error && <div style={{ padding: "10px 20px", background: "#7f1d1d", color: "#fecaca", fontSize: 12 }}>{error}</div>}

        <div style={{ flex: 1, overflow: "auto", padding: 20 }}>
          {TYPE_ORDER.map((t) => {
            const vendors = grouped[t];
            const total = Object.values(vendors).reduce((s, arr) => s + arr.length, 0);
            if (total === 0 && !loading) return null;
            return (
              <section key={t} style={{ marginBottom: 24 }}>
                <h3 style={{ fontSize: 14, fontWeight: 600, color: "#e5e5e5", marginBottom: 8, display: "flex", alignItems: "center", gap: 8 }}>
                  {TYPE_LABEL[t]}
                  <span style={{ fontSize: 11, color: "#737373", fontWeight: 400 }}>({total})</span>
                  {selected[t] && (
                    <span style={{ fontSize: 11, color: "#60a5fa", fontWeight: 400, marginLeft: "auto" }}>
                      ✓ {allEntries.find((e) => e.key === selected[t])?.model || selected[t]}
                    </span>
                  )}
                </h3>
                {Object.entries(vendors).map(([vendor, list]) => (
                  <div key={vendor} style={{ marginBottom: 12 }}>
                    <div style={{ fontSize: 11, color: "#a3a3a3", marginBottom: 6, fontWeight: 500, display: "flex", alignItems: "center", gap: 6 }}>
                      <span>{VENDOR_LABEL[vendor] || vendor}</span>
                      <span style={{ fontSize: 10, color: "#525252", fontWeight: 400 }}>({list.length})</span>
                      {/* 2026-07-11 P1-UX-AddPreset: + 号加预设 (仅预设 vendor, 不限 LLM/image/video) */}
                      <button
                        onClick={(ev) => {
                          ev.stopPropagation();
                          setAddPresetOpen(vendor);
                          setAddPresetModel("");
                          setAddPresetNote("");
                        }}
                        title={`为 ${VENDOR_LABEL[vendor] || vendor} 增加预设`}
                        style={{ marginLeft: "auto", padding: "1px 7px", background: "transparent", color: "#10b981", border: "1px solid #10b981", borderRadius: 3, fontSize: 11, cursor: "pointer", lineHeight: 1.4, fontWeight: "bold" }}
                        onMouseEnter={(e) => { (e.currentTarget as HTMLButtonElement).style.background = "#10b981"; (e.currentTarget as HTMLButtonElement).style.color = "#0a0a0a"; }}
                        onMouseLeave={(e) => { (e.currentTarget as HTMLButtonElement).style.background = "transparent"; (e.currentTarget as HTMLButtonElement).style.color = "#10b981"; }}
                      >+</button>
                    </div>
                    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(240px, 1fr))", gap: 6 }}>
                      {list.map((e) => {
                        const on = selected[t] === e.key;
                        return (
                          <div
                            key={e.key}
                            onClick={() => setFor(t, e.key)}
                            title={e.note || e.key}
                            style={{
                              padding: "8px 10px",
                              background: on ? "#1e3a8a" : "#0a0a0a",
                              border: on ? "1px solid #3b82f6" : "1px solid #262626",
                              borderRadius: 5,
                              cursor: "pointer",
                              transition: "all 0.12s",
                              position: "relative",
                            }}
                          >
                            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 2 }}>
                              <span style={{ fontSize: 12, fontWeight: on ? 600 : 500, color: on ? "#dbeafe" : "#e5e5e5", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                                {e.model}
                              </span>
                              <span style={{ fontSize: 10, color: on ? "#93c5fd" : "#737373", flexShrink: 0, marginLeft: 6 }}>{e.cost}</span>
                            </div>
                            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                              <span style={{ fontSize: 9, color: "#525252", fontFamily: "monospace", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: 160 }}>{e.key}</span>
                              <div style={{ display: "flex", gap: 4, alignItems: "center", flexShrink: 0 }}>
                                {e.source === "preset" && (
                                  <span style={{ fontSize: 8, padding: "1px 4px", background: userPresetKeys.has(e.key) ? "#10b981" : "#7c3aed", color: "#fff", borderRadius: 2 }}>{userPresetKeys.has(e.key) ? "自加" : "预设"}</span>
                                )}
                                {userPresetKeys.has(e.key) && (
                                  <button
                                    onClick={(ev) => { ev.stopPropagation(); removeUserPreset(e.key, t); }}
                                    title="删除这个用户自加预设"
                                    style={{ padding: "0 5px", background: "transparent", color: "#ef4444", border: "1px solid #ef4444", borderRadius: 2, fontSize: 10, cursor: "pointer", lineHeight: 1.4, fontWeight: "bold" }}
                                    onMouseEnter={(ev) => { (ev.currentTarget as HTMLButtonElement).style.background = "#ef4444"; (ev.currentTarget as HTMLButtonElement).style.color = "#fff"; }}
                                    onMouseLeave={(ev) => { (ev.currentTarget as HTMLButtonElement).style.background = "transparent"; (ev.currentTarget as HTMLButtonElement).style.color = "#ef4444"; }}
                                  >×</button>
                                )}
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </section>
            );
          })}
        </div>

        <footer style={{ padding: "12px 20px", borderTop: "1px solid #262626", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div style={{ fontSize: 11, color: "#737373" }}>
            节点级 model_key 优先, 回落项目级 (此处), 再次回落硬编码默认
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <button onClick={onClose} style={{ padding: "8px 16px", background: "transparent", color: "#a3a3a3", border: "1px solid #404040", borderRadius: 4, fontSize: 13 }}>关闭</button>
            {projectId && (
              <button onClick={save} disabled={saving} style={{ padding: "8px 16px", background: "#3b82f6", color: "white", border: "none", borderRadius: 4, fontSize: 13, opacity: saving ? 0.6 : 1 }}>
                {saving ? "保存中..." : "保存到项目"}
              </button>
            )}
          </div>
        </footer>

        {/* 2026-07-11 P1-UX-AddPreset: + 号弹窗 — 加预设 model */}
        {addPresetOpen && (
          <div
            onClick={() => { setAddPresetOpen(null); setAddPresetModel(""); setAddPresetNote(""); setError(""); }}
            style={{ position: "absolute", top: 0, left: 0, right: 0, bottom: 0, background: "rgba(0,0,0,0.6)", display: "flex", alignItems: "center", justifyContent: "center", zIndex: 50 }}
          >
            <div onClick={(e) => e.stopPropagation()} style={{ background: "#171717", border: "1px solid #404040", borderRadius: 6, padding: 16, width: 360, maxWidth: "90%" }}>
              <div style={{ fontSize: 13, color: "#e5e5e5", fontWeight: 500, marginBottom: 4 }}>
                为 {VENDOR_LABEL[addPresetOpen] || addPresetOpen} 增加预设
              </div>
              <div style={{ fontSize: 10, color: "#737373", marginBottom: 12 }}>
                继承该 vendor 的 URL/请求头, 只填 model 名字。保存到浏览器 localStorage, 不上传服务器。
              </div>
              <div style={{ fontSize: 10, color: "#a3a3a3", marginBottom: 4 }}>Model 名字 *</div>
              <input
                autoFocus
                value={addPresetModel}
                onChange={(e) => setAddPresetModel(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") submitAddPreset(); if (e.key === "Escape") setAddPresetOpen(null); }}
                placeholder="例如: glm-4-air / kimi-k2-0711-preview / deepseek-coder"
                style={{ width: "100%", padding: "6px 8px", background: "#0a0a0a", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 4, fontSize: 12, marginBottom: 10, fontFamily: "monospace" }}
              />
              <div style={{ fontSize: 10, color: "#a3a3a3", marginBottom: 4 }}>备注 (可选)</div>
              <input
                value={addPresetNote}
                onChange={(e) => setAddPresetNote(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter") submitAddPreset(); if (e.key === "Escape") setAddPresetOpen(null); }}
                placeholder="例如: 智谱轻量版 / Kimi 2 代"
                style={{ width: "100%", padding: "6px 8px", background: "#0a0a0a", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 4, fontSize: 12, marginBottom: 12, fontFamily: "monospace" }}
              />
              {error && addPresetOpen && (
                <div style={{ fontSize: 11, color: "#ef4444", marginBottom: 10 }}>{error}</div>
              )}
              <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
                <button onClick={() => { setAddPresetOpen(null); setAddPresetModel(""); setAddPresetNote(""); setError(""); }} style={{ padding: "6px 12px", background: "transparent", color: "#a3a3a3", border: "1px solid #404040", borderRadius: 4, fontSize: 12, cursor: "pointer" }}>取消</button>
                <button onClick={submitAddPreset} style={{ padding: "6px 12px", background: "#10b981", color: "#0a0a0a", border: "none", borderRadius: 4, fontSize: 12, cursor: "pointer", fontWeight: 600 }}>添加预设</button>
              </div>
            </div>
          </div>
        )}

      </div>
    </div>
  );
}
