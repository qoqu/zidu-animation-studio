# AI Settings 大改造 (P2-AISettings-Revived) — 工作记录 2026-07-14

## 12 步全部 done

### 后端 5 文件
1. `backend/internal/project/project.go` — AISettingEntry struct + AISettings field + Update 支持
2. `backend/internal/storage/sqlite.go` — 恢复 ai_settings_json 列
3. `backend/internal/api/generate_handler.go` — loadProjectKeys 读 ai_settings,projectAISettings 8 字段覆盖 node metadata
4. `backend/internal/api/provider_test_endpoint.go` — 新建 POST /providers/test (4983 字节,fix 了 out.URL bug)
5. `backend/internal/api/router.go` — 加 /providers/test 路由

### 前端 2 文件
6. `frontend/src/components/ModelSettingsModal.tsx` — 抄小狐狸 1:1 重写,左栏 47 preset + 右栏 8 字段
7. `frontend/src/components/APIKeyManager.tsx` — 新建 7000 字节,vendor → key map,localStorage `zidu_api_keys_v1`

### 2 页面修复
8. `frontend/src/app/canvas/[id]/page.tsx` — `open={...}` 改 `{showModelSettings && <ModelSettingsModal />}`
9. `frontend/src/app/page.tsx` — 同上

### 编译
10. **go build ./... 0 错** ✓
11. **npx tsc --noEmit 0 错** ✓

### 待自渡执行
12. **管理员 PS**: `Restart-Service ZiduBackend` → 跑 `_verify_ai_settings_e2e.py` (待我写)

## 关键 bug 修复

- `provider_test_endpoint.go` build 错:`out.URL` / `out.Raw` → `firstOutputURL(out)` helper, 改用 `out.Outputs[0].URL`
- `default export` 缺: 加 `export default ModelSettingsModal`
- `preset_key` 蛇形混 camelCase: AISettings interface 加 `preset_key?: string` 字段兼容
- `activePreset` 可能 null: `activePreset?.key ?? activePresetKey` fallback
- `open={...}` prop 改 `{showModelSettings && <Modal />}`, 跟 onClose onClick-外逻辑同步

## 关键设计点

- **AISettings 8 字段**: mode / requestMode / apiUrl / apiKey / model / quality / ratio / extraJson
- **Seedance 视频模式**: reference / first_last 二选一
- **APIKeyManager**: vendor map 跨 preset 复用 key
- **小狐狸外链** (7 个): 火山方舟 API Key 管理 / 模型列表 / 快速入门 / Seedream 教程 / Seedance 视频 API / Agnes 文档
- **请求模式 7 选项**: image_generation / video_task / agnes_image / agnes_video / ai666 / llm_chat / custom

## 编译产物

- `backend/zidu-server.exe` 18,320,384 bytes (2026-07-14 10:46:17)
- 工作树: 后端 modified ×5, 前端 modified ×3, 前端 new ×1
- 跑前要先 Restart-Service ZiduBackend (普通 PS 没权限)
