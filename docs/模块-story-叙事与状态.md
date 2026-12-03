# 模块 · story 叙事与状态

## 模块定位

一句话分工：**原文与静态 canon 是事实底座，BEAT/PU 是结构，NarrativeState 是此刻的事实**。三者不互相复制。

- canon 写"是什么"。
- STATE 写"到哪一步"。
- StoryUnit 写"这一段干了什么"。

同一件事写进两个地方，就是两个真相源。

## 什么时候使用

- 导入原文、登记来源与 hash。
- 抽取事件 EV，组织 BEAT/PU 与分集。
- 连续创作、维护动态叙事状态。
- 处理设定冲突、开放承诺与未来边界。

## 动手前三问

1. **这属于哪个 EV/PU**：挂不上任何单元的一场戏，会被覆盖检查判成孤儿。
2. **状态前后一致吗**：上一单元结束时谁在哪、身上有什么、答应了什么、还欠什么。
3. **改这里要重跑哪些下游**：分镜、节点、资产需求里哪几处引用了这个单元。

## 四个物件

| 物件 | 只回答 | 变了会牵连 |
|---|---|---|
| `SourceRef` | 这句话/这条设定出自哪里 | 引用的单元、canon、分镜 |
| `CanonEntry` | 这个世界是什么样（会过期的写 STATE） | 下游全部 |
| `StoryUnit`（EV/BEAT/PU） | 这段戏推进了什么、结算在哪 | 分镜、节点、资产需求 |
| `NarrativeState` | 此刻的事实：谁在哪、有什么、欠什么 | 下一单元的前态 |

故事层级在配置中定义：`narrative.hierarchy = [EV, BEAT, PU, EPISODE]`，即事件 → 戏剧拍 → 连续故事单元 → 分集。

## 三种创作权限

每条内容都要标注，让读者能看出"这句是原文还是编的"：

| 权限 | 能改到什么程度 | 标注 |
|---|---|---|
| 逐字引用 | 一个字不动 | `verbatim` + SourceRef |
| 功能改编 | 保事件功能，改呈现（视角、顺序、合并） | `adapted` + 理由 |
| 自由表演 | 只保 canon 与状态约束，其余自写 | `invented` + 依据的 canon 条目 |

标不出来的一律按 `invented` 处理，宁可保守。

## 未来边界

| 越界 | 表现 | 拦在哪 |
|---|---|---|
| 提前兑现 | 伏笔在该响之前响了 | packet 的 `future.forbidden` |
| 提前知情 | 角色知道了此刻不该知道的事 | check 的知识校验 |
| 提前拥有 | 拿到还没到手的器物/能力 | state_delta 的证据要求 |

三种都靠写进 packet 的 `forbidden` 来拦，没写的拦不住。包 forbidden 时逐条问：这一单元谁不该知道什么、谁不该有什么。

## Focus Loop 流程

连续创作不直接写正式稿，而是逐单元走完整闭环：

![Focus Loop](images/flow-focus-loop.png)

- **begin**：锁 `state_version`，构建只带当前单元信息的 FocusPacket。
- **candidate**：单元草稿，说明 coverage 覆盖项与 state_delta 状态变化。
- **check**：五类硬检查——版本、覆盖、未来边界、已知锚点、未声明重复。
- **语义复核**：模型或人判断重复对白、设定遗忘、逻辑不连贯。
- **commit**：绑定 candidate/review hash 与状态版本，乐观锁 + 幂等键原子提交。

失败候选不污染正文或状态；版本冲突重建 packet；`resume` 只恢复当前单元与 pending journal。

## 完整使用步骤

1. 登记 SourceRef 与文本质量，按实体、ID、时间线提取证据窗口。
2. 抽取 EV，记录保留、合并、删除、重排与覆盖关系。
3. 组织 BEAT/PU 的目标、阻碍、转折与结算，登记伏笔与开放承诺。
4. 按项目节奏形成分集与集卡，标出每集下一个边界。
5. `begin` 构建最小 packet 并锁 state_version。
6. 创作一个 PU/BEAT，提交 coverage 与 state_delta。
7. `check` 校验前态、覆盖、未来边界、重复、知识与证据；模型/人完成 SemanticReview。
8. `commit` 以乐观锁与幂等键原子提交；失败隔离。

## 输入 / 输出

- **输入**：原文与来源定位、hash、canon 冲突裁定、叙事层级与节奏配置、前一状态版本。
- **输出**：SourceIndex、CanonEntry、StoryUnit（EV/BEAT/PU/Episode）、OpenLoop、NarrativeState、FocusPacket/Candidate/FocusCommit。

## 默认与禁区

- 静态 canon 与动态 STATE 分离，两边不许互相抄。
- 创作只提交 candidate，不直接写正式稿。
- 未来边界之外不提前兑现，伏笔可以埋但不能提前响。
- 资料不足返回"未找到"，不猜写。
- 不固定 PU 数、集长或打斗模板——这些来自项目配置。
- canon 变更 = 新条目 + 旧条 `superseded`，不静默覆盖。

## 常见误判

| 误判 | 真实规则 | 代价 |
|---|---|---|
| 这场重要先写正文 | 先挂 EV/PU 再写 | 判孤儿，白写 |
| 我记得他这时候受伤了 | 回 STATE 查 | 伤势前后矛盾 |
| 设定没变不用记版本 | canon 变更走新条目 | 审计链断 |
| 写得更好替掉原文 | 三种权限分别标注 | 变成无来源创作 |
| 改一句台词不用重跑 | 先算影响链 | 下游 hash 对不上 |

## 对应工具与参考

- 工具：`focus-loop`（begin/check/commit/resume/expand/query）。
- 参考：`source-index`、`canon-conflicts`、`story-units`、`episode-planning`、`state-model`、`focus-operations`。
- 配置节：`narrative`、`paths`。
- Schema：`narrative/`、`common/`。
