"use client";

/**
 * APIKeyManager.tsx — 本地多 vendor API Key 管理弹窗.
 *
 * 2026-07-14 P2-AISettings-Revived: 抄小狐狸画布「打开 API Key 管理」,
 * 把"节点侧栏 apiKey"升级为"项目级 vendor map" — 一个 vendor 一把 key,
 * 存在 localStorage `zidu_api_keys_v1`, 节点和 ModelSettingsModal 都可
 * 一键应用.
 *
 * 设计原则:
 *   - Key 只存浏览器 localStorage, 不上后端 (跟小狐狸一致)
 *   - 支持 [+ 自加 vendor] 按钮
 *   - 支持 [👁 显示/隐藏] 切换
 *   - 任何变更 (增/删/改) 调 onKeysChanged() 让父组件重读
 *
 * **注意: 整个项目没用 Tailwind, 全部走内联 style.**
 */

import { useState } from "react";

const STORAGE_KEY = "zidu_api_keys_v1";

const C = {
  bg: "#1a1a1a",
  bgPanel: "#161616",
  bgRow: "#1f1f1f",
  border: "#2a2a2a",
  text: "#e5e5e5",
  textDim: "#a3a3a3",
  accent: "#4a9eff",
  danger: "#5a2a2a",
};

export interface StoredApiKey {
  vendor: string;
  apiKey: string;
  note?: string;
}

export function readStoredApiKeys(): StoredApiKey[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw) as StoredApiKey[];
    return Array.isArray(arr) ? arr : [];
  } catch {
    return [];
  }
}

export function writeStoredApiKeys(keys: StoredApiKey[]) {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(keys));
}

interface Props {
  onClose: () => void;
  onKeysChanged?: () => void;
}

export function APIKeyManager({ onClose, onKeysChanged }: Props) {
  const [keys, setKeys] = useState<StoredApiKey[]>(() => readStoredApiKeys());
  const [newVendor, setNewVendor] = useState("");
  const [newKey, setNewKey] = useState("");
  const [visible, setVisible] = useState<Record<string, boolean>>({});

  function persist(next: StoredApiKey[]) {
    setKeys(next);
    writeStoredApiKeys(next);
    onKeysChanged?.();
  }

  function addKey() {
    const v = newVendor.trim();
    const k = newKey.trim();
    if (!v || !k) return;
    const next = [...keys.filter((x) => x.vendor !== v), { vendor: v, apiKey: k }];
    persist(next);
    setNewVendor("");
    setNewKey("");
  }

  function removeKey(vendor: string) {
    persist(keys.filter((x) => x.vendor !== vendor));
  }

  function updateKey(vendor: string, apiKey: string) {
    persist(keys.map((x) => (x.vendor === vendor ? { ...x, apiKey } : x)));
  }

  return (
    <div
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 60,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: "rgba(0,0,0,0.7)",
      }}
    >
      <div
        style={{
          width: "min(560px, 92vw)",
          maxHeight: "85vh",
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
        <div
          style={{
            padding: "12px 20px",
            borderBottom: `1px solid ${C.border}`,
            background: C.bgPanel,
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
          }}
        >
          <h3 style={{ fontSize: 14, fontWeight: 600, color: C.text, margin: 0 }}>
            🔑 API Key 管理 (本地)
          </h3>
          <button
            onClick={onClose}
            style={{
              background: "transparent",
              border: "none",
              color: C.textDim,
              fontSize: 16,
              cursor: "pointer",
              padding: 4,
            }}
            aria-label="关闭"
          >
            ✕
          </button>
        </div>

        <div
          style={{
            padding: 20,
            overflowY: "auto",
            flex: 1,
            display: "flex",
            flexDirection: "column",
            gap: 12,
          }}
        >
          <p style={{ fontSize: 11, color: C.textDim, lineHeight: 1.5, margin: 0 }}>
            Key 只存本机 localStorage, 不会上后端。多个 vendor (volces / agnes / dashscope /
            ai666 / openrouter / 自定义) 各自一把 key。ModelSettingsModal 和节点侧栏都可以一键应用。
          </p>

          {keys.length === 0 && (
            <div
              style={{
                textAlign: "center",
                fontSize: 12,
                color: C.textDim,
                padding: 24,
                background: C.bgRow,
                borderRadius: 4,
              }}
            >
              暂无 API Key, 在下方添加。
            </div>
          )}

          {keys.map((k) => (
            <div
              key={k.vendor}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 8,
                padding: "8px 12px",
                borderRadius: 4,
                background: C.bgRow,
              }}
            >
              <span
                style={{
                  fontFamily: "monospace",
                  fontSize: 12,
                  width: 120,
                  color: C.text,
                  overflow: "hidden",
                  textOverflow: "ellipsis",
                  whiteSpace: "nowrap",
                }}
                title={k.vendor}
              >
                {k.vendor}
              </span>
              <input
                type={visible[k.vendor] ? "text" : "password"}
                value={k.apiKey}
                onChange={(e) => updateKey(k.vendor, e.target.value)}
                style={{
                  flex: 1,
                  padding: "4px 8px",
                  fontSize: 12,
                  borderRadius: 4,
                  border: `1px solid ${C.border}`,
                  background: C.bg,
                  color: C.text,
                  outline: "none",
                }}
              />
              <button
                onClick={() => setVisible((v) => ({ ...v, [k.vendor]: !v[k.vendor] }))}
                style={{
                  fontSize: 12,
                  padding: "4px 8px",
                  borderRadius: 4,
                  border: `1px solid ${C.border}`,
                  background: C.bg,
                  color: C.text,
                  cursor: "pointer",
                }}
                title={visible[k.vendor] ? "隐藏" : "显示"}
              >
                {visible[k.vendor] ? "🙈" : "👁"}
              </button>
              <button
                onClick={() => removeKey(k.vendor)}
                style={{
                  fontSize: 12,
                  padding: "4px 8px",
                  borderRadius: 4,
                  border: "none",
                  background: C.danger,
                  color: C.text,
                  cursor: "pointer",
                }}
                title="删除"
              >
                🗑
              </button>
            </div>
          ))}

          {/* 新增 */}
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 8,
              padding: "8px 12px",
              borderRadius: 4,
              background: C.bgRow,
              border: `1px dashed ${C.accent}`,
            }}
          >
            <input
              value={newVendor}
              onChange={(e) => setNewVendor(e.target.value)}
              placeholder="vendor (如 volces)"
              style={{
                width: 120,
                padding: "4px 8px",
                fontSize: 12,
                borderRadius: 4,
                border: `1px solid ${C.border}`,
                background: C.bg,
                color: C.text,
                outline: "none",
              }}
            />
            <input
              type="password"
              value={newKey}
              onChange={(e) => setNewKey(e.target.value)}
              placeholder="API Key"
              style={{
                flex: 1,
                padding: "4px 8px",
                fontSize: 12,
                borderRadius: 4,
                border: `1px solid ${C.border}`,
                background: C.bg,
                color: C.text,
                outline: "none",
              }}
            />
            <button
              onClick={addKey}
              disabled={!newVendor.trim() || !newKey.trim()}
              style={{
                fontSize: 12,
                padding: "4px 12px",
                borderRadius: 4,
                border: "none",
                background: C.accent,
                color: "#fff",
                fontWeight: 500,
                cursor: !newVendor.trim() || !newKey.trim() ? "not-allowed" : "pointer",
                opacity: !newVendor.trim() || !newKey.trim() ? 0.4 : 1,
              }}
            >
              [+]
            </button>
          </div>
        </div>

        <div
          style={{
            padding: "12px 20px",
            borderTop: `1px solid ${C.border}`,
            background: C.bgPanel,
            display: "flex",
            justifyContent: "flex-end",
          }}
        >
          <button
            onClick={onClose}
            style={{
              padding: "8px 16px",
              borderRadius: 4,
              border: "none",
              background: C.accent,
              color: "#fff",
              fontSize: 12,
              fontWeight: 500,
              cursor: "pointer",
            }}
          >
            完成
          </button>
        </div>
      </div>
    </div>
  );
}
