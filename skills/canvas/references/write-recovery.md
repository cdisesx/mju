# 写入与恢复

## 读取时机

执行外部写入或生成时；**以及看到 `REVISION_CONFLICT` 的那一刻**（§3）。

## 规则

- ExecutionRequest 绑定 write_scope 和 idempotency_key。
- GenerationAuthorization 只覆盖 approved_node_ids、模型、参数、任务上限和预算。
- unknown 状态先查 request/task/node，再决定继续，不盲重放。

---

## 1. 幂等键三条

| 规则 | 说明 |
|---|---|
| 一次写一个 key | 同一个 key 只能对应一次写；重复用会 `IDEMPOTENCY_CONFLICT` |
| 重跑换新 key | 上次失败（真失败，不是 unknown）才换；unknown 状态**先查证** |
| 创建类必须带 | `create_project` / `create_node` / `generation_submit` / `manage_asset*` 都需要 |

**unknown ≠ 失败。** 写入超时或结果未知时，先 `read_project` / 查 operationId，**不换 key 重发**——否则可能写两遍。

## 2. 并发度

| 场景 | 上限 |
|---|---|
| 建节点（零计费） | 4–5 个一批，建完回读 |
| 批量 `update_node` 改 prompt | **2 个并行**（同画布 3 个并行约 15% 撞冲突） |
| 生成提交 `run:true` | 同批 ≤6；带参考图压到 3–4 |

## 2.1 多个 agent 同时写同一份状态 → 必须排队，不能并发

**判据**：一个文件是「多个 agent / 多个进程都要读改写」的共享状态，就**不许并发直写**，一律走单文件先进先出队列。

典型共享状态：编号注册表（registry）、资产台账、状态链（state / deltas）、提交日志（journal）。

**做法**：文件队列锁，不启常驻服务。

```python
with file_lock("<共享文件>.lock"):      # FIFO：先来的先拿
    data = load(path)                   # 读
    change(data)                        # 改
    atomic_write(path, data)            # 写回
```

| 性质 | 实现 |
|---|---|
| 排队 | 每个竞争者在 `<lock>.queue/` 写一张票，票名以纳秒戳开头，**按名排序即先后**；只有队首能抢锁文件 |
| 互斥 | 队首用 `O_CREAT\|O_EXCL` 原子创建锁文件，建成即持锁 |
| 容错 | 锁文件 mtime 超过 `stale_after`（默认 900s）判定持有者崩溃，强制接管；孤儿票同规则清理 |
| 重试 | 单轮等 `timeout`（默认 90s）未果重新排队，共 `retries`（默认 3）轮，仍失败抛可重试的 `lock_timeout` |

**实证（2026-11-20）**：24 个进程同时 `ensure` 抢编号 —— 24 个 ID 全不重复、registry 正好 24 条、锁文件与排队票零残留。改成排队锁之前，6 线程并发跑完整测试会偶发撞号，同一批请求两次跑出不同结果。

**三条不许**：

- 不许用"并发提速"绕开队列 —— 编号一旦撞号，两个不同角色共用一个 `C` 号，后续所有引用都指向错图，且**号本身合法**，极难反查。
- 不许把锁目录写在会被 git 跟踪的路径里（`*.lock`、`*.lock.queue/` 要进 `.gitignore`）。
- 不许在持锁期间做网络请求或等待生成 —— 锁的持有时长应是毫秒级；长任务在锁外做，只在回写那一瞬进锁。

## 3. `REVISION_CONFLICT` 标准处置

**症状**：批量提交 3–4 个必撞一次。

```text
① 立刻 read_project（view=summary）拿新 manifest
② 原样重发，不改提示词、不换 key、不删节点
③ 若同一批仍有失败，串行补
```

**三条绝对不许：**

| 不许 | 因为 |
|---|---|
| 传 `expectedRevision` | 作者同时在改时**必然** `SNAPSHOT_REVISION_MISMATCH`；读与写之间画布已变 |
| 删了重建 | 冲突多半意味着**作者刚在画布上动过手**，可能已排好位置甚至点了生成。删节点＝把正在生成的图连带动效一起毁掉 |
| 换 key 硬顶 | 换 key 不等于换语义，只会掩盖"画布真的变了"这件事 |

**收到冲突的第一动作是读快照看 `position` 与 `taskInfo`**：若作者已排好或正在生成，**一个字都不要改**，只把实际坐标抄回本地文档。

## 4. `NODE_VALIDATION_FAILED` 常见子类

| 报错 | 处置 |
|---|---|
| `图片 N` | 参考图超上限（见 `../../prompt/references/reference-mode.md` §5）。砍图顺序：特效 U → 道具 P → 群像 C → 平面布局 L；**人物 C／背景 S／首帧 KF 不砍**（砍人物＝换脸，砍 S＝空间漂） |
| `Media reference not connected` | prompt 有 `{{Node id}}` 但 `left` 没有。两处一起改 |
| 参数越界 | 先 `get_model` 读 inputContract；不同模型参数名不通用 |
| `invalid-index` | prompt 里写了 `{{Image n}}`。改 `{{Node <id>}}` |

## 5. 平台侧异常（不要误判成自己的错）

| 现象 | 判 |
|---|---|
| `create_node` / `get_model` / `search_models` 全报模型目录 405 | **不是限流、不是额度**（`doctor()` 仍 ready）。平台侧通道挂了，**只能等**（实测 24 分钟自愈）。此时先把提示词与坐标清单写好，通了再一次建完 |
| 任务很快 SUCCEEDED 但 `bindingStatus` 一直 missing | `bindingStatus` 落后 10–20 分钟，**不可信、不可据此重投** |
| 图已出但读不到 URL | 画布绑定延迟，等 30–60 秒；以 `task_status.outcome` 为准 |
| `ASSET_LIBRARY_UNAVAILABLE` | 父目录被删。重新 `list_asset_folders` 取现行 folderId，**禁止沿用旧 ID** |

## 6. 生成授权：什么算批准

| 说法 | 算不算授权 |
|---|---|
| 「可以」「授权」「跑吧」「这次你来跑」 | ✅ 当轮有效，只对那一批 |
| 「跑一发看看」「出个测试」「看能不能用」 | ❌ **都不算** |
| 上次说过、这次没提 | ❌ 授权不跨轮 |

授权只覆盖：`approved_node_ids` ＋ 模型 ＋ 参数 ＋ 任务上限 ＋ 预算。任一变更都要重新申请。
