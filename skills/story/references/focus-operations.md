# Focus 操作（begin / check / commit / resume）

## 读取时机

执行 `begin`／`check`／`commit`／`resume` 时；上下文被压缩、换 agent 之后要接着写时；以及**commit 报错不知道该重试还是该退**时。

## 规则

- packet 只含当前单元必需的证据，不塞全剧；packet 一旦 `begin` 就带 hash，不能改了重来。
- candidate 与 review 不可变：`candidate_id` 相同而内容不同，工具直接拒（`immutable_candidate`）。
- 已暂存未提交的中断由 `resume` 按 journal 恢复，不重新提交一次。

---

## 1. 五个命令的真实签名

```bash
python tools/focus-loop/main.py begin  --input packet.json --work runs/focus --state state.json
python tools/focus-loop/main.py check  --input candidate.json --work runs/focus [--out reports/check.json]
python tools/focus-loop/main.py commit --input candidate.json --work runs/focus --state state.json \
       --review review.json [--expected-state-version 3] [--idempotency-key KEY] [--fail-point staged]
python tools/focus-loop/main.py resume --work runs/focus --state state.json
python tools/focus-loop/main.py expand --work runs/focus --packet-id P001 --keys canon_anchors state_before
```

`expand`／`query` 只允许查这八个键：`source_refs`、`canon_anchors`、`state_before`、`previous_result`、`future`、`required`、`forbidden`、`creative_space`。查别的会报 `invalid_anchor_query`。

## 2. packet 十三个必填字段

`packet_id`、`unit_id`、`state_version`、`objective`、`source_refs`、`canon_anchors`、`state_before`、`previous_result`、`future`、`required`、`forbidden`、`creative_space`、`output_contract`。

| 字段 | 作用 | 常见错法 |
|---|---|---|
| `state_version` | 锁前态；与当前状态不一致 `begin` 直接拒（`state_conflict`） | 拿旧状态文件起 packet |
| `required` | 这一单元**必须覆盖**的要点，`check` 逐项验 | 写空 → 覆盖检查形同虚设 |
| `forbidden` | 这一单元**不许出现**的东西（含未到点的伏笔） | 只写敏感词，忘了「未来才该发生的事」 |
| `future` | 未来边界；其中的 `forbidden` 会并入上面的禁用集合 | 留空 → 提前兑现没人拦 |
| `previous_result` | 上一单元已写过的表达，用于查无意重复 | 不填 → 同一句台词反复出现也判过 |
| `canon_anchors` / `source_refs` | 允许引用的锚点集合 | 塞全剧 → packet 变大、review 变糊 |

> packet 的粒度判据：**一个人读完能在不查别处的情况下写完这一个单元。** 读完还得回去翻全剧，说明 packet 里缺证据；读完发现一半内容这个单元用不上，说明塞多了。

## 3. candidate 八个必填字段

`candidate_id`、`unit_id`、`state_version`、`artifact_candidates`、`coverage`、`state_delta`、`claims`、`intentional_callbacks`。

- `unit_id`／`state_version` 必须与 packet 一致，否则 `hard_check` 直接 fail。
- `coverage` 要逐项覆盖 packet 的 `required`（用 `required_id` 或同名串）。
- `state_delta` 每一条都要带 `evidence_ref`，且该证据必须已在 packet 的锚点集合里。
- `claims` 只能引用 packet 里注册过的锚点，凭空断言的会报「claims 无锚点」。
- `intentional_callbacks` 是「我有意重复」的白名单；不放进来就会被当成无意重复。

## 4. `check` 的五类硬检查

| 报出的问题 | 含义 | 处置 |
|---|---|---|
| `unit_id/state_version 与 Packet 不一致` | candidate 与 packet 不是同一个单元 | 改 candidate，不改 packet |
| `required 未覆盖: [...]` | 有必答项没写 | 补内容，或回 `story` 重定 packet 的 `required` |
| `命中未来/禁止边界: [...]` | 写了还没到点的事，或写了禁用项 | 删掉；若真是本单元该发生，先改 canon 与 future |
| `claims 无锚点` / `StateDelta 证据未注册` | 引用了 packet 外的锚点 | 要么补注册锚点，要么删掉该断言 |
| `未声明重复表达: [...]` | 与自身或上一单元重复 | 换说法，或加入 `intentional_callbacks` |

`check` 一定返回 `semantic_required: true`——硬检查过了**不等于**内容对。重复说话、忘了系统／等级／场景这类事，只有语义复核能发现，所以要单独写 review。

## 5. `commit` 的前置与失败隔离

`commit` 会**重新跑一遍 `hard_check`**，然后：

1. review 必须有 `candidate_hash`／`checker`／`verdict`／`issues`／`resolutions`／`reviewed_at`；
2. `review.candidate_hash` 必须等于**当前** candidate 的 hash（`review_hash_mismatch`）；
3. `verdict` 不为 `pass` 直接拒（`semantic_rejected`），正式状态不动；
4. `checker` 必须写真实复核者（模型名或人），不能空（`reviewer_missing`）；
5. `expected-state-version` 与当前状态不一致时报 `state_conflict`（**可重试**：先读新状态，再重建 packet）。

写入是「暂存 → 落盘 → 换版本」三段，靠 `.focus-commit.lock` 串行。带上 `--idempotency-key` 后：

- 同一 key + 同一 candidate → 返回上次结果并标 `idempotent: true`；
- 同一 key + **不同** candidate → `idempotency_payload_mismatch`，说明你把两个不同稿子当成了同一次提交。

## 6. `resume` 恢复到哪一步

`resume` 只做一件事：读 `journal.jsonl`，找出「已 `staged` 但没 `committed`」的那一条，把它和当前 packet／candidate 对齐后继续。

- **不要**在 `resume` 之前重新 `begin`——packet 已存在会报 `packet_exists`。
- **不要**换 `idempotency_key` 重发——那会被当成一次新的提交，产生重复单元。
- `journal` 里已经 `committed` 的，直接读状态往下走，不重放。

## 7. 常见报错速查

| 报错 | 真实原因 | 该做什么 |
|---|---|---|
| `packet_exists` | 同 id 的 packet 已经 begin 过 | 直接 `check`，或换 `packet_id` 并说明为什么重开 |
| `packet_ambiguous` | candidate 没带 `packet_id`，且同单元同版本有多个 packet | candidate 补 `packet_id` |
| `state_conflict` | 状态版本对不上（别人已经提交过） | 读最新状态，重建 packet 再走一遍 |
| `version_error` | `state_version` 既不是整数、数字串，也不是 `vN` | 用项目约定的版本格式，别自造 |
| `hard_check_failed` | 硬检查没过 | 看 `issues` 逐条改；不要绕过 |
| `injected_interruption` | 测试注入的提交前中断 | 执行 `resume`，不要重提 |
