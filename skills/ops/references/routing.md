# 路由

## 读取时机
选择技能或判断加载路径时。

## 规则
- 每个任务只有一个语义 owner；共享能力由工具提供。
- 连续叙事进入 Focus；机械重复节点可 batch。
- 已有锁定 StyleProfile 时只读 profile，不进入 STYLE。
- **没有 `status=approved` 的 StyleProfile 时，禁止进入任何资产生成**（R/C/X/M/S/P/U/KF/VP 全部）——先做 STYLE 步。这是硬栅栏，不是建议。
- **图片侧出图前必须取画风卡**：`prompt-ir card --style … --kind image --category <类别>`，提示词第一段逐字复用 `card_text`。
- **视频侧出提示词必须走 `prompt-ir render`**：它会把 `[STYLE id@ver]` 与 `visual_statement` 注入首段。
- 任何一处提示词手写画风段，等于宣告该批图与全局画风脱钩。
