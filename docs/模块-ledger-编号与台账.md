# 模块 · ledger 编号与台账

## 模块定位

**全链路唯一的编号写入者**。任何技能都可以提交语义，但只有这里分配 ID、记版本、判账实。

## 什么时候使用

- 新素材语义注册、分类判重。
- 编号分配、版本管理。
- 生产验收与账实对账。
- 处理低置信分类的人工裁定。

## 动手前三问

1. **新号还是复用**：同一 semantic_key 已存在就必须复用（existing_id/version_only），不因想要新数字重复提交。
2. **落在哪个库**：写错会把新条目丢回旧位置，图上在新库、账上在旧库。
3. **定版还是弃稿**：定版用纯净名，弃稿带后缀；出图即入库，只认 i- 源节点。

## 编号状态机

![编号状态机](images/flow-ledger.png)

## 核心机制

### 1. 编号读法

号 = **图片类型** + **归属** + **形态序号**：

```text
P05-02  →  类型 P（道具）｜归属 R05（角色甲）｜第 2 个形态
C01-07  →  类型 C（状态定妆）｜归属 R01（角色甲）｜第 7 个造型
S10-01  →  类型 S（机位背景）｜归属 M10（空间）｜第 1 个机位
```

- 类型字母：R 身份母版 / C 状态定妆 / X 微表情 / M 空间全览 / L 俯视布局 / S 机位背景 / P 道具 / F 一次性道具 / U 特效。
- 道具一律 `P<角色号>-<序号>`，写成 R05-02 会被读成角色母版。
- 号绑定造型/形态，不绑动作；同号多形态序号递增，损坏单向不回退（完好→裂纹→断，各一号）。

### 2. ensure 判重

`ensure` 返回五种结果：

| 结果 | 含义 |
|---|---|
| `existing_id` | 同语义已存在，复用既有号 |
| `new_id` | 高置信新分类，锁内分配 ID |
| `version_only` | 同号 payload 变化，升版不换号 |
| `deferred` | 只登记语义，暂不分配正式号 |
| `needs_review` | 低置信/冲突，走人工 apply-review |

高置信新分类在锁内分配 ID 并初始化生产记录；分类置信度与自动阈值来自显式策略，低置信不硬编。

### 3. 生命周期与入库

- 出图即入库：产物只认 i- 源节点，源节点用 a- 则入库内容不可追溯。
- commit-production 以 `expected_record_version` 提交验收、媒体与外部映射。
- 一个剧一个顶层分类，所有资产（含声纹）都在它下面；禁用旧版顶层 id。
- 定版用纯净名，弃稿带后缀。

### 4. 账实对账

- reconcile 只读比对四类问题：缺失、假完成（false_complete）、野号、映射不一致。
- 对账报告只读，不自动修数据；发现账实不符先报缺口，不"顺手"补图。
- **缺口 ≠ 撤号**：没出图的号依然有效，走缺口报告，不走 retire。

## 完整使用步骤

1. ensure 判重，返回 existing/new/version_only/deferred/needs_review。
2. 高置信新分类在锁内分配 ID，初始化生产记录。
3. commit-production 以 expected_record_version 提交验收、媒体与外部映射。
4. get/query 只取当前必要记录，不整层拉。
5. reconcile 只读比对缺失、假完成、野号与映射不一致。
6. apply-review 处理 deferred 或低置信分类。

## 输入 / 输出

- **输入**：EnsureRequest、IdPolicy、ProductionCommit、实际文件与外部映射证据。
- **输出**：EnsureResult、RegistryRecord、ProductionCommit、ReconcileReport。

## 默认与禁区

- 任何技能都可提交语义，只有 Registry 分类和编号；调用引擎不需要读别家卡。
- 自动编号不等于自动出图，也不等于自动改历史引用。
- 已发 ID 永不重用；merge/renumber/retire 不自动执行，高风险变更必须人工确认。
- 并发不抢号，同语义升级不换号；未知写结果按幂等键恢复，不换键重发。
- 入库后要能回答三问：这个号有没有图、图在哪个画布、用在哪几镜。

## 常见误判

| 误判 | 真实规则 | 代价 |
|---|---|---|
| 换新号更清楚 | 同语义必须复用 | 一个造型拆两个号，参考图分裂 |
| 台账写了就是做完 | 账实以画布/产物为准 | false_complete，返工 |
| 号没图撤了吧 | 缺口报告 | 分镜引用全部失效 |
| 顺手合并旧号 | 人工确认 | 历史引用成批断链 |
| 先出图入库晚点补 | 出图即入库 | 画布一删图没了 |
| 源节点用 a- | 只认 i- | 入库不可追溯 |

## 对应工具与参考

- 工具：`registry-engine`（ensure/get/query/commit-production/reconcile/apply-review）。
- 参考：`id-policies`、`lifecycle`、`reconcile`。
- 配置节：`numbering`、`artifact_policy`、`approvals`。
- Schema：`registry/`。
