// TaskPanel.tsx — P0-AI-4 浮动任务面板
//
// 画布右下角固定位置,显示当前正在跑的生成任务 + 历史任务摘要。
// 任务状态通过 SSE (Server-Sent Events) 实时推送,不再用 setInterval 轮询。
//
// 设计原则:
//   - 不抢画布空间 (fixed 200x120,右下角)
//   - 自动显示最新一个 running 任务
//   - 完成后 3 秒自动折叠成"已完成"状态
//   - 任务可点击"查看结果"跳到资产页 (P0-AI-4.1 后续)

"use client";

import { useEffect, useRef, useState } from "react";
import { Generate, type TaskInfo } from "../lib/api";

type Props = {
  // 由 page.tsx 传入当前激活 taskId
  // 传 null = 没有任务,折叠
  activeTaskId: string | null;
  onTaskDone?: (task: TaskInfo) => void;
  onClose?: () => void;
};

export default function TaskPanel({ activeTaskId, onTaskDone, onClose }: Props) {
  const [task, setTask] = useState<TaskInfo | null>(null);
  const [collapsed, setCollapsed] = useState(false);
  const esRef = useRef<EventSource | null>(null);
  const collapseTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    // 关掉旧订阅
    if (esRef.current) {
      esRef.current.close();
      esRef.current = null;
    }
    if (collapseTimerRef.current) {
      clearTimeout(collapseTimerRef.current);
      collapseTimerRef.current = null;
    }
    if (!activeTaskId) {
      setTask(null);
      return;
    }
    setCollapsed(false);
    const es = Generate.events(activeTaskId);
    esRef.current = es;
    es.onmessage = (e) => {
      try {
        const t: TaskInfo = JSON.parse(e.data);
        setTask(t);
        if (t.state === "succeeded" || t.state === "failed") {
          es.close();
          esRef.current = null;
          onTaskDone?.(t);
          // 3s 后自动折叠
          collapseTimerRef.current = setTimeout(() => setCollapsed(true), 3000);
        }
      } catch (err) {
        console.warn("TaskPanel parse err:", err);
      }
    };
    es.onerror = () => {
      // EventSource 自动重连,这里只 log
      console.warn("TaskPanel SSE error");
    };
    return () => {
      if (esRef.current) {
        esRef.current.close();
        esRef.current = null;
      }
      if (collapseTimerRef.current) {
        clearTimeout(collapseTimerRef.current);
        collapseTimerRef.current = null;
      }
    };
  }, [activeTaskId, onTaskDone]);

  if (!task) return null;

  const stateColor =
    task.state === "running" ? "#3b82f6" :
    task.state === "succeeded" ? "#10b981" :
    task.state === "failed" ? "#ef4444" : "#737373";

  const stateLabel =
    task.state === "running" ? "生成中" :
    task.state === "succeeded" ? "完成" :
    task.state === "failed" ? "失败" : task.state;

  if (collapsed) {
    return (
      <div
        onClick={() => setCollapsed(false)}
        title="点击展开"
        style={{
          position: "fixed", right: 16, bottom: 16, zIndex: 100,
          padding: "6px 10px", background: "#171717", border: `1px solid ${stateColor}`,
          borderRadius: 4, color: stateColor, fontSize: 11, cursor: "pointer",
          boxShadow: "0 2px 8px rgba(0,0,0,0.4)",
        }}
      >
        {stateLabel} · {task.id.slice(0, 8)}
      </div>
    );
  }

  return (
    <div
      style={{
        position: "fixed", right: 16, bottom: 16, zIndex: 100,
        width: 280, padding: 12, background: "#171717",
        border: `1px solid ${stateColor}`, borderRadius: 6, color: "#e5e5e5",
        fontSize: 12, boxShadow: "0 4px 16px rgba(0,0,0,0.5)",
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
        <span style={{ color: stateColor, fontWeight: 600 }}>{stateLabel}</span>
        <button
          onClick={() => { onClose?.(); setCollapsed(true); }}
          style={{ background: "transparent", border: "none", color: "#737373", cursor: "pointer", fontSize: 14 }}
        >×</button>
      </div>
      <div style={{ fontSize: 10, color: "#737373", marginBottom: 6 }}>
        task: {task.id.slice(0, 8)}... · model: {task.model_key.split(":").slice(-1)[0]}
      </div>
      <div style={{ height: 6, background: "#262626", borderRadius: 3, overflow: "hidden", marginBottom: 6 }}>
        <div
          style={{
            height: "100%",
            width: `${task.progress || 0}%`,
            background: stateColor,
            transition: "width 0.3s ease",
          }}
        />
      </div>
      <div style={{ fontSize: 10, color: "#737373", display: "flex", justifyContent: "space-between" }}>
        <span>{(task.progress || 0)}%</span>
        {task.state === "succeeded" && task.cost_rmb > 0 && <span>¥{task.cost_rmb.toFixed(4)} · {task.duration_ms}ms</span>}
        {task.state === "failed" && task.error && <span title={task.error} style={{ color: "#ef4444", maxWidth: 180, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{task.error}</span>}
      </div>
      {task.state === "succeeded" && task.output_url && (
        <div style={{ marginTop: 8 }}>
          {/* P1-UX-6: inline preview for image / video URLs
              (anything served from /storage/ or http(s)). We
              infer the kind from the URL extension or the
              asset_id row (omitted in the task payload; the
              model_key's third segment hints at the type). */}
          {/\.(png|jpg|jpeg|gif|webp)(\?|$)/i.test(task.output_url) ? (
            <a href={task.output_url} target="_blank" rel="noopener">
              <img
                src={task.output_url}
                alt="生成结果"
                style={{
                  display: "block",
                  width: "100%",
                  maxHeight: 160,
                  objectFit: "contain",
                  background: "#0a0a0a",
                  borderRadius: 4,
                  border: "1px solid #262626",
                  cursor: "zoom-in",
                }}
              />
            </a>
          ) : /\.(mp4|webm|mov)(\?|$)/i.test(task.output_url) ? (
            <video
              src={task.output_url}
              controls
              style={{
                display: "block",
                width: "100%",
                maxHeight: 160,
                background: "#0a0a0a",
                borderRadius: 4,
                border: "1px solid #262626",
              }}
            />
          ) : (
            <a
              href={task.output_url}
              target="_blank"
              rel="noopener"
              style={{ display: "block", color: "#10b981", fontSize: 11, textDecoration: "none" }}
            >
              🔗 查看结果 →
            </a>
          )}
          {task.output_asset_id && (
            <div style={{ marginTop: 4, fontSize: 9, color: "#525252" }}>
              asset: {task.output_asset_id.slice(0, 8)}...
            </div>
          )}
        </div>
      )}
    </div>
  );
}
