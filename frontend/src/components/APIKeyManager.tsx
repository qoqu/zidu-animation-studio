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
 */

import { useState } from "react";

const STORAGE_KEY = "zidu_api_keys_v1";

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
      className="fixed inset-0 z-[60] flex items-center justify-center"
      style={{ background: "rgba(0,0,0,0.7)" }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className="rounded-2xl shadow-2xl flex flex-col"
        style={{
          width: "min(560px, 92vw)",
          maxHeight: "85vh",
          background: "var(--app-panel, #1a1d23)",
          color: "var(--app-text, #e6e6e6)",
        }}
      >
        <div
          className="px-5 py-3 border-b flex justify-between items-center"
          style={{ borderColor: "var(--app-split, #2a2d33)" }}
        >
          <h3 className="text-base font-semibold">🔑 API Key 管理 (本地)</h3>
          <button
            onClick={onClose}
            className="text-xs opacity-70 hover:opacity-100"
            aria-label="关闭"
          >
            ✕
          </button>
        </div>

        <div className="p-5 overflow-y-auto flex-1 flex flex-col gap-3">
          <p className="text-xs opacity-60">
            Key 只存本机 localStorage, 不会上后端. 多个 vendor (volces / agnes / dashscope / ai666 / openrouter / 自定义) 各自一把 key.
            ModelSettingsModal 和节点侧栏都可以一键应用.
          </p>

          {keys.length === 0 && (
            <div
              className="text-center text-sm opacity-50 py-6"
              style={{ background: "var(--app-row, #22262d)", borderRadius: 8 }}
            >
              暂无 API Key, 在下方添加.
            </div>
          )}

          {keys.map((k) => (
            <div
              key={k.vendor}
              className="flex items-center gap-2 px-3 py-2 rounded"
              style={{ background: "var(--app-row, #22262d)" }}
            >
              <span className="font-mono text-sm w-32 truncate" title={k.vendor}>
                {k.vendor}
              </span>
              <input
                type={visible[k.vendor] ? "text" : "password"}
                value={k.apiKey}
                onChange={(e) => updateKey(k.vendor, e.target.value)}
                className="flex-1 px-2 py-1 text-sm rounded border outline-none"
                style={{
                  background: "var(--app-panel, #1a1d23)",
                  border: "1px solid var(--app-split, #2a2d33)",
                }}
              />
              <button
                onClick={() => setVisible((v) => ({ ...v, [k.vendor]: !v[k.vendor] }))}
                className="text-xs px-2 py-1 rounded"
                style={{ background: "var(--app-panel, #1a1d23)" }}
                title={visible[k.vendor] ? "隐藏" : "显示"}
              >
                {visible[k.vendor] ? "🙈" : "👁"}
              </button>
              <button
                onClick={() => removeKey(k.vendor)}
                className="text-xs px-2 py-1 rounded"
                style={{ background: "#5a2a2a" }}
                title="删除"
              >
                🗑
              </button>
            </div>
          ))}

          {/* 新增 */}
          <div
            className="flex items-center gap-2 px-3 py-2 rounded"
            style={{ background: "var(--app-row, #22262d)", border: "1px dashed var(--app-accent, #4a9eff)" }}
          >
            <input
              value={newVendor}
              onChange={(e) => setNewVendor(e.target.value)}
              placeholder="vendor (如 volces)"
              className="w-32 px-2 py-1 text-sm rounded border outline-none"
              style={{
                background: "var(--app-panel, #1a1d23)",
                border: "1px solid var(--app-split, #2a2d33)",
              }}
            />
            <input
              type="password"
              value={newKey}
              onChange={(e) => setNewKey(e.target.value)}
              placeholder="API Key"
              className="flex-1 px-2 py-1 text-sm rounded border outline-none"
              style={{
                background: "var(--app-panel, #1a1d23)",
                border: "1px solid var(--app-split, #2a2d33)",
              }}
            />
            <button
              onClick={addKey}
              disabled={!newVendor.trim() || !newKey.trim()}
              className="text-xs px-3 py-1 rounded font-medium"
              style={{
                background: "var(--app-accent, #4a9eff)",
                color: "#fff",
                opacity: !newVendor.trim() || !newKey.trim() ? 0.4 : 1,
              }}
            >
              [+]
            </button>
          </div>
        </div>

        <div
          className="px-5 py-3 border-t flex justify-end"
          style={{ borderColor: "var(--app-split, #2a2d33)" }}
        >
          <button
            onClick={onClose}
            className="px-4 py-1.5 rounded text-sm"
            style={{ background: "var(--app-accent, #4a9eff)", color: "#fff" }}
          >
            完成
          </button>
        </div>
      </div>
    </div>
  );
}
