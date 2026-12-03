# 确定性渲染（render / diff / snapshot）

## 读取时机

生成提示词文本时；比较两个版本时；冻结快照、准备交给 `canvas` 写节点时；以及**回读画布上的文本和本地文本不一致**时。

## 规则

- 相同 IR + 相同 StyleProfile + 相同框架版本 ⇒ 必须得到**逐字相同**的文本。不同就是有问题，不许"差不多就行"。
- `semantic_binding_plan` 只声明"这个槽位该绑什么"，**不提前虚构**外部 node／media id。
- `diff` 同时比文本 hash 与引用顺序 hash，两个都相同才算一致。

---

## 1. 三段输出

```bash
python tools/prompt-ir/main.py render --input ir.json --style style.json --capability cap.json --out render.json
```

| 输出 | 内容 | 用途 |
|---|---|---|
| `text` | 渲染好的提示词全文 | 交给 `canvas` 写入节点 |
| `semantic_binding_plan` | 每个 slot → 该绑哪个资产，`runtime_binding: deferred_to_execution` | 执行期绑定；本技能不填真实 id |
| `rendered_text_hash` / `reference_order_hash` | 文本哈希、槽位序列哈希 | 验收、diff、快照 |

## 2. 三个前置条件（不满足就根本别渲染）

1. `style.status == "approved"`——否则 `style_not_approved`。
2. CapabilityProfile 含 `adapter`／`model`／`node_type`／`fetched_at`／`contract_hash`／`supported_modes`——缺一个就 `capability_error`。
3. `ir.semantic_mode` 在该 profile 的 `supported_modes` 里——否则 `unsupported_mode`。

> 第三条是最容易踩的：模型换了、能力表没重拉，IR 里的模式其实已经不成立了。**能力必须现拉，不用上个月那份。**

## 3. 文本的固定骨架

渲染出来的文本不是"自由散文"，而是固定段落序列：

```text
[STYLE <style_id>@<version>] + visual_statement      ← 画风，逐字来自 Profile
[REF <slot>] role=…; source=…                         ← 每个参考一行
[BLOCK start-end(ms)]                                 ← 视觉块，按时间顺序
CAMERA: … / VISUAL: … / ACTION: …                     ← 块内三段，按需
[DIALOGUE start-end(ms)] 角色：台词                    ← 台词独立成段
[AUDIO_POLICY] <content_policy_ref>
[NEGATIVE] …                                          ← 逐条
[CRITICAL] <primary_critical_check_ref>
```

**结构本身就是约束**：改写段落顺序、把 STYLE 挪到后面、把台词塞进 BLOCK，都会让模型按错的层次理解。要改内容就改 IR，不要手改渲染结果。

## 4. 两个 hash 各管什么

| hash | 由什么算出 | 变了说明什么 |
|---|---|---|
| `rendered_text_hash` | 整段文本 | 有一个字变了 |
| `reference_order_hash` | `refs` 的 **slot 序列** | 槽位增减或换序 |

`reference_order_hash` 锚的是**槽位顺序**（首帧→…→特效），不是画布上的 `imageListOrder`——后者不承载语义（见 `reference-mode.md` §2.2）。**别拿它去要求重排边。**

## 5. `diff` 的用法

```bash
python tools/prompt-ir/main.py diff --expected a.json --actual b.json --out reports/diff.json
```

- `match`：两个 hash 都相同；`mismatch`：至少一个不同，并给出 `minimal_diff`（逐行最小差异）。
- **只在"要不要重渲染"时用它**，不要用它做内容验收——文本一致只能证明提示词没变，证明不了画面对。

## 6. `snapshot` 冻结什么

```bash
python tools/prompt-ir/main.py snapshot --input ir.json --render render.json --registry registry.json \
       --external-node v-xxx --media i-xxx --out snapshot.json
```

冻结五项：`ir_ref`（含 IR 全文 hash）、`rendered_text_hash`、`external_node_refs`、`media_refs`、`frozen_at`。

- **冻结时机**：节点写入成功、且这一版准备验收时。冻结太早（还没写节点）没有 `external_node_refs`；太晚（已经改过）就不是那一版了。
- 冻结后再改提示词 → 出**新**快照，旧快照永远保留。这是回答"这一镜当时用的哪版提示词"的唯一凭证。

## 7. 五条禁止

1. 禁止手改渲染出来的 `text` 再写进节点（改了就与 hash 脱钩，谁也复现不了）。
2. 禁止用 `diff match` 当成片验收通过。
3. 禁止在 `semantic_binding_plan` 里预填还不存在的节点 id。
4. 禁止同一节点保留两份不同 hash 的"当前版"。
5. 禁止拿旧 CapabilityProfile 渲染新模型。

## 8. 自查

1. 渲染是跑出来的，不是拼出来的；`text` 与 IR 对得上。
2. 三份 hash（文本、顺序、IR）都记下来了。
3. 快照在写入节点之后、验收之前冻结。
4. diff 只用来判"要不要重渲"，没有被当验收报告。
5. 文本与画布回读一致（不一致时以 IR 为准重写，不反向改 IR 迁就画布）。
