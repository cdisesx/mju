# 声纹与配音一致性

## 读取时机

要给角色定声音时（§2）；要决定"用哪个模型出声"时（§1）；发现同一角色不同镜头声音不一样时（§5）；**要造、换或校验声纹样本文件时（§0）**。

## 规则

- **样本文件只认 `mp3`／`wav`，默认 wav（§0）。** 视频节点挂 mp4 直接报「音频格式不支持」；后缀必须带格式，`·wav`／`·mp3`／`·mp4（勿用）`。
- **一个角色一段 4–5 秒音频样本，全剧复用。** 样本定版后不许换——换样本等于换声音。
- **每张定版 R 都配一个声纹样本，编号同号**：`R01` → **`Voice01`**（§3.6）。R 定版即出声纹，不留到配音阶段才补。
- **样本按资产管**：落在资产画布的 Voice 行、入库、进台账，与 `P`／`C` 同级。
- **`voiceId` 不跨模型通用。** 一个 `voiceId` 只对声明兼容它的那个 TTS 模型有效（MiniMax 的 `voiceCard` ≠ Eleven 的 `voice`）。样本一旦生成，就是跨模型通用的那层。
- **视频模型不传 `voiceId`，但能传音频样本。** 走「全能参考」模式 ＋ `referenceAudioNodes`；`params` 里只有 `enableSound` 开／关（§1.1、§3.2）。
- **多角色同框时，一个说话的角色一个样本**，prompt 里逐句点名分配（§3.5）。
- **首选 A 轨**（视频开声音 ＋ 挂样本），B 轨（关声音后期贴）只作兜底。

---

## 0. 格式硬约束（2026-11-23 定，违反必失败）

**视频节点的参考音频只接受 `mp3` / `wav`。挂 mp4 直接报「音频XX: 音频格式不支持（mp4），仅支持 mp3、wav」。**

| 格式 | 能否挂视频 | 规格 |
|---|---|---|
| **wav** | ✅ 首选 | `pcm_s16le`、双声道、采样率随原样本（24k/32k/48k） |
| mp3 | ✅ 次选 | 32kHz、64–128kbps；wav 不可得时才用 |
| mp4 | ❌ 禁止 | 平台 `edit_audio` 合成产物一律 mp4(AAC)，只能当中间素材 |

**时长**：4–5 秒，一律做 **4.5s**（居中，留容器漂移余量）。归一化只裁切／补静音，**不动语速、不动音色**。

**命名后缀必带格式**：`VoiceXX 角色·声纹4.5s·wav`／`·mp3`；作废样本留档也带 `·mp4（勿用）`。肉眼可辨，不靠点开看属性。

**造一条合规样本（五步；平台侧拿不到 wav，只能本地转）**：

```bash
ffmpeg -i 原样本 -t 4.5 -af "afade=t=out:st=4.1:d=0.4" -c:a pcm_s16le -ar 32000 -ac 2 out.wav   # 超 5s：裁切＋淡出
ffmpeg -i 原样本 -af apad -t 4.5 -c:a pcm_s16le -ar 32000 -ac 2 out.wav                          # 不足 4s：补静音
```

`upload_ticket` → `curl -X PUT -T out.wav <part url>` → `upload_complete` → `upload_media`（拿 `resourceId`；返回 `review_pending` 属正常，等 3–5 分钟）→ `create_node(nodeType="audio", data={url, resourceIds}, x, y)` → `save_asset_from_node` 入库（folder `16566254`）。

**引用口径**：视频节点 `leftAdd` 只挂 `·wav`（首选）／`·mp3`；**永不挂 mp4**；挂之前先看名字后缀。单节点音频 ≤3。

**四个坑**：

1. **上传样本的节点没有 `resourceMeta`**（`create_node`／`apply_asset_to_canvas` 都不 probe）。判时长以文件 `ffprobe` 为准——`read_node` 看不到时长不代表文件不对。
2. **`update_node(data.url)` 换不掉时长缓存**（换完仍显示旧值）。格式、时长、元数据三者都要对，只能新建节点。
3. **`edit_audio` 产物固定 mp4(AAC)、固定落 (0,0)**，而 `update_node` 没有坐标字段（`data.position` 只写进 data，顶层不动）。要挪位只能删了重建，但那会丢元数据。
4. **`update_node` 只改名字也要带 `model`**，否则报 `params.model 不能为空`。

**造 v2 样本禁止用 `replace_from_node` 覆盖原条目**：那会把该角色唯一的样本内容整个换掉，渠道选错即污染库（2026-11-23 已踩：22 条原始 mp3/wav 被覆盖成 mp4，无法找回）。新增一律 `save_asset_from_node`。

---

## 1. 实测：三层各有各的规矩（2026-11-20）

### 1.1 视频模型：`params` 里没有声纹，但「全能参考」模式能接音频

> **先纠一个探测方法的错**：只看 `params` 里有没有 `voice`／`voiceId` 字段，会得出「视频模型不支持指定声音」的**错判**。音频不是走 `params` 的，是走**执行模式 ＋ reference 参数**。

**正确判据两条**（缺一不可）：

| 判据 | 怎么看 | 含义 |
|---|---|---|
| ① `inputContract.parameterSchemas.reference` 是否存在 | `get_model` | 存在 = 该模型有**全能参考**模式（`intent: "reference"`） |
| ② `generate_video` 有 `referenceAudioNodes` | 工具参数 | 可以把 audio 节点作为参考传进去 |

两条都成立，就能把音频当**声纹样本**喂进去。

**实测（作者 2026-11-20 01:20，Wan 3.0 全能参考）**：挂一段 **4.45 秒音频 ＋ 一张图**，提示词写「根据这个声音♪音频1，输出对图片2的介绍：……」，模型**用这段音频的音色念了新台词**，声音随画一起出。

**所以「视频模型不能定声音」这句话是错的**——它能，走的是「全能参考 ＋ 音频节点」，不是 `params` 字段。

**已知的 `params` 事实（仍然成立）**：

| 模型 | `params` 里的声音相关 | 额外 |
|---|---|---|
| `star-video2`（Seedance 2.0 / 2.0 Fast VIP） | 只有 `enableSound: on\|off` | **有 `parameterSchemas.reference`** → **已验证可接音频，且支持多段**（2026-11-20 作者实测，两条样本分派男女） |
| `wanx3.0` / `wanx3.0-prime`（Wan 3.0） | 只有 `enableSound: on\|off` | **有 `reference`** → **已验证可接音频** |

也就是说：**`params` 决定"声音开不开"，`reference` 决定"用谁的声音"**。

### 1.2 TTS 模型：有声纹，但字段名各不相同

| 模型 | 声纹字段 | 其他 |
|---|---|---|
| `speech-2.8-hd`（MiniMax speech HD） | **`voiceCard`** | speed／voicePitch／vol／language／modifyPitch／modifyIntensity／modifyTimbre／soundEffects |
| `speech-2.8-turbo`（MiniMax speech Turbo） | 同上 | 同上，快、便宜 |
| `vocal-v3`（Eleven V3） | **`voice`**（**字段名不同**） | expression／language |
| `seed-audio-1.0`（Seed Audio） | **无** | 只有 language／sampleRate／format／speed／pitch／vol——它不做指定音色的配音 |

**同一个 `voiceId` 不可能同时塞进 `voiceCard` 和 `voice`**：这是两套不同的引擎、两套不同的 ID 空间。

### 1.3 声纹库：423 条系统声纹，全部只兼容一个模型族

实测 `list_voices` 返回 423 条，**每一条的 `supportedModels` 都是 `"minimax-speech"`**。

```json
{
  "voiceId": "female-shaonv",
  "name": "少女音色",
  "language": "中文(普通话)",
  "gender": "Female",
  "ageGroup": "Youth",
  "isSystem": true,
  "supportedModels": "minimax-speech"
}
```

`supportedModels` 是**声纹的合法使用范围**，不是备注。`synthesize_speech` 的工具说明写得很直接：

> 用一个**显式兼容所选音频模型**的 voice 来合成；**普通的 `register_voice` 元数据 ID 会被拒绝**；先查 model/schema 与 voice 的 supportedModels。

## 2. 三条结论（直接回答常见疑问）

| 疑问 | 答案 |
|---|---|
| 同一声纹能不能同时用于 Wan 3 和 Seedance 2.0？ | **能，但形式不是传 `voiceId`，是传一段音频样本。** Wan 3.0 与 Seedance 2.0 Fast VIP 全能参考**均已验证**可用 |
| 是不是要建两个一样的声纹、各绑一个模型？ | **不用。** 样本是一段音频文件，两个模型都能吃同一个文件——不像 `voiceId` 那样各自绑定、互不通用 |
| 除了 TTS，还有别的地方能定音色吗？ | 定音色的**源头**仍只有两处（MiniMax 的 `voiceCard`、Eleven 的 `voice`）；但**视频模型可以用音频样本复刻音色**，所以终点不必是 TTS 音轨 |
| 不同 TTS 模型能不能共用同一声纹？ | **不能。** MiniMax 用 `voiceCard`、Eleven 用 `voice`，ID 空间不互通 |
| 是不是要建两个听起来一样的声纹、都绑到同一个角色上？ | **只有在"必须跨 TTS 引擎"时才需要**，而且两个引擎出来的音色**不可能完全一样**（不同模型），只能人工试听调到相近。这是**最后手段**，不是默认做法 |

## 3. 首选 A 轨：视频开声音 ＋ 音频样本

**共同前提**：台词的声音**必须先由 TTS 用固定 `voiceId` 生成**。视频模型自己编的声音不可控——这是所有方案的起点。

然后按"能不能把音频喂回视频模型"分两条轨：

| 轨道 | 做法 | 状态 |
|---|---|---|
| **A**（首选）**视频开声音 ＋ 音频参考** | 音频样本 → `generate_video(intent="reference", referenceAudioNodes=[音频节点], referenceImageNodes=[...], params.enableSound="on")` | **已验证**（Wan 3.0 全能参考，2026-11-20） |
| **B**（兜底）**视频关声音 ＋ 后期贴** | `enableSound: "off"` 出干净画面 → 后期把 TTS 音轨对上去 | 已验证可行 |

### 3.1 五步（两条轨共用前两步）

| 步 | 做什么 | 要点 |
|---|---|---|
| ① | **钉死一个 TTS 模型** | 推荐 `speech-2.8-hd`：有 `voiceCard` 且 423 条系统声纹全兼容 |
| ② | **给每个角色定一个 `voiceId`** | 从系统声纹里挑；挑不到就 `design_voice` 描述 → 试听 → `register_voice` 入库 → 得 `voiceId` |
| ③ | **台词逐句 TTS 合成** | 同一 `voiceId`；情绪靠 `modifyIntensity`／`modifyTimbre`／`voicePitch` 微调，**绝不换 voice** |
| ④A | **把音频节点挂进视频生成** | `referenceAudioNodes=[<audio 节点>]`，`enableSound: "on"` |
| ④B | **画面静音出片** | `enableSound: "off"`，只要干净画面 |
| ⑤ | **核对／对齐** | A 轨核对口型；B 轨按时间轴贴音轨，混音不叠音 |

### 3.2 A 轨：已验证的用法（Wan 3.0 全能参考）

**已经跑通，不是假设。** 2026-11-20 作者实测：Wan 3.0、模式「全能参考」、挂 4.45 秒音频 ＋ 一张图，提示词写「按这个声音念对这张图的介绍」，模型用该音色说了新台词。

**调用形状**

```text
generate_video(
  model            = "wanx3.0",              # 需有 parameterSchemas.reference
  intent           = "reference",             # 全能参考，不是 generate
  referenceAudioNodes = ["<audio 节点>"],     # ← 声纹样本
  referenceImageNodes = ["<图片节点>"],        # 画面主参考
  params           = { "enableSound": "on", "duration": ..., "resolution": ... },
  prompt           = "按这个声音念：<台词>"
)
```

**关键三点**

| 点 | 说明 |
|---|---|
| `intent` 必须是 `"reference"` | 默认的 `generate` 只吃首帧，不吃音频参考 |
| **音频是「音色样本」，不是整段台词** | 4–5 秒足够；台词由 prompt 给出，模型用这个音色去念 |
| `enableSound: "on"` | 声音与画面一起出，不要关 |

**提示词写法（照实测那句）**

```text
根据这个声音 {{Node <audio 节点>}}，用同一个音色说出下面的话：
"<台词原文>"

旁边是画面参考 {{Node <image 节点>}}，人物与场景按它来。
```

**为什么这种用法比分两步更好**：音色由样本锁定，台词由文字给定，**音画同步由模型一次完成**——不需要后期对轴，也不会出现"声音是一条、口型是另一条"。

**还需要验证的两件事**：

| 待验证 | 怎么验 |
|---|---|
| 同一段音频在**不同模型**（Seedance 2.5 全能参考）上是否也认 | 同法预检一次 |
| 音频样本多长最稳 | 3s／5s／10s 各试一次，看音色稳定度与是否串味 |

### 3.2.1 声纹样本从哪来

| 来源 | 做法 |
|---|---|
| **系统声纹** | `list_voices` 挑一个 → 用 `speech-2.8-hd` 念一句基准台词 → 得音频节点 → 当样本 |
| **设计音色** | `design_voice` 描述 → 试听 → 满意则 `register_voice` 入库（便于复用）→ 再合成基准句 |
| **真人录音** | 直接当样本；注意授权 |

**一部剧每个角色只需一段 4–5 秒样本**，之后所有镜头都挂它。样本一变，声音就变——所以样本也要按资产管，定版后不许换。

#### 3.2.1.1 两条造样本的通道，能力不同

| 通道 | 能用的声纹 | 产出 | 适用 |
|---|---|---|---|
| **网页端手建** | `libtv_v_seed15_*` 全部库声纹（`seed-audio-1.0/1.5`） | 画布上的 audio 节点 | **作者自己定音色**，最灵活 |
| **MCP `synthesize_speech`** | 只收**供应商声纹**：`speech-2.8-hd` 的 `voiceCard` 系 | 画布上的 audio 节点 | 批量、脚本化 |

**实测差异**：`get_voice("libtv_v_seed15_original_08")` 返回 `providerVoiceDeclared: false`；用它调 `synthesize_speech(model="seed-audio-1.0")` 直接报：

```text
VOICE_SYNTHESIS_UNSUPPORTED: Library metadata is not a compatible provider voice
```

**所以 MCP 造不出 seed-audio 音色。** 要那个音色，就在网页端建一条节点，MCP 只按节点登记进台账——**不重造、不替代**。

**成片侧不受影响**：视频生成挂的是 **audio 节点**，两种引擎的样本等价，差异只在音色本身。台账里因此允许同一角色同时存在「作者版（seed-audio）」与「MCP 备用样本（speech-2.8-hd）」，**以作者版为准**。

### 3.3 声纹怎么定（四选一，按优先级）

| 优先级 | 做法 | 适用 |
|---|---|---|
| 1 | **系统声纹里挑一个最像的** | 最常见的角色；423 条覆盖青涩青年／精英／霸道／少女／御姐／成熟／甜美／童声 |
| 2 | `design_voice` 用文字描述设计 | 系统里没有的味道（如"沙哑低沉的老者，说话慢，带一点喘"） |
| 3 | **设计后试听满意 → `register_voice` 入库** | 把设计出的音频变成可复用的 `voiceId`；不入库就只是一段音频，不能复用 |
| 4 | 真人录音 → `register_voice` | 需要极强辨识度时；注意版权与授权 |

**关键**：`design_voice` 只是**生成一段样本音频**，**不会建立可复用声纹**。必须再走 `register_voice` 才能得到 `voiceId`。

### 3.4 台账怎么记

每个角色一行，九字段：

| 字段 | 说明 |
|---|---|
| 角色 | 中文名 + `R` 号 |
| **`Voice` 号** | 与 `R` 同号，如 `Voice01` |
| `voiceId` | 系统 ID（如 `female-shaonv`）或注册后返回的 ID |
| 合成模型 | `speech-2.8-hd`（全剧统一，不许换） |
| **样本节点** | 资产画布上的 audio 节点 id（`a-xxx` / `i-xxx`），**这才是指令里要挂的东西** |
| 时长 | 4–5 秒为佳；过短音色不稳、过长易带语气 |
| 入库 assetId | `save_asset_from_node` 返回的 id |
| 来源 | `system` ／ `designed` ／ `recorded` |
| 基准句 | 全剧同一句，用来横向比对不同角色的音色差 |

**规矩**：`voiceId` 与样本节点一旦定下，全剧不换。要换必须整剧重配——半路换声比换脸更容易被发现。

### 3.5 多角色同框：一个说话的角色一段样本，prompt 里点名分配

**实测（作者 2026-11-20 01:33，Seedance 2.0 Fast VIP · 全能参考）**：同一节点挂 **图片1 ＋ 音频2（女，5.9s）＋ 音频3（男，4.4s）**，prompt 先写分配清单、再逐句写台词：

```text
声音女=♪音频2 ； 声音男=♪音频3
输出对 ▣图片1 的介绍：
男：急切地说："快看那个皇陵，它炸了。"
女：惊奇又好奇："是嘛，它为什么炸了？"
```

成片是**两条不同音色、按句分配**的对白，音画同步、一次生成。

**所以正确形状是：样本数量＝说话人数，不是一集一段。**

| 要点 | 规则 |
|---|---|
| **先分配后说话** | prompt **最前面**写「声音A＝音频N；声音B＝音频M」的对照清单，之后再写台词。不写清单，模型会把所有声音混成一个 |
| **`{{Audio n}}` 独立编号** | `Audio 1` 是 `audioListOrder` 的第 1 个、`Audio 2` 是第 2 个。**与 `{{Image n}}` 分开计数**——同一节点里 `图片3` 与 `音频1` 可以并存（2026-11-20 E59 实测，11 个节点全部如此渲染） |
| **一个角色只挂一段** | 同一角色多个镜头复用同一节点；不要为同一角色挂两段样本，模型会当成两个人 |
| **不说话的角色不挂** | 只出镜不出声的人物不占样本位；参考总数有上限（见 `../../prompt/references/reference-mode.md` §5；音频见 §4），省下来给说话的人 |
| **开口就得有声纹** | 2026-11-20 作者定：**同一集里只要开口说话，就必须有自己的声纹**，「临时音色」「不建声纹」的写法作废。路人也算 |
| **群演走专用号段** | 群演没有 R 号 → `Voice93–Voice99`（避开主角同号）；台账 `r_no` 留空并标「群演声纹不设 R 号」。齐声用**一段群众音样本**覆盖全体，仍不占 3 个额度 |
| **台词逐句归属** | 每句台词前写清是谁说的（`男：`／`女：`／`<角色名>：`），别用「他」「她」 |
| **同框上限** | 一镜里说话的角色建议 ≤3 个；再多就拆镜——4 段以上样本模型容易串音 |

**为什么必须写成清单**：模型不理解「按角色分配音色」这种抽象要求，它只认「音频N 对应某个说话人」这种**显式映射**。清单就是这份映射。

### 3.6 编号与存放：`Voice01` ↔ `R01`

**一个 R 对应一个 Voice，号码照抄，不加前缀不改序。**

| 项 | 规则 |
|---|---|
| 编号 | `R01` → **`Voice01`**；`R05` → **`Voice05`**。R 号即 Voice 号，一眼对得上 |
| 名字 | **`Voice<RR> <角色>`**，如 `Voice01 角色甲`、`Voice05 角色乙`——**不加「·声纹基准样本」之类后缀**（库本身已分类到 `Voice 声纹`，名字再写一遍是冗余） |
| 实体 | **一个 audio 节点**（TTS 合成的 4–5 秒基准句），不是 `voiceCard` 也不是 `register_voice` 的元数据 |
| 存放 | 资产画布的 **Voice 行**（`y` 单独一层，与 S/C/M/P 分行），每部剧一条 |
| 内容 | 全剧共用**同一句基准台词**（便于横向比对音色差），不带情绪、不带角色专属台词 |
| 台账 | `state/voice-registry.json`：`R 号 / Voice 号 / voiceId / 模型 / 节点 / 时长 / 入库 assetId / 状态` |
| 定版 | 样本节点一旦定版**只读**；要换音色＝升 `Voice` 版本并全剧重配，不许半路换 |

**为什么和 R 同号而不是和 C 同号**：R 是身份母版（一角色一张、不含状态），声音也是身份属性、不随换装变。挂在 R 上不会因为多出几张 C 而分裂出多套声音。

**批量规矩**：R 定版 → 立刻出 Voice → 才允许进 C／KF／VP。理由与「R 定版才做 C」同源：**身份两件（脸、声）先锁死，后面所有派生才有锚。**

## 4. 与画面的绑定：绑在「角色」上，不是绑在「R 图」上

| 层 | 绑什么 | 说明 |
|---|---|---|
| 我们自己的台账 | 角色 → `R` 号 → **`Voice` 号** → 样本节点 → `voiceId` | 权威记录，交接靠它 |
| 提示词／生成 | 直接挂**样本节点**，不写 `voiceId` | 视频模型只认音频，不认声纹 ID |
| LibTV 角色卡（可选） | `save_character(characterUuid, expectedVersion, voiceId)` | 把 voice 记到平台角色上；**characterUuid 是平台角色卡，不是我们的 R 图节点** |

**不要把 R 图节点当角色卡**：R 是资产图，`save_character` 要的是平台角色对象。两者可以指向同一个角色，但不是同一个东西。

## 5. 五种常见故障

| 现象 | 原因 | 处置 |
|---|---|---|
| `synthesize_speech` 报 voice 不兼容 | 拿 `register_voice` 的元数据 ID 直接合成，或该 voice 的 `supportedModels` 不含当前模型 | 先用 `list_voices` 查它的 `supportedModels`；确认模型族一致再调 |
| 同一角色前后声音不一样 | 视频模型用自己编的声音（`enableSound: on` 但**没挂音频样本**） | 补 `intent:"reference"` ＋ `referenceAudioNodes`，把角色样本挂上 |
| 挂了音频样本，声音还是不对 | `intent` 用了 `generate`（只吃首帧，不吃音频），或样本本身不是那个角色的 | 改成 `intent:"reference"`；核对样本节点是不是该角色的定版样本 |
| 同一段样本换模型后音色变了 | 不同模型对样本的复刻能力不同 | 以主用模型的输出为准定样本；跨模型只求"像"不求"同" |
| 设计出的音色用不了 | 只跑了 `design_voice`，没 `register_voice` | 设计→试听→入库，三步缺一不可 |
| 换了 TTS 模型后音色大变 | 声纹不跨模型 | 要么退回原模型，要么在新模型下重建一个相近的（认可差异） |
| 情绪不够 | 一直在换 voice | 换 voice 等于换人。应调 `modifyIntensity`／`modifyTimbre`／`voicePitch` |

## 6. 一句话判据

**「这句话是谁的声音」由喂进去的那段音频样本决定；`voiceId` 只负责把这段样本生成出来。**
