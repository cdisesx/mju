# 动作索引（Action Index）——**唯一入口**

## 读取时机

**任何产出动作开始之前。** 不是开始时读 skill，而是先在这里找到这个动作，看它要求先读哪几份细则、必须回答哪三个问题。

> 为什么需要这张表：7 个 skill 各自导航自己的 reference，**跨技能的依赖没有天然入口**。同一个动作（比如「出一张 S 图」）同时受三个技能约束——画什么（`asset`）、放哪（`canvas`）、编什么号（`ledger`）——没有任何一张 SKILL.md 会把它们串起来。长链路执行到第 20 步时，早期读到的约束已经被挤出去了。**这张表就是那根串起来的线。**
>
> 合并成 7 个技能之后，一个动作平均只跨 1–2 个技能（原来 3–4 个），但这张表仍然要读：**卡里写的是「这一类事怎么干」，表里写的是「你现在这一步该看哪几条」。**

## 用法（三步）

```text
① 在下面找到你要做的动作
② 按「必读」顺序读那几份 reference（不要跳）
③ 逐条回答「三问」，答不上来就不许动手
```

---

## 一、动作 → 必读 → 三问

| 动作 | 必读（按序） | 三问（答不上就不动手） |
|---|---|---|
| **初始化新项目（init，空目录）** | `ops/references/init-project.md` | ① `MJU_HOME` 本地模板与工具齐全吗（**不联网 clone**，缺了先跑 `install.ps1`）？② 目标目录是否无 `project.yaml`、无业务产物（**不覆盖**，已有则走差异合并）？③ `project_id` 与 `paths` 确认了吗——模型/spaceId/token 是否都留空、不编造？ |
| **导入原文 / 抽 EV** | `story/references/source-index.md` → `story/references/story-units.md` §1–§2 | ① 来源可读、hash 与定位记了吗？② 这一场挂在哪个 EV 上（挂不上就是孤儿）？③ 保留／合并／删除／重排的理由写了吗？ |
| **组织 PU / 分集** | `story/references/story-units.md` §3–§4 → `story/references/episode-planning.md` | ① 这个 PU 的目标、阻碍、转折、结算齐了吗？② 集尾边界定在哪、下一个边界是什么？③ 改这里要重跑哪些下游？ |
| **建 Focus packet / 提交单元** | `story/references/focus-operations.md` §2／§3／§5 → `story/references/state-model.md` | ① `state_version` 是当前的吗？② `required`／`forbidden`／`future` 写全了吗？③ review 的 `candidate_hash` 与当前 candidate 对得上吗？ |
| **写一集分镜** | `board/references/writing.md` → `board/references/metrics.md` → `board/references/audio.md` | ① 节点数、时长、字数三项配平了吗？② 这一镜挂哪张 M（没有 M 就要标「无 M」）？③ 画面列有代词或漏主语吗？ |
| **排站位 / 判越轴** | `board/references/blocking.md` → `board/references/axis.md` → `board/references/camera.md` | ① 谁在机位左、谁在右（机位视角）？② 反打落在 A 侧还是 B 侧？③ 越轴属于「运动带过／视线重建／中性镜」哪一条？ |
| **打斗分级 / 拆招式** | `board/references/action-beats.md` → `board/references/consequences.md` | ① 这是 A／B／C 哪一级（一集最多一个 A）？② 招式写进招式表了吗、形状来自兵器吗？③ 受击后果落在挨打那一方了吗？④ **这一镜里有几个特效形状**——第二个说不出来源的，改派生或拆镜（一镜一特效主体）？ |
| **建画布** | `canvas/references/canvas-creation.md` → `canvas/references/canvas-grouping.md` §1–§3 | ① 它是集画布还是资产面板？② **spaceId 是从 `project.yaml` 的 `canvas_policy.libtv_space.space_id` 取的吗**（一个项目只有一个空间，不许新建、不许拿 folder id 顶）？`folderId == projectSpaceId` 了吗？③ 名字是裸集号吗？ |
| **排节点 / 判衔接** | `canvas/references/node-transition.md` → `canvas/references/grouping.md` §1 | ① 断点是 N-A 单镜／N-B 连镜／N-C 硬切／N-D 遮挡 哪一种？② `first_frame.source` 是 `kf` 还是 `scene_asset`？③ `transition_note` 写清「从什么状态到什么状态、断在哪个动作」了吗？ |
| **出 M 全览** | `asset/references/m-master.md`（全篇） | ① 这个地点有几个真机位（≥2 才要 M）？② 出完谁写定位表？③ 它服务哪些 S 号？ |
| **出 L 俯视布局图** | `asset/references/l-layout.md` → `asset/references/spatial-derivation.md` | ① 本场**真机位 ≥2** 吗（单机位不建 L，写「单机位·无 L」）？② CAM 号与 FOV 扇形、站位点 P1/P2、移动轨迹、光源都落了吗？③ 与 M／S **同源**吗（同一套坐标与朝向，不许各画各的）？ |
| **出 S 机位图** | `asset/references/m-master.md` §4 → `asset/references/s-shot.md` §1.1／§1.2／§2／§3 → `canvas/references/canvas-grouping.md` §4.0 | ① 它挂哪张 M？没有 M 就该叫 `S00-xx`；② **建在哪个画布**（必须是集画布，不是资产面板）；③ 这一镜不该出现的东西写了负面吗？ |
| **出 R 人物封面** | `asset/references/r-identity.md` → `prompt-ir card --category R`（须带 `--style`／`--out`） | ⓿ **这个角色真要开 R 吗**（后面有没有 C 会替代它）？① 六格版式与左脸右身写了吗？② 画风段是复制的卡还是手写的？③ 手空、无兵器、无第二人都写了吗？ |
| **出 C 定妆** | `asset/references/c-look.md` §1.2（**先数镜头再三问**）→ §1.4／§2／§2.4.1／§3.1 → `prompt-ir card --category C`（须带 `--style`／`--out`） | ⓿ **这张图该不该开号**（几镜？几集？有没有同义老号？三问全过才出）② C 号绑的是哪个 R 号？③ **看图了吗**（服装按图不按台账文字）？④ 身体特征清单（鳞/疤/印）逐项核过吗？ |
| **出 X 表情** | `asset/references/expression.md` | ① 主用 C 定版了吗？② `left=[C, X]` C 在前吗？③ 写了「只取第 N 格」吗？ |
| **出 P 道具** | `asset` 卡的落位表 P 行 → `ledger/references/id-policies.md` §1.1 | ① 号是 `P<角色号>-<序号>`（不是 `R<角色号>-…`）吗？② 一件一卡、无人无手写了吗？③ `background:"opaque"` 传了吗？ |
| **出 U 特效** | `asset/references/effect-classes.md` | ① 招式写进招式表了吗？② 纯黑底只画形状吗？③ 这是 A 级还是 B/C 级、形状会复现 ≥2 次吗？ |
| **出 KF 关键帧** | `canvas` 卡的「落位与节点判定」（KF 四问）→ `canvas/references/node-validation.md` §2.1.1 | ① 四问有没有一个成立（不成立就该零帧）？② 是 `create_node(x,y,run=true)` 还是会落 `(0,0)` 的写法？③ 参考顺序是 M→S→C→P 吗？ |
| **分镜后批量出提示词包（建议，非硬门）** | `prompt/references/package-workflow.md` → `prompt/references/reference-mode.md`；`prompt-ir init-manifest/scan` | ① 分镜/节点计划已冻结、源 hash 记了吗？② 代号、C 定妆、声纹号都来自权威清单吗？③ 这是未绑真实 ID 的创作版，还是已 `bind` 的 bound 版——别手算 `Image/Mixed` 序号？ |
| **建视频节点** | 有本地包先读 `prompt/references/package-workflow.md` 取 `bound` 正文 → **`prompt/references/reference-mode.md`**（槽位表／人物只许 C／声音行／台词情绪）→ `canvas/references/node-transition.md`（选首帧／关键帧模仿／尾帧，判 N-B 连镜）→ `canvas/references/capability.md` | ⓿ **参考清单过三检了吗**（graph 里有／`read_node` 可读／不报 `NODE_NOT_FOUND`；`bindingStatus=missing` 的先修）？**`人物：` 行挂的是 C 定妆图吗？出现 `R\d` 就是违规**——R 是人物封面，会把三张脸／环境背景／面部特写一起带进成片；角色只有 R 没 C，**先派生 C 再建节点**。① **`intent:"reference"`（全能参考）了吗**——不是「图片参考」？② 有台词的角色都挂 `声音：` 了吗（上限 3 个），台词写声纹号与情绪了吗？③ 槽位按需、顺序对吗（首帧→关键帧模仿→尾帧→平面布局→背景场景→人物→声音→群像→道具→特效）？④ 每张写了「不继承什么」？⑤ **有没有挂上游视频**（本剧一处不挂，要连续就出 KF）？ |
| **选模型 / 批次生成授权** | `canvas/references/capability.md` §1–§7 → 跑 `plan-validator check-models` | ① 模型按「显式＞批次授权＞`model_preferences.defaults`」确定，且命中 `allowed` 吗（`enforce` 时空默认即停）？② `get_model` 契约读了吗——参数名、时长域、参考上限、模式逐项对过？③ 授权 `model`、`approved_node_ids`、任务数与预算覆盖本批节点、一批一模型吗？ |
| **资产入库** | `ledger/references/lifecycle.md` §2.0／§2.1／§5.1 | ① 目标 folderId 的父级是本剧顶层吗？② 源节点是 `i-` 不是 `a-` 吗？③ 这是定版（纯净名）还是弃稿（带后缀）？ |
| **改号 / 迁号** | `ledger/references/id-policies.md` §1.1／§5 | ① 新号的首字母是图片类型吗？② 按角色逐条核引用了吗（不许全局替换）？③ **改动落在 v4 还是 v3 区域**？ |
| **声纹** | `prompt/references/voice-consistency.md` §3.6 | ① 号跟 R 同号吗？② 名字是 `Voice<RR> <角色>`（无后缀）吗？③ 入库到 `Voice 声纹` 分类了吗？ |
| **改画风** | `asset/references/style-sop.md` → `asset/references/trials.md` | ① 这是新建、修改，还是只读已锁定的 profile？② 改的是 `style_prefix` 还是只改某一类的 `category_overrides`？③ 升 `style_version` 了吗、影响清单拉出来了吗？ |

## 二、六条「不许跳过」的硬栅栏（比三问更硬）

1. **没有 `status=approved` 的 StyleProfile，不许出任何图。**
2. **图片提示词必须逐字复用 `prompt-ir card` 的 `card_text`**，手写画风＝与全局脱钩。
3. **视频提示词必须来自受控产物**：`prompt-ir render` 的 RenderResult，或经 `scan/bind` 的本地提示词包（`prompt/references/package-workflow.md`）；不许脱离槽位与画风规范临场手写。**「本地提示词文件」本身是建议流程，不是默认硬门**（仅 `--strict` 或 `prompt_package.enforce=true` 时阻断）。
4. **S 图必须建在集画布**；资产面板只住 M／R／C／X／P／U／Voice。
5. **视频节点 `人物：` 行只许挂 C 定妆图**，出现 `R\d` 即违规；角色只有 R 没 C，先派生 C 再建节点。
6. **批次 `generate` 前必须过 `plan-validator check-models`**：白名单、授权模型一致、`approved_node_ids` 覆盖、CapabilityProfile 参数域；`model_preferences.enforce=true` 时缺项目默认即阻塞。只建不 run 的设计稿不要求生成授权，但参数仍须符合当前能力契约。

## 三、收尾必跑（每批结束，缺一项就是没做完）

```text
verify → node_check → asset_check → guard → 时间码末值==时长 → retime +0.0s → text_diff
```

**开跑前必跑（建节点之前）**：`prompt-ir validate --strict`。默认门查图/音上限、人物只许挂 C、同框人数、景别↔背景尺度、一次性光效；`--strict` 再加「视频节点有且只有一张首帧」。**这些错了在画布上是看不出来的——节点照样建成功，出来才发现尺度不对、人少一个。**

```text
IR 不过 → 不许建节点；board 台词超出时长 → 不许压台词，加时长或拆节点
```

**生成前必跑（`generate`／run 之前）**：`plan-validator check-models --nodes <执行请求或节点清单> --authorization <批次生成授权> --capability <本批模型契约>`。默认模型解析、`allowed` 白名单、授权覆盖与一批一模型、时长/参考/模式参数域任一不过，就不许 run；缺 CapabilityProfile 时至少先过项目配置与授权一致性。详见 `canvas/references/capability.md` §7。

**提示词包就绪检查（建议，非硬门）**：若本集走本地文件包，建节点前可跑 `prompt-ir scan --package-dir <dir> [--plan … --board … --style …]` 看 `missing/drafted/stale/modified/unresolved`。默认 `package_status=warn`、退出 0，只提示缺口并建议回文本侧补包，**执行侧不得临场创作正文**；`--strict` 或 `prompt_package.enforce=true` 时未就绪才阻断。代号→真实 ID 用 `bind` 派生 `bound/`，不覆盖创作源。

**`text_diff`（2026-11-24 新增，没做等于没做完）**：把画布回读的 prompt 与源稿各做一次归一化——只把 `{{Image n}}`／`{{Audio n}}` **替换成 `<R>`**（两者各自独立计数，见 `canvas/references/text-integrity.md` §3.1）——然后**逐字比对**。差异非空 → 该节点判「未完成」。

**`{{Mixed n}}` 不进归一化、不进比对：出现即判该节点未完成。** 它是「编号被人手写过」的铁证，与 `{{Image n}}` 是两套编号，看着对、落盘错、不报错（2026-11-29 事故，见 `canvas/references/mcp-pitfalls.md` §2.1）。整篇重写成 `{{Node <id>}}` 让服务端回写。

> 工具口径：`tools/tv-integrity/main.py verify-text` 会先剥掉零宽字符（`\u2060` 等，不剥则正则全落空、误判「零引用」），再扫 `{{Mixed n}}`；命中即把 `text_status` 判成 `mismatch`，并返回 `placeholder_status:"fail"`、`mixed_placeholder_count`。**收工判据是 `text_status=="match"` 且 `mixed_placeholder_count==0`，两个都要看。**

判据只有一条：**归一化后必须逐字相等。** 差异**只报不改**：不替作者决定「哪个字可以接受」，把差异行列出来交人看。

> 为什么必须有这一步：建节点默认 `autoCompliance=1`，平台会在落库前做动词级替换与整句过滤（实测「劈下→劙下」「给我剁碎了→给我刚碎了」，甚至**整条负向被删**），而接口返回 `ok: true` 不报错。不看回读永远不知道。**建／改视频节点一律显式传 `params.autoCompliance: 0`**，再把 `text_diff` 当验收。

`guard` 检查的是**位置与命名的一致性**，不是图好不好看：产物落在哪类画布、名字前缀与画布类型是否匹配、有没有 `S00` 残留、有没有 v3 目录 id 混进来。
