# Provider Notes

本包不绑定具体图像或视频服务。

接入 provider 时必须先补充：

- provider 名称和用途。
- 是否会产生费用。
- 所需环境变量名。
- smoke test 方法。
- 失败时的可观察错误。

任何 provider 文档、API 参数、模型名、价格或平台行为都可能变化。执行前必须查官方文档或本地已验证配置，不要凭记忆写死。

## 当前活跃 Provider

**DashScope（阿里云百炼）** 是当前已验证的生产主力 provider。

- 环境变量：`DASHSCOPE_API_KEY`
- i2i 图像模型：`wan2.7-image`（插画/厚涂冷调手绘风）
- i2v 视频模型：`wanx2.1-i2v-turbo`（已验证可通过）
- 调用格式：兼容 OpenAI 格式，`input.media` 数组传参考图
- 文档入口：`https://help.aliyun.com/zh/model-studio/`

DASHSCOPE_API_KEY 由 exec 沙箱直接传递，不会写入本地文件。

