# LibTV 调用参数坑与执行纪律

> 2026-11-20 从项目内 `v3 asset-tracker`（`05_视频节点.md` §7、SKILL 铁律 9／33／36／37／45／46）整合而来。**建节点或批量改节点之前读一遍**，能省掉一轮返工。

## 读取时机

建任何节点之前；批量改提示词之前；报错之后想「再试一次」之前。

---

## 1. 参数放错位置（静默失败的那一类）

| 坑 | 正确做法 | 失败形态 |
|---|---|---|
| `prompt`／`model` 塞进 `params` | **必须放顶层**，与 `nodeType`、`left`、`x`、`y` 同级 | 静默忽略 |
| `create_node` 的 `x`／`y` 写进 `params` 内层 | **必须放参数顶层** | **静默落 (0,0)，事后改不了** |
| `update_node` 带 `x`／`y` | 坐标只在 `create_node` 给 | `additional properties` 报错 |
| 视频用 `quality:"720p"` | 用 **`resolution:"720p"`**（小写） | 参数不认 |
| `enableSound: true` | 用**字符串** `"on"`／`"off"` | 参数不认 |
| `duration` 写 3 或 20／写 `6.2` | 范围 **4–15**，**必须整数** | `must be an integer` |
| 图片节点带 `intent:"generate"` | `intent` **只给视频节点** | `Video intent requires an existing video node` |
| `startFrameNode` ＋ 多图 | schema 强制互斥（`left` 必须为空）；要全能参考只给 `left` | 校验失败 |

## 2. 引用与编号

| 坑 | 正确做法 |
|---|---|
| `create_node` 时写 `{{Image 1}}` | 报 `invalid-index`。**建节点阶段必须写 `{{Node <id>}}`**；`update_node` 时才可写 `{{Image n}}` |
| 手打节点 ID 漏字符 | 报错文本会**回显错误的那个 ID** —— 照回显改，别猜 |
| 跨画布／跨集引用节点 ID | `NODE_CONNECTION_INVALID`。**先把资产 `apply_asset_to_canvas` 导进本集画布**再用 |
| `leftRemove` 与 `leftEnsure` 同一次调用 | **remove 会被吞**。拆两次：先 remove，再 ensure |
| 想把某张图挪到第一位 | 不能一次移除全部（报「需要连接图片节点」）。**保留目标首帧**、其余 remove，再按序 ensure |
| `leftEnsure` 想"排整齐" | 只保证"存在"，**不保证顺序**；已存在的边不动、新边追加末尾。要排成目标序见 `reference-mode.md` §2.2 两步法 |
| 删一条边 | 会**拽动所有后续位序**，且服务端**不重算提示里已有的 `{{Image n}}`**。增删引用前，先把该节点提示词里所有引用一律改写成 `{{Node <id>}}` 锁死 |
| **手写 `{{Mixed n}}`** | **永久禁止**。它不属于这套体系——服务端只产出 `{{Image n}}`（只数图片）与 `{{Audio n}}`（只数音频）。`update_node` 改提示词也一律写 `{{Node <id>}}`，让服务端自己算。详见 **§2.1** |
| 改绑定的顺序 | ① **先连线** `leftAdd:[新节点]` → ② **再改引用＋断旧** `prompt:"…{{Node 新}}"` ＋ `leftRemove:[旧节点]`。**没连线就引用必报 `not connected`** |

## 2.1 `{{Mixed n}}` 是陷阱：它数的是另一张表、另一套编号（2026-11-29 事故）

**一句话**：`{{Mixed n}}` 不属于这套引用体系，**永远不要手写**。建节点写 `{{Node <id>}}`，改提示词也写 `{{Node <id>}}`，编号交给服务端算。

实测定论：**手写编号的节点会留下 `{{Mixed n}}`；用 `{{Node <id>}}` 写入的节点，服务端一律回写 `{{Image n}}`（只数图片）／`{{Audio n}}`（只数音频）。** 所以看到 `{{Mixed n}}` ＝ 这个节点曾经被手写过编号，一律按事故处理。

### 事故经过

某集 22 个视频节点，**18 个用过 `{{Mixed n}}`**（其中 13 个是「图 ＋ 音频」混合参考）。上一轮要给其中几个补挂特效板 U，用的是：

```text
update_node(node, leftAdd:["i-新U板"], prompt:"…声音：角色乙={{Mixed 6}}\n特效：{{Mixed 7}}…")
```

接口全部 `ok:true`、`currentStateVerification:"verified"`，回读也看不出异常。**但生成时模型认错了东西**：`声音：角色乙={{Mixed 6}}` 想要 Voice105，平台按「先数图片」解析到的却是 `U105-02 某特效板`（一张特效图）；N02/N11 的 `{{Mixed 7}}/{{Mixed 8}}` 同样落到 U 板上；还有节点把「声音」和「特效」两个槽位整段换了位。

### 根因：`{{Mixed n}}` 与 `mixedListOrder` 是两套真相

**关键事实：平台解析 `{{Mixed n}}` 用的是「先数图片、再数音频」，而存储里的 `mixedListOrder` 是按挂载历史交错排的。两者不一致。**

实测（本集 N03，6 图 1 音）：

```text
imageList     : [KF, L, S, C105, P61, U105-02]              ← 图片表，6 张
audioList     : [Voice105]                                   ← 音频表，1 条
mixedListOrder: [KF, L, S, C105, P61, Voice105, U105-02]     ← 存储顺序：音频插在第 6 位，后补的 U 落末位
```

于是**同一个 `{{Mixed 6}}` 有两个答案**：

| 按什么读 | 第 6 位是什么 | 判 |
|---|---|---|
| 平台解析（先图片 6 张，再排音频） | `U105-02 某特效板` | ❌ 实际生效的就是这个 → 声音行指到了特效图 |
| 存储 `mixedListOrder[5]` | `Voice105`（声纹） | ⚠️ 看起来「对」，**是假正确** |

**这就是这次能一路瞒过去的原因**：回读时若拿 `mixedListOrder` 反查，会看到每个 `{{Mixed n}}` 都「指得对」，于是判定 0 个问题（我第一轮审计就是这样误判的）；真正决定生成的是平台那套先图后音的编号，它指到了别的资产。

**为什么混合表会交错**：`mixedListOrder` 记的是**挂载先后**——音频停在它当初被挂上的位置，后补的图落在末尾（于是可能排在音频之后）。补过特效板的节点全都成这样（本集 N02/N03/N11 三处一致）。

**而画布 UI 显示 `{{Mixed n}}` 时又按「图片顺排 ＋ 音频接后」渲染** —— 这一层反倒和平台解析一致，所以 UI 看着是「对」的，只有存储那张表在说另一套话。

**结论**：`{{Mixed n}}` / `mixedListOrder` 这套东西**有三个口径（平台解析、存储、UI），永远不会同时对齐**。唯一安全的做法是根本不用它——写 `{{Node <id>}}`，让服务端自己换算。

> **同时订正 `canvas/references/text-integrity.md` §3.1 的旧论断**「`mixedListOrder` 恒为图片在前、音频在后」——错的，它按挂载历史交错。用它反查 `{{Mixed n}}` 只会得到假阴性。

反过来，服务端的 `{{Image n}}` 只数图片、`{{Audio n}}` 只数音频，两套独立计数，两个口径一致。**这才是安全形态。**

### 正确做法

| 阶段 | 写什么 |
|---|---|
| `create_node` | `{{Node <id>}}`（此时写 `{{Image n}}` 会报 `invalid-index`） |
| `update_node` 改提示词 | **仍然写 `{{Node <id>}}`**。服务端原位转成 `{{Image n}}` / `{{Audio n}}` 后写回 |
| 回读验收 | 按 `imageListOrder` / `audioList` 反查，见 `prompt/references/reference-mode.md` §2.2 |

**为什么 `{{Node <id>}}` 是唯一安全写法**：它按**节点 id** 绑定，与边序、与增删先后完全无关；只要那条边还在，服务端就能算对编号。而 `{{Mixed n}}` 是**位置赌注**——赌列表顺序恰好符合你的假设，而 `leftAdd` 随时会打破它。

> 这条规矩 §2 表格「删一条边」那行早就写了（「增删引用前先把引用改写成 `{{Node <id>}}` 锁死」）。**事故就是违反了它**——当时图省事，只把新增的那一行写成 `{{Node id}}`，其余按老习惯留 `{{Mixed n}}`。**锁引用是整篇锁，不是锁一半。**

### 全量排查口径（可直接复用）

```text
① read_project(view="nodes")     # ~390KB 会超 token 上限 → 落盘 tool-results/，立刻 cp 到工作区
② 对每个视频节点取 data.params.prompt
   ⚠ 先 translate 掉零宽字符 \u2060\u200b\u200c\u200d\ufeff —— 否则正则全部落空、误判"零引用"
③ 正则 {{(Mixed|Image|Audio)\s+(\d+)}}
④ Image n → data.params.imageList[n-1].nodeId
   Audio n → data.params.audioList[n-1].nodeId
   Mixed n → 本身就是问题，直接列出来
⑤ nodeId 映射成节点名，按语义前缀核对：
   KF→首帧 / M→空间母版 / L→平面布局 / S→背景场景 / C→人物 / P→道具 / U→特效 / Voice→声音
⑥ 逐段核对：「声音：」段里只许出现 Audio；「人物/道具/特效/背景」段里只许出现 Image
```

**⚠ 审计时绝对不要读 `mixedListOrder`**：它按挂载历史交错，拿它反查 `{{Mixed n}}` 会显示"全部指得对"（本集 8 个真错节点全被洗白）。**只信 `imageList` / `audioList` 两张表。**

**易漏点**：`{{Mixed n}}` 在「节点一条音频都没有」时**恰好等价于 `{{Image n}}`**（列表里只有图），暂时不会错——但**一旦给它挂上声纹就立刻错位**，是定时炸弹。纯图节点也一并改成 `{{Image n}}`。

### 本次结果（可迁移的判断）

| 类型 | 表现 | 处置 |
|---|---|---|
| 真指错 | `声音：X={{Mixed 6}}` 平台按「先数图片」解析到特效图 U，不是声纹 | 改 `{{Audio n}}`（去数 audioList） |
| 位序踩边界 | 音频恰好排在图片数之后，这次没越界，下次一加图就翻 | 改 `{{Audio n}}` |
| 语义互换 | 声音槽与特效槽的编号互换了 | 两处分别改回 `{{Audio n}}` / `{{Image n}}` |
| 纯图炸弹 | 0 音频节点的 `{{Mixed n}}` | 统一改 `{{Image n}}` |
| **审计假阴性** | 拿 `mixedListOrder` 反查 `{{Mixed n}}`，8 个错的全显示"指得对" | **审计只信 `imageList`/`audioList`，永不读 `mixedListOrder`** |

**验收硬指标**：改完之后 `grep -c '{{Mixed' == 0`，且逐节点逐段语义核对通过。

### 2.2 复发案例：E70 换首帧（2026-11-30）

同一套事故换了入口又来一次——这次不是"手写编号"，而是**换首帧时先加后删**。

```text
场景：KF-A（含口水）→ KF-AA（无口水），06/08/10/12/15/26 六个节点同批换首帧
操作：第一次调用 leftAdd:["KF-AA"]；第二次调用 leftRemove:["KF-A"]   ← 顺序反了
结果：mixedListOrder = [S-A, C01, P11, Voice01, KF-AA]   ← 音频被夹进图片中间
回读：首帧：{{Mixed 5}}（4 图 1 音，"先数图片"第 5 位已越界/落到音频）
      声音：角色甲={{Mixed 4}}（指到第 4 张图 KF-AA，不是声纹）
```

**为什么"先加后删"必炸**：新图按 `leftAdd` 追加到表尾，旧图随后才删；音频那条边不动，位置却从"图末尾"变成了"图中间"。图音两条编号表在这里分叉。

**修法**：整篇重写 `{{Node <id>}}`，服务端回写。改完回读应是：

```text
首帧：{{Image 4}}      ← KF-AA
背景场景：{{Image 1}}   ← S-A
人物：角色甲={{Image 2}}  ← C01
声音：角色甲={{Audio 1}}  ← Voice01
道具：{{Image 3}}       ← P11
```

**两条可迁移的判断**：

1. **没动过边的节点是干净的**（01/02/22/25 抽检：`mixedListOrder` 恰好等于「先图后音」，编号自洽）。它们当初就是图、音分批挂的，没有事后插队。所以排查范围可以缩小到"事后 `leftAdd` / `leftRemove` 过"的子集——**但验收仍按全量 `grep '{{Mixed'` 结算**。
2. **UI 会把错的显示成对的**：画布按「图顺排＋音接后」渲染 `{{Mixed n}}`，所以截图看着没问题、生成出来才错。不要用截图验收，只认回读的 prompt 字符串。

---

## 3. 幂等与并发

| 项 | 规矩 |
|---|---|
| `idempotencyKey` 长度 | **8–255 位**。短了直接拒 |
| 同一节点重跑 | **必须换新 key**（`…-a` 用过之后用 `…-b`）——同一 key 只能对应一次写 |
| 重试判据 | 看 `replayed`：`true` = 命中历史 receipt、本次没真执行；`false` = 真执行了。**版本校验被拒（`REVISION_CONFLICT`）根本没落 receipt**，同 key 重发即当新请求 |
| `REVISION_CONFLICT` | 画布有并发写（多半作者正在动）。**重读状态再提，别换 key 硬顶**；连发时并行压到 2 个 |
| 传 `expectedRevision` 想「锁版本」 | 作者同时在动画布时会**必然**报 `SNAPSHOT_REVISION_MISMATCH`（读与写之间画布已变）。**批量改节点一律不传**，让工具自己读最新 |
| 缓存 revision | **不要缓存**，也不要用上一台算坐标。每改一次 `graphRevision` 都变 |

## 3.9 `leftRemove` 与 `leftEnsure` 必须分两次调用

**症状**：想「一边删旧参考、一边加新参考」，把 `leftRemove=[旧]` 和 `leftEnsure=[新]` 放进同一次 `update_node`。
接口返回 `ok: true`，但**回读发现旧边还在**，图数反而多了 1（旧没删、新加上了）。

**正确做法（两步，分开调用）**：

```text
① update_node(node, leftEnsure=[新])        # 先把新的挂上，prompt 同时改好
② update_node(node, leftRemove=[旧])        # 再单独删旧的（这一批只传 leftRemove）
   ※ 例外：若同一批里**没有 leftEnsure**（只是删边 + 改 prompt），remove 会正常生效，可一次调用
③ read_node 核对 imageListOrder（长度应 -1，且不含旧 id）
```

**为什么**：同一批里的 remove 被 ensure 的重算覆盖掉了——先算「最终集合」再落边时，ensure 的目标集合优先。所以**删除永远是单独一次调用**。

**删完必须核对编号**：`prompt` 里的 `{{Image n}}` 是服务端原位转换写死的，删边后会**自动重编号**（本例 5 个节点全部自动正确）。但仍要按 `imageListOrder` 反查一遍：`人物：角色甲={{Image 3}}` 的 Image 3 是否真的指向角色甲那张图。**编号错位不会报错，只会让模型认错人。**

---

## 3.10 参考图的顺序：位置不限，靠 prompt 引用绑定（2026-11-20 作者定）

`leftEnsure`／`leftAdd` **只追加、不插队**，所以事后补图一定落在 `imageListOrder` 末位。

**但这是物理顺序，不是语义顺序。** 语义由 prompt 的槽位行决定：写 `首帧：{{Image k}}`，第 k 张就是首帧，跟它排在序列第几位无关。**不要再为"KF 排第 1 位"去重排图。**

| 环节 | 判什么 | 不判什么 |
|---|---|---|
| 建节点 | `leftEnsure` 一次给全（少调用、少一次错位机会） | 不必纠结先后 |
| 回读验证 | 逐个 `{{Image n}}` 按 `imageListOrder` **反查**，确认指到的是设计里那个资产 | **不比顺序** |
| 出图效果 | prompt 槽位行齐全（首帧/人物/声音/道具各有明确所指） | 不看 KF 是否在首位 |

**唯一硬约束**：`{{Image n}}` 与 `imageListOrder` 必须**一一对应且指对资产**。编号错位不报错，只会让模型认错人（见 §3.9 末段）。

**能事后重排吗**：技术上要「清 prompt 引用 → `leftRemove` → 按序 `leftEnsure` 加回」三步，只删边不改 prompt 会报 `Media reference "{{Node x}}" is not connected to this node`。**既然顺序不承载语义，就不值得为它付这个成本。**

**别用 `intent="generate"`＋`startFrameNode` 兜底首帧**：那条路会顺手丢掉多图参考，而首帧语义本来就写在 prompt 里、不写在边序里，不需要任何兜底。

---

## 4. 坐标与建节点节奏

**漏坐标 = 永久 (0,0)**（`update_node` 没有坐标字段，只能删了重建；一删 `nodeId` 变，参考边与本地登记全断）。

```text
① 建 4 个（只 create_node，不 run）
② 回读这 4 个的 position
③ 全对 → run 这 4 个
④ 有掉 (0,0) 的 → 删了重建（此刻还没出图＝零损失），再回读
⑤ 对了才进下一组
```

**绝对不许用 `sleep` 等落位**——会被判成循环、直接掐断工具（实测 58 个节点没建完就中断）。

**建后重叠检测**：`|Δx| < 622 且 |Δy| < 350` 即为重叠，**重叠数必须为 0**。

## 5. 取图与状态

**`read_node` 的 status 会滞后**：可能返回 `status:0 / loading:true / url 空`，而 `task_status` 已是 `SUCCEEDED`。**以 `task_status` 为准**；图没出来前不要判定失败、更不要重跑。

## 6. 生成预算（防死循环）

| 项 | 上限 |
|---|---|
| 单节点 | **≤2 次**（首出 1 ＋ 抽重 1）；第 3 次必须作者点头 |
| 单集 | **≤ 有帧数 ＋ 3** |
| 整批 | **≤ Σ有帧数 × 1.5** |

- **技术失败（报错／假成功／超时）可同提示词重跑 1 次**，计入总预算、不计入抽重；**第 2 次仍失败就停，原样贴报错**。
- **同一提示词同一节点不许跑第 3 次**：两次不对说明是判词或参考图的问题，不是运气。**连续 2 次失败必须停手报告**，不许靠不断加负面"抢救"。
- 抽重的门槛：**说得出画面具体错在哪**（书页上有字／袋子变成包袱／枪尖拖出白烟涡旋）。说不出来就是"感觉不好"，那是作者的权限。

## 7. 节点冻结

**出过生产物的节点冻结。** 重抽、重出、改提示词都不许在原节点上做，一律 `create_node` 建 `· 抽重-N` 副本，原节点只读留证。

判据只有一条：**有没有过一次生成产物。**（`taskInfo` 有值或 `url` 非空）

## 8. 报错原文要吃透

`NODE_VALIDATION_FAILED: Media reference "{{Node a-…}}" is not connected to this node`
—— **一个节点里有几条被删边就报几条**，逐条列全才是「全部删掉」，不是只删第一条。

修法三选一：① 从资产库 `apply_asset_to_canvas` 恢复**同一 assetId**；② 未出片的草稿节点 delete 后按新 ID 重建、`left` 一次给全；③ `update_node` 显式传新 prompt。

## 9. 工具字段陷阱（非参数）

| 工具 | 坑 |
|---|---|
| `get_project_snapshot` | `section` 只接受 `manifest/graph/scripts/assets/shots/media/timelines/relations/issues/all`，**没有 `nodes`** |
| `list_projects` | 只接受 `page/pageSize/name/teamId`，**没有 `folderId`** |
| `delete_node` | 必填 `node` ＋ `idempotencyKey`（**不是 `nodeId`**） |
| `manage_asset_folder` | 只支持读／新建／改名，**不支持移动或删除目录** |
| `manage_asset` | 只改 asset 名，**改不了 item 内部名**（要 `replace_from_node` 重存） |
| `save_asset_from_node` | 源可以是 `i-` **也可以是 `a-`** 节点（2026-11-20 实测：`design_voice` 产出的 `a-` 音频节点可直接入库）。真要出问题的是**跨画布**——源节点必须在 `projectId` 指定的那个画布里 |
| `update_node` | 报 `REVISION_CONFLICT` = 画布正被别的客户端写（作者开着浏览器）。**不要循环重试**：先 `read_project` 拿新 token，原样重发一次；仍冲突就停下问人 |
| 定妆换图 | **不许重绑画布副本的 url 顶替资产变更**——旧图是旧规范出的，且会让副本 `url` 与 `resourceMeta.sourceUrl` 不一致，之后不能再当入库源（撞 `ASSET_SOURCE_IDENTITY_CONFLICT`）。走 `ledger/references/lifecycle.md §2.0.5` 四步 |

## 10. 并发上限

同批 `run:true` **≤6**；**带参考图压到 3–4**。
