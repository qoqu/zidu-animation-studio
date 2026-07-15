"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Projects, type Project, SystemSettings } from "@/lib/api";
import ModelSettingsModal from "@/components/ModelSettingsModal";

export default function Home() {
  const router = useRouter();
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string>("");
  const [creating, setCreating] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newSourceType, setNewSourceType] = useState<"script" | "image" | "manual">("script");
  const [showModelSettings, setShowModelSettings] = useState(false);
  const [globalSystemSettings, setGlobalSystemSettings] = useState<{
    default_model_keys?: Record<string, string>;
    ai_settings?: Record<string, Record<string, unknown>>;
  } | null>(null);
  const [loadingSettingsProj, setLoadingSettingsProj] = useState(false);

  // 「AI 接入设置」在首页是全局配置, 存于 system_settings.ai_settings_global。
  // 不依赖任何项目; 画布里 /projects/{id} 加载时, 后端自动把 system 值填到
  // 项目未设置的 cap 上 (项目级优先, 系统级充底)。
  const openModelSettings = async () => {
    setLoadingSettingsProj(true);
    try {
      const v = await SystemSettings.getAI();
      setGlobalSystemSettings(v);
      setShowModelSettings(true);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoadingSettingsProj(false);
    }
  };

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const res = await Projects.list();
      setProjects(res.projects || []);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

    // 一期改造：剧本/资产/视频 三选项 → 后端 source_type 映射
  // 剧本 → script、资产 → image、视频 → manual(后端 enum 不变)
  const SOURCE_TYPE_LABEL: Record<string, string> = {
    script: "剧本",
    image: "资产",
    manual: "视频",
  };
  const create = async () => {
    if (!newTitle.trim()) return;
    try {
      const p = await Projects.create({
        title: newTitle,
        source_type: newSourceType,
        style_baseline_id: "3d_chinese_traditional",
      });
      setNewTitle("");
      setCreating(false);
      router.push(`/canvas/${p.id}`);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const del = async (id: string) => {
    if (!confirm("删除项目（含全部节点/连线/资产）？此操作不可撤销。")) return;
    try {
      await Projects.delete(id);
      await load();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div style={{ height: "100vh", display: "flex", flexDirection: "column" }}>
      <header style={{ padding: "16px 24px", borderBottom: "1px solid #262626", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <h1 style={{ fontSize: 20, fontWeight: 600 }}>自渡动画工作室 v5.0</h1>
        <div style={{ display: "flex", gap: 8 }}>
          <button onClick={openModelSettings} disabled={loadingSettingsProj} style={{ padding: "8px 16px", background: "transparent", color: "#a3a3a3", border: "1px solid #404040", borderRadius: 6, fontSize: 14, cursor: loadingSettingsProj ? "wait" : "pointer", opacity: loadingSettingsProj ? 0.5 : 1 }}>
            {loadingSettingsProj ? "⏳ 准备中..." : "⚙️ 模型设置"}
          </button>
          <button onClick={() => setCreating(true)} style={{ padding: "8px 16px", background: "#3b82f6", color: "white", border: "none", borderRadius: 6, fontSize: 14 }}>
            + 新建项目
          </button>
        </div>
      </header>

      {error && <div style={{ padding: "12px 24px", background: "#7f1d1d", color: "#fecaca" }}>错误: {error}</div>}

      <main style={{ flex: 1, overflow: "auto", padding: 24 }}>
        {loading ? (
          <div style={{ color: "#737373" }}>加载中…</div>
        ) : projects.length === 0 ? (
          <div style={{ textAlign: "center", padding: 60, color: "#737373" }}>
            <p style={{ fontSize: 16, marginBottom: 8 }}>还没有项目</p>
            <p style={{ fontSize: 13 }}>点击右上角"新建项目"开始</p>
          </div>
        ) : (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(280px, 1fr))", gap: 16 }}>
            {projects.map((p) => (
              <div key={p.id} style={{ background: "#171717", border: "1px solid #262626", borderRadius: 8, padding: 16, cursor: "pointer" }}
                   onClick={() => router.push(`/canvas/${p.id}`)}>
                <h3 style={{ fontSize: 15, fontWeight: 500, marginBottom: 8 }}>{p.title}</h3>
                <p style={{ fontSize: 12, color: "#737373", marginBottom: 12, minHeight: 32 }}>
                  {p.description || <em style={{ color: "#525252" }}>无描述</em>}
                </p>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11, color: "#525252" }}>
                  <span>{SOURCE_TYPE_LABEL[p.source_type] ?? p.source_type} · {p.style_baseline_id}</span>
                  <button onClick={(e) => { e.stopPropagation(); del(p.id); }} style={{ background: "transparent", border: "none", color: "#ef4444" }}>删除</button>
                </div>
              </div>
            ))}
          </div>
        )}
      </main>

      {creating && (
        <div style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,0.6)", display: "flex", alignItems: "center", justifyContent: "center", zIndex: 100 }}>
          <div style={{ background: "#171717", border: "1px solid #404040", borderRadius: 8, padding: 24, minWidth: 400 }}>
            <h2 style={{ fontSize: 16, marginBottom: 16 }}>新建项目</h2>
            <input
              autoFocus
              placeholder="项目标题"
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && create()}
              style={{ width: "100%", padding: 10, background: "#0a0a0a", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 4, marginBottom: 12, fontSize: 14 }}
            />
            <select value={newSourceType} onChange={(e) => setNewSourceType(e.target.value as "script" | "image" | "manual")}
                    style={{ width: "100%", padding: 10, background: "#0a0a0a", color: "#e5e5e5", border: "1px solid #404040", borderRadius: 4, marginBottom: 16, fontSize: 14 }}>
              <option value="script">剧本</option>
              <option value="image">资产</option>
              <option value="manual">视频</option>
            </select>
            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
              <button onClick={() => setCreating(false)} style={{ padding: "8px 16px", background: "transparent", color: "#a3a3a3", border: "1px solid #404040", borderRadius: 4 }}>取消</button>
              <button onClick={create} style={{ padding: "8px 16px", background: "#3b82f6", color: "white", border: "none", borderRadius: 4 }}>创建</button>
            </div>
          </div>
        </div>
      )}

      {showModelSettings && (
        <ModelSettingsModal
          onClose={() => setShowModelSettings(false)}
          systemSettings={globalSystemSettings}
          mode="system"
        />
      )}
    </div>
  );
}
