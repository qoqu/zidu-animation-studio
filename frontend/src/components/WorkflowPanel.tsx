"use client";
import { useEffect, useState, useCallback, useRef } from "react";
import { Workflow, STAGE_META, STAGE_ORDER, type StageID, type WorkflowRun, type RunState, Projects, Providers, type ProviderInfo } from "@/lib/api";

type Props = {
  projectId: string;
  onClose: () => void;
};

const STATE_COLORS: Record<RunState | "idle", string> = {
  idle: "#404040",
  pending: "#737373",
  running: "#3b82f6",
  succeeded: "#10b981",
  failed: "#ef4444",
};

const STATE_ICONS: Record<RunState | "idle", string> = {
  idle: "○",
  pending: "◐",
  running: "◑",
  succeeded: "●",
  failed: "✕",
};

export default function WorkflowPanel({ projectId, onClose }: Props) {
  const [runs, setRuns] = useState<WorkflowRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState<string | null>(null); // stage_id currently running
  const [error, setError] = useState("");
  const [expandedStage, setExpandedStage] = useState<StageID | null>(null);
  const [sourceText, setSourceText] = useState("");
  const [showSourceInput, setShowSourceInput] = useState(false);
  const [fileName, setFileName] = useState("");
  const [showModelConfig, setShowModelConfig] = useState(false);
  const [llmProviders, setLlmProviders] = useState<ProviderInfo[]>([]);
  const [llmLoading, setLlmLoading] = useState(false);
  const [llmSaved, setLlmSaved] = useState("");
  const [projectKeys, setProjectKeys] = useState<Record<string, string>>({});
  // Custom LLM input state
  const [customLLMUrl, setCustomLLMUrl] = useState("");
  const [customLLMKey, setCustomLLMKey] = useState("");
  const [customLLMModel, setCustomLLMModel] = useState("");
  const [customLLMTarget, setCustomLLMTarget] = useState<string>(""); // "llm" or stageId
  const [showCustomLLMForm, setShowCustomLLMForm] = useState(false);
  const pollRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Stages that need LLM model selection
  const LLM_STAGES: StageID[] = ["stage_0", "stage_0_5", "stage_2", "stage_4", "stage_8"];

  const load = useCallback(async () => {
    try {
      const [state, proj] = await Promise.all([
        Workflow.getState(projectId),
        Projects.get(projectId),
      ]);
      setRuns(state.runs || []);
      setProjectKeys(proj.default_model_keys || {});
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    load();
  }, [load]);

  // Poll while any stage is running
  useEffect(() => {
    const hasRunning = runs.some((r) => r.state === "running" || r.state === "pending");
    if (hasRunning && !pollRef.current) {
      pollRef.current = setTimeout(() => {
        pollRef.current = null;
        load();
      }, 2000);
    }
    return () => {
      if (pollRef.current) {
        clearTimeout(pollRef.current);
        pollRef.current = null;
      }
    };
  }, [runs, load]);

  const setStageModel = async (stageId: StageID, modelKey: string) => {
    try {
      const newKeys = { ...projectKeys, [stageId]: modelKey };
      setProjectKeys(newKeys);
      await Projects.update(projectId, { default_model_keys: newKeys });
      setLlmSaved(stageId);
      setTimeout(() => setLlmSaved(""), 2000);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  // Save custom LLM config as base64-encoded key
  const saveCustomLLM = async () => {
    if (!customLLMUrl || !customLLMModel) return;
    const payload = JSON.stringify({ api_url: customLLMUrl, api_key: customLLMKey, model: customLLMModel });
    // base64 encode
    const b64 = btoa(unescape(encodeURIComponent(payload)));
    const key = `custom:llm:${b64}`;
    const target = customLLMTarget || "llm";
    const newKeys = { ...projectKeys, [target]: key };
    setProjectKeys(newKeys);
    try {
      await Projects.update(projectId, { default_model_keys: newKeys });
      setLlmSaved(target);
      setTimeout(() => setLlmSaved(""), 2000);
      setShowCustomLLMForm(false);
      setCustomLLMUrl(""); setCustomLLMKey(""); setCustomLLMModel(""); setCustomLLMTarget("");
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const runStage = async (stageId: StageID) => {
    setRunning(stageId);
    setError("");
    try {
      const params: Record<string, unknown> = {};
      if (stageId === "stage_0" && sourceText.trim()) {
        params.source_text = sourceText.trim();
      }
      await Workflow.runStage(projectId, stageId, params);
      await load();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setRunning(null);
    }
  };

  const runAll = async () => {
    setError("");
    for (const stageId of STAGE_ORDER) {
      const existing = latestRun(stageId);
      if (existing?.state === "succeeded") continue; // skip already done
      setRunning(stageId);
      try {
        const params: Record<string, unknown> = {};
        if (stageId === "stage_0" && sourceText.trim()) {
          params.source_text = sourceText.trim();
        }
        await Workflow.runStage(projectId, stageId, params);
        await load();
      } catch (e: unknown) {
        setError(e instanceof Error ? e.message : String(e));
        setRunning(null);
        break; // stop on error
      }
    }
    setRunning(null);
  };

  const latestRun = (stageId: StageID): WorkflowRun | undefined => {
    const stageRuns = runs.filter((r) => r.stage_id === stageId);
    if (stageRuns.length === 0) return undefined;
    return stageRuns.sort((a, b) => (b.started_at || "").localeCompare(a.started_at || ""))[0];
  };

  const succeededCount = STAGE_ORDER.filter((s) => latestRun(s)?.state === "succeeded").length;
  const failedCount = STAGE_ORDER.filter((s) => latestRun(s)?.state === "failed").length;
  const runningCount = STAGE_ORDER.filter((s) => {
    const s2 = latestRun(s)?.state;
    return s2 === "running" || s2 === "pending";
  }).length;

  return (
    <div style={{
      position: "fixed", right: 0, top: 0, bottom: 0, width: 400,
      background: "#0a0a0a", borderLeft: "1px solid #262626",
      display: "flex", flexDirection: "column", zIndex: 200,
      boxShadow: "-4px 0 16px rgba(0,0,0,0.3)",
    }}>
      {/* Header */}
      <div style={{ padding: "12px 16px", borderBottom: "1px solid #262626", display: "flex", alignItems: "center", gap: 8 }}>
        <h2 style={{ fontSize: 15, fontWeight: 600, flex: 1 }}>🔄 工作流流水线</h2>
        <span style={{ fontSize: 11, color: "#737373" }}>
          {succeededCount}/16 完成
          {runningCount > 0 && ` · ${runningCount} 运行中`}
          {failedCount > 0 && ` · ${failedCount} 失败`}
        </span>
        <button onClick={onClose} style={{ background: "transparent", border: "none", color: "#737373", fontSize: 18, cursor: "pointer" }}>×</button>
      </div>

      {error && (
        <div style={{ padding: "8px 16px", background: "#7f1d1d", color: "#fecaca", fontSize: 12 }}>
          ⚠ {error}
          <button onClick={() => setError("")} style={{ float: "right", background: "transparent", border: "none", color: "#fecaca" }}>×</button>
        </div>
      )}

      {/* Model config panel */}
      {showModelConfig && (
        <div style={{ padding: "12px 16px", borderBottom: "1px solid #262626", background: "#0f0f0f" }}>
          <label style={{ fontSize: 11, color: "#737373", display: "block", marginBottom: 4 }}>全局默认 LLM (所有 Stage 的兜底)</label>
          {llmLoading ? (
            <div style={{ fontSize: 12, color: "#525252" }}>加载模型列表…</div>
          ) : (
            <select
              value={projectKeys["llm"] || ""}
              onChange={async (e) => {
                const v = e.target.value;
                const newKeys = { ...projectKeys, llm: v };
                setProjectKeys(newKeys);
                try {
                  await Projects.update(projectId, { default_model_keys: newKeys });
                  setLlmSaved("global");
                  setTimeout(() => setLlmSaved(""), 2000);
                } catch (err) {
                  setError(err instanceof Error ? err.message : String(err));
                }
              }}
              style={{ width: "100%", padding: 6, background: "#171717", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 4, fontSize: 12 }}
            >
              <option value="">-- 默认使用 mock --</option>
              {llmProviders.map((p) => (
                <option key={p.key} value={p.key}>
                  {p.model} ({p.vendor}){p.cost_rmb > 0 ? ` ¥${p.cost_rmb}/次` : " 免费"}
                </option>
              ))}
            </select>
          )}
          {llmSaved === "global" && <div style={{ fontSize: 11, color: "#10b981", marginTop: 4 }}>✓ 全局默认已保存</div>}
          {(projectKeys["llm"] === "llm:mock:mock-chat" || !projectKeys["llm"]) && (
            <div style={{ fontSize: 11, color: "#f59e0b", marginTop: 4 }}>⚠ 未配真 LLM，Stage 0/0.5/2/4/8 将用 mock（假数据）</div>
          )}
          {/* Custom LLM config */}
          <div style={{ marginTop: 8, paddingTop: 8, borderTop: "1px solid #1a1a1a" }}>
            {showCustomLLMForm ? (
              <div>
                <label style={{ fontSize: 11, color: "#9ca3af", display: "block", marginBottom: 4 }}>
                  自定义 LLM (OpenAI兼容接口)
                </label>
                <select
                  value={customLLMTarget}
                  onChange={(e) => setCustomLLMTarget(e.target.value)}
                  style={{ width: "100%", padding: 4, background: "#171717", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 3, fontSize: 11, marginBottom: 4 }}
                >
                  <option value="llm">应用子：全局默认</option>
                  {LLM_STAGES.map((s) => (
                    <option key={s} value={s}>应用子：{STAGE_META[s]?.label}</option>
                  ))}
                </select>
                <input
                  type="text"
                  value={customLLMUrl}
                  onChange={(e) => setCustomLLMUrl(e.target.value)}
                  placeholder="API URL (如 https://api.openai.com/v1/chat/completions)"
                  style={{ width: "100%", padding: 6, background: "#171717", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 3, fontSize: 11, marginBottom: 4, boxSizing: "border-box" }}
                />
                <input
                  type="text"
                  value={customLLMKey}
                  onChange={(e) => setCustomLLMKey(e.target.value)}
                  placeholder="API Key (可选)"
                  style={{ width: "100%", padding: 6, background: "#171717", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 3, fontSize: 11, marginBottom: 4, boxSizing: "border-box" }}
                />
                <input
                  type="text"
                  value={customLLMModel}
                  onChange={(e) => setCustomLLMModel(e.target.value)}
                  placeholder="模型名 (如 gpt-4o / deepseek-chat / claude-3-5-sonnet)"
                  style={{ width: "100%", padding: 6, background: "#171717", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 3, fontSize: 11, marginBottom: 6, boxSizing: "border-box" }}
                />
                <div style={{ display: "flex", gap: 4 }}>
                  <button
                    onClick={saveCustomLLM}
                    disabled={!customLLMUrl || !customLLMModel}
                    style={{ padding: "4px 10px", background: (!customLLMUrl || !customLLMModel) ? "#1a1a1a" : "#1e40af", border: "none", color: "white", borderRadius: 3, fontSize: 11, cursor: (!customLLMUrl || !customLLMModel) ? "not-allowed" : "pointer" }}
                  >保存</button>
                  <button onClick={() => { setShowCustomLLMForm(false); setCustomLLMUrl(""); setCustomLLMKey(""); setCustomLLMModel(""); setCustomLLMTarget(""); }} style={{ padding: "4px 10px", background: "transparent", border: "1px solid #404040", color: "#a3a3a3", borderRadius: 3, fontSize: 11 }}>取消</button>
                </div>
              </div>
            ) : (
              <button onClick={() => setShowCustomLLMForm(true)} style={{ padding: "4px 10px", background: "transparent", border: "1px solid #404040", color: "#a3a3a3", borderRadius: 3, fontSize: 11, cursor: "pointer" }}>
                + 添加自定义 LLM
              </button>
            )}
            {Object.entries(projectKeys).filter(([, v]) => v.startsWith("custom:llm:")).length > 0 && (
              <div style={{ fontSize: 11, color: "#10b981", marginTop: 4 }}>✓ 已配置自定义 LLM</div>
            )}
          </div>
          <div style={{ fontSize: 11, color: "#525252", marginTop: 6, lineHeight: 1.5 }}>展开各 LLM Stage 可单独配置模型。Stage 级别优先于全局默认。</div>
          <button onClick={() => setShowModelConfig(false)} style={{ marginTop: 6, padding: "4px 10px", background: "transparent", border: "1px solid #404040", color: "#a3a3a3", borderRadius: 3, fontSize: 11 }}>收起</button>
        </div>
      )}

      {/* Source text input for Stage 0 */}
      {showSourceInput && (
        <div style={{ padding: "12px 16px", borderBottom: "1px solid #262626", background: "#0f0f0f" }}>
          <label style={{ fontSize: 11, color: "#737373", display: "block", marginBottom: 4 }}>小说原文 (Stage 0 输入)</label>
          <textarea
            value={sourceText}
            onChange={(e) => setSourceText(e.target.value)}
            rows={6}
            placeholder="粘贴小说原文... Stage 0 会用 LLM 拆分为分集剧本"
            style={{ width: "100%", padding: 8, background: "#171717", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 4, fontSize: 12, fontFamily: "monospace", resize: "vertical" }}
          />
          <div style={{ display: "flex", gap: 8, marginTop: 4, alignItems: "center" }}>
            <button onClick={() => setShowSourceInput(false)} style={{ padding: "4px 10px", background: "transparent", border: "1px solid #404040", color: "#a3a3a3", borderRadius: 3, fontSize: 11 }}>收起</button>
            <label style={{ padding: "4px 10px", background: "transparent", border: "1px solid #404040", color: "#a3a3a3", borderRadius: 3, fontSize: 11, cursor: "pointer", display: "inline-block" }}>
              📂 导入文件
              <input
                type="file"
                accept=".md,.txt"
                style={{ display: "none" }}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (!file) return;
                  const reader = new FileReader();
                  reader.onload = () => {
                    const text = String(reader.result || "");
                    setSourceText(text);
                    setFileName(file.name);
                  };
                  reader.readAsText(file, "utf-8");
                  e.target.value = "";
                }}
              />
            </label>
            {fileName && <span style={{ fontSize: 10, color: "#525252" }}>已导入: {fileName}</span>}
          </div>
        </div>
      )}

      {/* Action bar */}
      <div style={{ padding: "8px 16px", borderBottom: "1px solid #262626", display: "flex", gap: 8 }}>
        <button
          onClick={runAll}
          disabled={running !== null}
          style={{
            flex: 1, padding: "8px 12px",
            background: running !== null ? "#1e3a8a" : "#3b82f6",
            color: "white", border: "none", borderRadius: 4, fontSize: 13,
            cursor: running !== null ? "not-allowed" : "pointer",
            opacity: running !== null ? 0.7 : 1,
          }}
        >
          {running !== null ? `⏳ ${STAGE_META[running as StageID]?.label}...` : "▶ 全链路执行"}
        </button>
        <button
          onClick={() => setShowSourceInput((s) => !s)}
          style={{
            padding: "8px 12px", background: showSourceInput ? "#262626" : "transparent",
            border: "1px solid #404040", color: "#a3a3a3", borderRadius: 4, fontSize: 12,
          }}
        >
          📝 输入
        </button>
        <button
          onClick={async () => {
            setShowModelConfig((s) => !s);
            if (!llmProviders.length) {
              setLlmLoading(true);
              try {
                const resp = await Providers.list();
                const llms = resp.providers.filter((p) => p.type === "llm");
                setLlmProviders(llms);
              } catch (e) {
                setError(e instanceof Error ? e.message : String(e));
              } finally {
                setLlmLoading(false);
              }
            }
          }}
          style={{
            padding: "8px 12px", background: showModelConfig ? "#262626" : "transparent",
            border: "1px solid #404040", color: "#a3a3a3", borderRadius: 4, fontSize: 12,
          }}
        >
          ⚙️ 模型
        </button>
      </div>

      {/* Stage list */}
      <div style={{ flex: 1, overflowY: "auto", padding: "8px 0" }}>
        {loading ? (
          <div style={{ padding: 24, textAlign: "center", color: "#737373" }}>加载中…</div>
        ) : (
          STAGE_ORDER.map((stageId, idx) => {
            const meta = STAGE_META[stageId];
            const run = latestRun(stageId);
            const state: RunState | "idle" = run?.state || "idle";
            const isExpanded = expandedStage === stageId;
            const isThisRunning = running === stageId;

            // Parse output for summary
            let summary = "";
            let gateScore = "";
            if (run?.output_json) {
              try {
                const out = JSON.parse(run.output_json);
                const data = out.data || {};
                const parts: string[] = [];
                if (data.total !== undefined) parts.push(`${data.total} 项`);
                if (data.total_episodes !== undefined) parts.push(`${data.total_episodes} 集`);
                if (data.total_shots !== undefined) parts.push(`${data.total_shots} 镜`);
                if (data.total_artifacts !== undefined) parts.push(`${data.total_artifacts} 资产`);
                if (data.characters !== undefined) parts.push(`${data.characters.length || data.characters} 角色`);
                if (data.scenes !== undefined) parts.push(`${data.scenes.length || data.scenes} 场景`);
                if (data.props !== undefined) parts.push(`${data.props.length || data.props} 道具`);
                if (data.panels !== undefined) parts.push(`${data.panels.length} 分镜`);
                if (data.images !== undefined) parts.push(`${data.images.length} 图`);
                if (data.videos !== undefined) parts.push(`${data.videos.length} 视频`);
                if (data.subtitles !== undefined) parts.push(`${data.subtitles.length} 字幕`);
                if (data.masters !== undefined) parts.push(`${data.masters.length} 成片`);
                if (data.deliverables !== undefined) parts.push(`${data.deliverables.length} 交付`);
                if (data.total_cost_rmb !== undefined) parts.push(`¥${data.total_cost_rmb}`);
                summary = parts.join(" · ");
              } catch {}
            }
            if (run?.gate_json) {
              try {
                const gate = JSON.parse(run.gate_json);
                if (gate.score !== undefined) gateScore = `${gate.score}分`;
              } catch {}
            }

            return (
              <div key={stageId} style={{ borderBottom: "1px solid #1a1a1a" }}>
                <div
                  onClick={() => setExpandedStage(isExpanded ? null : stageId)}
                  style={{
                    padding: "10px 16px", display: "flex", alignItems: "center", gap: 10,
                    cursor: "pointer", transition: "background 0.15s",
                    background: isExpanded ? "#171717" : "transparent",
                  }}
                  onMouseEnter={(e) => { if (!isExpanded) e.currentTarget.style.background = "#0f0f0f"; }}
                  onMouseLeave={(e) => { if (!isExpanded) e.currentTarget.style.background = "transparent"; }}
                >
                  {/* Stage number */}
                  <span style={{ fontSize: 10, color: "#525252", width: 20, textAlign: "right" }}>{String(idx + 1).padStart(2, "0")}</span>

                  {/* State indicator */}
                  <span style={{ color: STATE_COLORS[state], fontSize: 14, width: 16, textAlign: "center" }}>
                    {isThisRunning ? "⟳" : STATE_ICONS[state]}
                  </span>

                  {/* Icon + label */}
                  <span style={{ fontSize: 16 }}>{meta.icon}</span>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 13, fontWeight: 500, color: state === "succeeded" ? "#e5e5e5" : state === "failed" ? "#fca5a5" : "#a3a3a3" }}>
                      {meta.label}
                    </div>
                    {summary && <div style={{ fontSize: 11, color: "#737373", marginTop: 1 }}>{summary}</div>}
                  </div>

                  {/* Gate score */}
                  {gateScore && (
                    <span style={{ fontSize: 10, color: "#737373", background: "#1a1a1a", padding: "2px 6px", borderRadius: 3 }}>{gateScore}</span>
                  )}

                  {/* Run button */}
                  {(state === "idle" || state === "failed" || state === "succeeded") && (
                    <button
                      onClick={(e) => { e.stopPropagation(); runStage(stageId); }}
                      disabled={isThisRunning !== null && isThisRunning !== false}
                      style={{
                        padding: "3px 8px", fontSize: 11,
                        background: "transparent", border: "1px solid #404040",
                        color: "#a3a3a3", borderRadius: 3,
                        cursor: "pointer",
                      }}
                    >
                      ▶
                    </button>
                  )}
                </div>

                {/* Expanded detail */}
                {isExpanded && run && (
                  <div style={{ padding: "8px 16px 12px 52px", background: "#0f0f0f", fontSize: 11, color: "#737373", lineHeight: 1.6 }}>
                    <div>阶段: <code style={{ color: "#525252" }}>{stageId}</code></div>
                    <div>状态: <span style={{ color: STATE_COLORS[state] }}>{state}</span></div>
                    {run.started_at && <div>开始: {new Date(run.started_at).toLocaleString("zh-CN")}</div>}
                    {run.finished_at && <div>完成: {new Date(run.finished_at).toLocaleString("zh-CN")}</div>}
                    {run.error && <div style={{ color: "#fca5a5" }}>错误: {run.error}</div>}

                    {/* Per-stage LLM model selector */}
                    {LLM_STAGES.includes(stageId) && (
                      <div style={{ marginTop: 6, padding: 6, background: "#171717", borderRadius: 4 }}>
                        <label style={{ color: "#9ca3af", display: "block", marginBottom: 4 }}>本阶段 LLM 模型</label>
                        <select
                          value={projectKeys[stageId] || ""}
                          onChange={(e) => setStageModel(stageId, e.target.value)}
                          style={{ width: "100%", padding: 4, background: "#0a0a0a", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 3, fontSize: 11 }}
                        >
                          <option value="">跟随全局默认 ({projectKeys["llm"] ? (projectKeys["llm"].startsWith("custom:llm:") ? "自定义LLM" : projectKeys["llm"].split(":").pop()) : "mock"})</option>
                          {llmProviders.map((p) => (
                            <option key={p.key} value={p.key}>
                              {p.model} ({p.vendor}){p.cost_rmb > 0 ? ` ¥${p.cost_rmb}/次` : " 免费"}
                            </option>
                          ))}
                        </select>
                        {projectKeys[stageId]?.startsWith("custom:llm:") && (
                          <div style={{ fontSize: 10, color: "#10b981", marginTop: 2 }}>✓ 使用自定义 LLM</div>
                        )}
                        {llmSaved === stageId && <span style={{ color: "#10b981", marginLeft: 4 }}>✓ 已保存</span>}
                      </div>
                    )}

                    {/* Gate details */}
                    {run.gate_json && (() => {
                      try {
                        const gate = JSON.parse(run.gate_json);
                        return (
                          <div style={{ marginTop: 6 }}>
                            <div style={{ color: "#9ca3af", marginBottom: 4 }}>门禁检查 ({gate.score}分):</div>
                            {gate.details?.map((c: { name: string; passed: boolean; message: string; weight: number }, i: number) => (
                              <div key={i} style={{ display: "flex", gap: 6, marginBottom: 2 }}>
                                <span style={{ color: c.passed ? "#10b981" : "#ef4444" }}>{c.passed ? "✓" : "✕"}</span>
                                <span style={{ color: "#737373" }}>{c.name}:</span>
                                <span style={{ color: "#525252" }}>{c.message}</span>
                              </div>
                            ))}
                          </div>
                        );
                      } catch { return null; }
                    })()}

                    {/* Output JSON preview */}
                    {run.output_json && (
                      <details style={{ marginTop: 8 }}>
                        <summary style={{ cursor: "pointer", color: "#9ca3af" }}>输出 JSON</summary>
                        <pre style={{ marginTop: 4, padding: 8, background: "#171717", borderRadius: 4, fontSize: 10, color: "#a3a3a3", overflowX: "auto", maxHeight: 200 }}>
                          {JSON.stringify(JSON.parse(run.output_json), null, 2).slice(0, 3000)}
                        </pre>
                      </details>
                    )}
                  </div>
                )}

                {/* Expanded idle stage — show description */}
                {isExpanded && !run && (
                  <div style={{ padding: "8px 16px 12px 52px", background: "#0f0f0f", fontSize: 11, color: "#525252" }}>
                    <div style={{ marginBottom: 6 }}>{meta.desc}。点击 ▶ 执行此阶段。</div>
                    {/* Per-stage LLM model selector for idle LLM stages */}
                    {LLM_STAGES.includes(stageId) && (
                      <div style={{ padding: 6, background: "#171717", borderRadius: 4 }}>
                        <label style={{ color: "#9ca3af", display: "block", marginBottom: 4 }}>本阶段 LLM 模型</label>
                        <select
                          value={projectKeys[stageId] || ""}
                          onChange={(e) => setStageModel(stageId, e.target.value)}
                          style={{ width: "100%", padding: 4, background: "#0a0a0a", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 3, fontSize: 11 }}
                        >
                          <option value="">跟随全局默认 ({projectKeys["llm"] ? (projectKeys["llm"].startsWith("custom:llm:") ? "自定义LLM" : projectKeys["llm"].split(":").pop()) : "mock"})</option>
                          {llmProviders.map((p) => (
                            <option key={p.key} value={p.key}>
                              {p.model} ({p.vendor}){p.cost_rmb > 0 ? ` ¥${p.cost_rmb}/次` : " 免费"}
                            </option>
                          ))}
                        </select>
                        {projectKeys[stageId]?.startsWith("custom:llm:") && (
                          <div style={{ fontSize: 10, color: "#10b981", marginTop: 2 }}>✓ 使用自定义 LLM</div>
                        )}
                        {llmSaved === stageId && <span style={{ color: "#10b981", marginLeft: 4 }}>✓ 已保存</span>}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      {/* Footer */}
      <div style={{ padding: "8px 16px", borderTop: "1px solid #262626", fontSize: 11, color: "#525252", display: "flex", justifyContent: "space-between" }}>
        <span>16 阶段流水线 v5.0-dev</span>
        <button onClick={load} style={{ background: "transparent", border: "none", color: "#737373", cursor: "pointer", fontSize: 11 }}>↻ 刷新</button>
      </div>
    </div>
  );
}
