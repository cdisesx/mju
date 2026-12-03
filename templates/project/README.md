# 漫剧项目 · __PROJECT_ID__

本项目由 **mju 通用漫剧技能** 的 `init` 流程初始化。目录与 `project.yaml` 的 `paths` 对齐，可按项目实际调整路径，但改了 `paths` 要同步更新配置版本。

## 目录说明

| 目录 | 放什么 |
|---|---|
| `source/` | 原文、小说或故事材料与来源定位 |
| `canon/` | 已裁定的静态设定、角色 canon |
| `state/` | 当前时间线的动态叙事状态（NarrativeState） |
| `registry/` | 编号账本、语义判重与生产台账 |
| `storyboard/` | 结构化分镜、阅读版、指标 |
| `plans/` | NodeContract、节点/首帧/接链计划、执行请求 |
| `prompts/` | Prompt IR、渲染结果、本地提示词文件包（建议落盘） |
| `media/` | 图片、视频、音轨与验收证据 |
| `runs/` | run-context、Focus journal、执行回执与恢复记录 |

## 下一步

1. 打开 `project.yaml`，确认 `project_id`、`profile_version` 与 `paths`；模型默认值在 `runtime.model_preferences`（可留空）。
2. 让 agent 从 mju 的 `skills/ops/SKILL.md` 动作索引进入；第一个任务建议只做故事结构（EV/PU/Focus）。
3. 分镜冻结后，可让文本侧批量落本地提示词文件包（建议、非强制），见 mju 文档《本地提示词文件包工作流》。
4. 真实建节点/生成需要 LibTV 官方 MCP 连接与三层授权；未授权时只产出设计稿。

> 校验工具与技能规则在 mju 安装目录（`MJU_HOME`，默认 `~/.agents/skills/mju`），不在本项目内复制。
