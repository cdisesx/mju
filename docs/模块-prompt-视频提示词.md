# 模块 · prompt 视频提示词

## 模块定位

本技能**只生产文本**（IR → render → snapshot），写到画布上是 canvas 的事。节点衔接（transition、首帧来源、断点类型）归 canvas，本卡只消费结论。分镜/计划冻结后，还**建议**把提示词批量落成本地 Markdown/TXT 文件包（语义代号占位），供执行侧绑定后建节点——这是推荐交接载体，不是新硬门。

## 什么时候使用

- 建视频节点前写提示词。
- 按需选择引用头槽位、挂资产引用。
- 给角色挂声纹、写情绪。
- 确定性渲染、出快照与差异。
- 分镜后批量产出/维护本地提示词文件包（`init-manifest/scan/bind/export`，建议非强制）。

## 动手前三问

1. **哪一版 profile/IR**：style_version、prompt_framework_version、引用版本是否当前批准版。
2. **参数契约读过吗**：模型、模式、参考上限来自当前 CapabilityProfile，不是记忆默认值。
3. **台词独立成段了吗**：一句一行一对「」、绝对时间码、跨块不断开；画面行只写"开口"。

## 提示词流程

![提示词流程](images/flow-prompt.png)

## 核心机制

### 1. 视频节点一律全能参考

- 视频节点用 `intent:"reference"` → `mixed2video`（全能参考）。
- `image2video` 只吃一张首帧，属退化写法，仅在"单角色 + 无道具 + 首帧锁死全部"时用。

### 2. 十个引用槽位（按需，不是固定几行）

```text
首帧 / 关键帧模仿 / 尾帧 / 平面布局 / 背景场景 / 人物 / 声音 / 群像 / 道具 / 特效
```

- 需要哪项才写哪行，写了就按上述先后排序。
- **不挂上游视频**：参考头没有"参考视频"行，上一节点成片不进下一节点；要连续就出 KF（N-B 连镜）。
- 图片序列位置不承载语义，语义由槽位行决定；不要为"把 KF 挪到第 1 位"删边重加。回读只做编号反查（每个 `{{Image n}}` 反查回设计资产）。

### 3. 人物只许挂 C

- `人物：` 行只许挂 C 定妆图，出现 `R\d` 即违规。R 是人物封面，挂上去会被读成多人、背景被当场景、特写脸被读成人物大小。
- 角色只有 R 没 C，回 asset 先派生 C，不许赶进度直接挂。
- 纯代号、零括号：`人物：角色甲={{Node <C01-10>}}`；写 `（S39-02 金銮殿）` 是反面例子。

### 4. 一张 KF 只占一个槽位

| 用途 | 槽位 |
|---|---|
| 起幅用它 | 首帧 |
| 中途必须抵达 | 关键帧模仿 |
| 结束必须落在它 | 尾帧 |
| 只求动作连贯、不要任一帧长这样 | 出 KF，不挂视频 |

既想起幅又想起中段，说明这一镜该拆节点。

### 5. 声纹与情绪

- 台词必须挂声纹 + 写情绪：`声音：角色={{Node 音频节点}}`，视频节点音频参考上限 3 个（齐声群众音用一段样本覆盖全体，不占额度）。
- 台词行三段式：`角色甲（Voice01，慵懒、尾音拖长）：「…」`。声纹只有音色没有情绪，情绪由文本侧写，只写听得见的语气/节奏/力度。
- 开口就得有声纹，没有例外：主角按 Voice↔R 同号；群演无 R 走 Voice93–Voice99。"临时音色"写法已作废。
- `{{Audio n}}` 与 `{{Image n}}` 分开编号，挂音频用 leftEnsure 追加，不为排序删边。

### 6. BGM 与音效

- 成片不带 BGM：负向末条固定 `声音：不能有 BGM。`（负向上限 6），只禁 BGM 不枚举来源。
- 音效行只写 动作音 → 特效音 → 留白，不写环境音，也不写"音乐渐入/配乐推高潮/鼓点"。

### 引用上限

视频节点图片类引用以网关实测为准（当前 9 张），音频 ≤3 另计。

## 完整使用步骤

1. 构建 refs、blocks、dialogue、global_constraints、provenance。
2. 按需选槽位，逐张写"不继承什么"，排好顺序。
3. 跑 prompt-ir validate 检查引用、时间与版本。
4. 按 StyleProfile 框架确定性 render，绑定留到执行期。
5. 保存 rendered_text_hash 与快照，引用一致性靠编号反查。
6. 修改后生成最小 diff，未变化不重渲染。
7. **（建议）落本地提示词包**：分镜冻结后可批量写 Markdown（代号占位），用 `init-manifest` 建清单、`scan` 查缺口/过期、`bind` 派生真实 ID 版、`export` 导出纯正文。

## 本地提示词文件包（建议，非硬门）

适合"强模型在文本侧批量写、快模型在执行侧建节点"的分工，也适合像 `E68炼丹大比/` 那样的离线规划包（`03_关键帧提示词.md`、`05_视频节点提示词.md` + 台账）。

- **两级产物**：创作版写语义代号（`{{Node KF60-01}}`、`{{Node 苏沐雪C}}`、`{{Node Voice105}}`）；资产/声纹上画布拿到真实 ID 后，`bind` 派生 `bound/` 执行版，**不覆盖创作源**。
- **状态机**：`missing → drafted → bound → ready`，上游变更为 `stale`、手改文件为 `modified`；`{{Mixed n}}` 任何时候都是缺陷。
- **默认不阻断**：`scan` 有缺口也只 `package_status=warn`、退出 0；`--strict` 或 `prompt_package.enforce=true` 才以 `prompt_package_incomplete` 失败。
- **不替代既有硬规则**：图片画风仍逐字复用 `card`、IR 路线仍过 `validate --strict`、写入后仍做 `text_diff`；`scan` 管文件/绑定/时效，不替代 IR 全量语义校验。

完整目录约定、命令与配置见 [本地提示词文件包工作流](本地提示词文件包工作流.md)。

## 输入 / 输出

- **输入**：NodeContract、StyleProfile、ReferenceSemantics、DialogueCue/SoundCue、CapabilityProfile、资产节点引用。
- **输出**：PromptIR、RenderResult、PromptSnapshot、PromptDiff、PromptPackageManifest（可选）、BoundPromptText（可选）、验收交接。

## 默认与禁区

- 挂了图就不复述外观，只写"换装/换景/换道具"相对图改了什么，写进【主体】与【负面】。
- 负面与内容策略来自项目，不继承旧黑名单。
- 台词、引用、可见角色必须来自权威输入，不自行改写。
- 真实成片内容验收是 P1 外部交接，不以文本验收冒充成片通过。

## 常见误判

| 误判 | 真实规则 | 代价 |
|---|---|---|
| 挂了图再把外观写细 | 挂了就不复述 | 图文打架，模型二选一 |
| 多挂一张更保险 | 按需，四问没有的不挂 | 参考互相污染，脸越画越不像 |
| 把 KF 挪到第一张 | 边序不承载语义 | 删边重加连环错位 |
| R 板信息最全挂它 | 只许 C | 三脸读成多人 |
| 台词拆两条 | 一条 cue 跨镜 | 配音切两半、重读 |
| 加句"音乐渐入" | 音效行不写配乐 | 生成 BGM，后期还得抠 |

## 对应工具与参考

- 工具：`prompt-ir`（validate/card/render/diff/snapshot；包管理 init-manifest/scan(check-package)/bind/export）。
- 参考：`reference-mode`、`prompt-ir`、`rendering`、`voice-consistency`、`acceptance-handoff`、`package-workflow`。
- 配置节：`prompt_profile`、`prompt_package`、`audio_policy`、`content_policy`。
- Schema：`prompt/`。
