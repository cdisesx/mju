# 对账与写恢复

## 读取时机

文件、外部映射或写结果不确定时；一批活干完要回答「这集到底做完了没有」时；以及**对账报出缺口**、要判断是补图还是改账时。

## 规则

- `inspect`／`verify` 只读，不改记录；`repair` 必须带显式 `approved_changes`，没有就报 `approval_missing`。
- 四类问题分开报：缺失（missing）、假完成（false_complete）、野号（stray）、映射不一致（inconsistent）。
- 超时先按 `idempotency_key` 查询再决定恢复，不直接重放。

---

## 1. 三种模式

```bash
python tools/registry-engine/main.py reconcile --registry registry.json --input actual.json --mode inspect --out reports/reconcile.json
```

| 模式 | 做什么 | 允许改 registry？ |
|---|---|---|
| `inspect` | 比对账本与实际产物，出报告 | ❌ |
| `verify` | 同上，用于验收留档 | ❌ |
| `repair` | 按 `approved_changes` 改账 | ✅ 只改被点名的项 |

`repair` 只支持两种动作：`archive_stray`（把野号归档）与 `set_production_status`（改生产状态）。**别的动作一律 `unsupported_repair`**——故意不给你「自动补图」的入口。

## 2. 四类结果怎么读

| 类别 | 判定 | 说明 | 该做什么 |
|---|---|---|---|
| **missing** | `image_required=yes`、lifecycle 不是 retired／deferred，但实际产物里没有 | 账上要有图，图上没有 | 走缺口报告回 `asset`，**不是撤号** |
| **false_complete** | 生产状态已是 `complete`／`accepted`，实际却找不到产物 | 假完成，最危险的一类 | 先降状态，再查是漏入库还是图被删 |
| **stray** | 实际有产物，账本里没有这个号 | 野号 | 查是不是手工出的图；要留就补登记，不留就归档 |
| **inconsistent** | 号对得上，但产物 hash 与记录里的 `artifact_refs` 全不匹配 | 图被替换过／入库挂错了节点 | 查是哪一次提交换的，别直接覆盖 |

报告 `status` 只要有一类非空就是 `needs_review`；`pass` 才代表账实一致。

## 3. 判据只来自两处

- **账本**：`production.image_required`、`lifecycle`、`production.status`、`artifact_refs`。
- **实际**：`actual.json` 里的 `artifacts`（号 → hash）。

所以对账前必须先**真的去读一遍产物**。拿旧快照对账，等于自己跟自己比，永远 `pass`。

## 4. 对账不是修数据

- 报告是**证据**，不是操作单。发现缺口先出缺口报告，谁去补由编排层分派。
- 缺口 ≠ 撤号：`missing` 的号仍然有效，只是没出图。**撤号必须走人工确认**（`merge`／`renumber`／`retire` 都不自动执行）。
- `repair` 只处理「账本身错了」（野号归档、状态写错），不处理「图没画」。

## 5. 写结果不确定时

| 情形 | 先做什么 | 禁止 |
|---|---|---|
| 提交超时，不知道成没成 | 用原 `idempotency_key` 再查一次 | 换个 key 重发 |
| 外部上传成功、本地没记 | 按 resourceId／源节点反查，补 `commit-production` | 重新上传一遍 |
| 两个 worker 同时写同一号 | 先看 `record_version`，被改过就以新版本为准 | 强行覆盖 |
| 对账发现同一号两条记录 | 报冲突，人工裁 | 自己删一条 |

## 6. 收尾自查

1. 对账用的是**当前**产物，不是旧快照。
2. 四类问题都逐条看过，没有把 `false_complete` 当成「做完了」。
3. `missing` 已转成缺口报告，没有被当成撤号处理。
4. 做过 `repair` 的，`approved_changes` 有出处、有复核人。
5. 报告落盘路径写进了交付说明（长报告写文件，不塞进对话）。
