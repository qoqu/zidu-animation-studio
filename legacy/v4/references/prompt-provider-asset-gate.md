# Prompt / Provider / Asset Gate

## Prompt Gate

- prompt 必须能追溯到剧本、项目规格、资产表或故事板。
- 图片 prompt 可以详细；视频 prompt 默认短。
- 不允许新增剧本外角色、道具、文字、标志、武器或超自然元素。

## Provider Gate

- 默认 dry-run。
- 没有用户确认，不生成图像或视频。
- 没有 provider smoke test，不进入 production。
- 密钥只读环境变量或用户提供的本地配置，不写入包内文件。

## Asset Gate

- 所有进入下游的资产必须登记版本。
- `approved` 才能下游复用。
- `rejected` / `deprecated` 不能作为参考图或首帧。
