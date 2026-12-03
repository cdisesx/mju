# 冲突裁定（CanonEntry）

## 读取时机

两条设定互斥时；设定存在例外时；以及要判「原文到底怎么写的」、不能靠印象拍板时。

## 规则

- 一条设定记一条 `CanonEntry`：`scope`、`effective_range`、`exceptions`、`status`、`decision_ref` 都要落。
- 角色例外只覆盖**声明的范围**，不改写世界规则。
- 当前有效版本与历史版本并存可查，**禁止覆盖审计链**。

---

## 1. 先判是哪一种「不一样」

| 类型 | 样子 | 是不是冲突 |
|---|---|---|
| **真冲突** | 同一 scope、同一时期，两处说法不能同真 | ✅ 必须裁定 |
| **范围不同** | 一个说全局、一个说某派 | ❌ 不是冲突，是层级 |
| **时期不同** | 前期说三层、后期说五层（被改过） | ❌ 是演进，用 `effective_range` 分开 |
| **表述不同** | 「不见踪影」vs「死透了」 | ⚠️ 要看叙事功能是否一致 |

**判据**：能同时成立就不是冲突。把「范围不同」误判成冲突，会让世界规则被无谓地改薄。

## 2. 裁定四步

```
① 定位两条原文（各自 SourceRef，见 source-index.md）
② 判类型（上表四类）
③ 裁定：谁在哪个范围内有效（能并存就并存，不强行二选一）
④ 落 decision_ref（谁定的、依据什么）
```

裁定结果只写进 `CanonEntry`，**不改原文**。原文是证据，canon 是解读。

## 3. 字段与生命周期

| 字段 | 写什么 |
|---|---|
| `canon_id` | 设定号，一经发布不再复用 |
| `kind` | 分类：`world`／`character`／`system`／`prop`／`timeline`／`character_exception` |
| `scope` | 管到哪：`global`／某角色／某场景／某派 |
| `value` | 设定内容本身（一句可判定的话，不写文学描述） |
| `effective_range` | 从哪个单元到哪个单元有效（`U001-U003`、`ARC_A`） |
| `exceptions` | 例外条目号（指向另一条 `character_exception`） |
| `source_ref` | 出处 |
| `status` | `proposed`（未定）→ `active`（现行）→ `superseded`（被取代） |
| `decision_ref` | 裁定的记录位置 |

**三条铁律**：

1. 只在 `active` 时才能被下游当依据；`proposed` 不许出图、不许写分镜。
2. 改设定 = 新建一条并让旧的转 `superseded`；**不原地改 `value`**。
3. `superseded` 永远保留，用于回答「当时为什么这么写」。

## 4. 例外怎么写才不污染世界

- 例外是**另一条** `canon_entry`，`kind=character_exception`，`scope` 指到具体角色，`effective_range` 指到具体单元。
- 世界规则那条只在 `exceptions` 里**引用**它，不改自己的 `value`。
- 例外的有效期一过，下游必须回到规则本体。判据：把例外条款单独抽出来看，它必须**自身完整**（谁、在哪一段时间、不受哪条限制）。

## 5. 症状对照

| 症状 | 原因 | 改法 |
|---|---|---|
| 同一设定两个版本同时被引用 | 旧的没转 `superseded` | 转状态，并在受影响单元的 `forbidden` 里点明旧说法 |
| 一个角色到处破例 | 例外没写 `effective_range` | 补范围，过期即失效 |
| 改一处设定，下游全崩 | 原地改了 `value` | 恢复旧条，新建一条并记 `decision_ref` |
| 审校说「前后矛盾」但找不到依据 | 裁定只在对话里说过 | 补 `decision_ref` 与 `source_ref` |
| 把「范围不同」当冲突改了世界规则 | 没做四类判定 | 回退，按层级并存 |

## 6. 提交前自查

1. 每条 `active` 都能追到 `source_ref` 与 `decision_ref`。
2. 互斥的两条，有一条是 `superseded`，或靠 `effective_range` 分开。
3. 例外是独立条目，且带具体范围。
4. 没有任何 `proposed` 条目被下游当依据。
5. 历史条目一条没删。
