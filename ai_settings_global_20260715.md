# P2-AISettings-Global — system-level default AI settings

**Date**: 2026-07-15 13:25
**Status**: shipped, e2e 12/12 PASS

## 需求来源

首页"AI 接入设置"按钮点开后,ModelSettingsModal 必须有项目才能保存。
之前 P2-AISettings-Revived 用了"找/建 AI 全局设置项目"的脏 trick:
首页 POST 一个 type=script / title="AI 全局设置" 的小项目,把全局配置
塞在它的 ai_settings_json 列里。

脏在哪:
- 项目列表里多一个无意义的 "AI 全局设置" 项目
- 「全局」概念被绑死在 project 行上,合并逻辑不清晰
- 用户随时可能误删/改名这个项目,系统设置就丢了

正确需求:**全局默认 = 跨项目兜底**,与具体项目无关。
画布新建项目时,如果项目级没设,系统级填上。
项目级设置了的 cap 仍优先。

## 改动文件

### 后端
- `backend/internal/storage/sqlite.go`: schema 加 `system_settings` 表
  (key TEXT PRIMARY KEY, value JSON, updated_at TIMESTAMP)。
- `backend/internal/storage/system_settings.go` (新建, 2225 字节):
  SystemStore + GetJSON/Get/SetJSON/Delete。
- `backend/internal/project/project.go`:
  - `Store` 加 `system SystemSettingsAccessor` 字段
  - `NewStoreWithSystem(db, sys)` 启用 system fallback
  - `applySystemDefaults(p)`: 项目级覆盖 + system 充底
  - `Update`: 改 PATCH 语义 (per-key merge per-cap),`getRaw` 绕开
    system merge 防止写错,空 map = 清空所有
  - `decodeAISettingEntry` 兼容 `extra_json` 可能是 map 的情况
- `backend/internal/api/system_settings_handler.go` (新建):
  GET / PUT `/api/v1/system/ai-settings/`。
- `backend/internal/api/router.go`: Deps 加 `System` + 挂路由
  `/api/v1/system/ai-settings`。
- `backend/cmd/server/main.go`: wire `systemStore` + `NewStoreWithSystem`。

### 前端
- `frontend/src/lib/api.ts`: `SystemSettings.getAI/putAI` + `SystemAISettings` type。
- `frontend/src/app/page.tsx`: 删"找/建 AI 全局设置项目"脏 trick,
  改 `SystemSettings.getAI()`。
- `frontend/src/app/canvas/[id]/page.tsx`: 不动 (后端已自动合并,
  画布 GET /projects/{id} 拿到的就是 system-merged view)。
- `frontend/src/components/ModelSettingsModal.tsx`:
  - 加 `mode: "project" | "system"` + `systemSettings` prop
  - useEffect 走两路加载
  - handleSave 走 PATCH 或 PUT
  - 画布模式新增"恢复全局默认"按钮(空 body PATCH 清 cap)

## 5 处 bug 修复

1. **Update 是 PUT 语义** — `existing.AISettings = *in.AISettings`
   整个 map 覆盖,丢掉了 system 充底的值。改 per-cap merge。
2. **Update 写回错误** — `s.Get` 返回的是 system-merged view,直接
   `json.Marshal` 写回会把 system 值当 raw 写,污染项目 raw 列。
   引入 `getRaw` 读 raw,Update 完再 merge 一次返回。
3. **空 map 不进 for 循环** — PATCH `ai_settings: {}` 期望清空所有
   caps,但 `for range` 空 map 是 no-op。显式判断 `len==0` 清空。
4. **extra_json 类型不匹配** — e2e PUT 时 `extra_json` 是 map, 但
   `AISettingEntry.ExtraJSON` 字段是 string。`json.Unmarshal` 报
   type mismatch → `UnmarshalJSON` 重载 return err → 整个 cap decode
   失败 → 被跳过。`decodeAISettingEntry` 加 map→string 转换。
5. **applySystemDefaults 在 List/Get 都跑** — 之前 Get 调用 List 路径
   会双重 merge。SystemSettingsAccessor 是 interface (不是 *interface)
   才能在 NewStoreWithSystem 里传值。

## E2E 12 步 (`_verify_system_ai_settings_e2e.py`)

- s1: GET 空 (PUT 之前)
- s2: PUT 全局
- s3: GET 拿回 (8 字段 round-trip 验证)
- s4: POST 空项目
- s5: 空项目继承 system (image + llm)
- s6: PATCH 项目覆盖 image
- s7: 项目 image=PROJ 赢,llm 仍走 system
- s8: PATCH 清空项目 caps
- s9: 清空后 system 值重新浮现
- s10: PUT 清 system
- s11: GET system 返空
- s12: 清 system + 清项目 = 全部空

12/12 PASS。

## 收益

- 首页"AI 接入设置"不再创建脏项目
- 画布新增项目自动继承全局默认
- 项目级 PATCH 不再破坏 system 合并
- "恢复全局默认"按钮让用户随时清空项目覆盖

## 遗留

- 工作树脏项目 "AI 全局设置" 需删除(脏数据,P3 已不再依赖)
- PowerShell 5.1 Git commit 字节破坏 bug 仍活跃,本次 commit message 用 ASCII
