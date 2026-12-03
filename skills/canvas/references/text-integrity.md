# 文本与绑定核验

## 读取时机

回读提示词、引用或媒体时；**以及任何增删引用边之前**（§2）。

## 规则

- 比较 expected/actual render hash、reference_order_hash 和 slot 绑定。
- 差异报告只返回最小 diff 和 ArtifactRef。
- 文本一致不代表画面内容通过；后者进入 P1 外部验收。

---

## 1. 引用写 `{{Node <id>}}`，不写 `{{Image n}}`

| 写法 | 结果 |
|---|---|
| prompt 里写 `{{Node i-abc123}}` | ✅ 服务端原位换算成 `{{Image n}}`（只数图片）／`{{Audio n}}`（只数音频）**两种之一**，不会有第三种。**见到 `{{Mixed n}}` 就是编号被手写过**（见 §3.1） |
| prompt 里直接写 `{{Image 1}}` | ❌ 建节点阶段报 `invalid-index`；即使成功，位序也不受你控制 |

**不要自己写「图1／图2」「第一张／第二张」**——模型只认占位符。

## 2. 提示词与 `left` 是同一件事的两面

```text
prompt 里有 {{Node X}}  ⇔  left / imageListOrder 里有 X
```

少一处 → `NODE_VALIDATION_FAILED: Media reference not connected`。

**改一处必须同步改另一处。**

## 3. 位序：`left` 数组顺序就是 `{{Image n}}` 的编号

| 顺序 | 是谁 |
|---|---|
| `left[0]` | `{{Image 1}}` |
| `left[1]` | `{{Image 2}}` |
| … | … |

**不许调换。** 首帧、场景、人物、道具的先后顺序，决定了模型把谁当空间、当脸、当道具。

### 3.1 占位符只有两种形态：`{{Image n}}` / `{{Audio n}}`；见到 `{{Mixed n}}` 即判缺陷

2026-11-24 回读 24 个节点（E25–E28）当时看到「三种形态并存」——E26-N01 是 `Image/Audio`，E25-N01 是 `Mixed`。
**2026-11-29 查明：`Mixed` 不是第三种形态，是「这个节点的编号曾经被手写」的痕迹**（服务端只用 `{{Node <id>}}` 写入时会回写 `Image`／`Audio`）。所以判据不是「按实际形态反查」，而是「**Mixed 一律判缺陷、整篇重写成 `{{Node <id>}}`**」。详见 `mcp-pitfalls.md` §2.1。

| 占位符 | 反查哪个列表 | 说明 |
|---|---|---|
| `{{Mixed n}}` | ~~`mixedListOrder[n-1]`~~ → **不要解，直接列为缺陷** | **`mixedListOrder` 不是「图片在前、音频在后」**——它按挂载历史交错排布，后补的图会停在音频之后。见下方订正 |
| `{{Image n}}` | `imageList[n-1]` | 只含图片，独立计数 |
| `{{Audio n}}` | `audioList[n-1]` | 只含音频，与图片**分开计数** |

**订正（2026-11-29）**：旧文写「`mixedListOrder` 恒为图片在前、音频在后」——**这是错的，正是那次事故的成因**。实测 6 图 1 音的节点：`imageList=[KF,L,S,C,P61,U105-02]`、`audioList=[V105]`、`mixedListOrder=[KF,L,S,C,P61,V105,U105-02]`。**平台解析 `{{Mixed 6}}` 用「先数图片」→ U105-02（实际生效）；而拿 `mixedListOrder[5]` 反查 → V105（假正确）。** 位序由**挂载历史**决定，不由类型分组。**审计 `{{Image n}}`/`{{Audio n}}` 只信 `imageList`/`audioList`，永不读 `mixedListOrder`。**

**所以判据改了**：
- `{{Image n}}`／`{{Audio n}}` → 按对应列表反查，**指错才是错**；
- `{{Mixed n}}` → **不解它**。它意味着这个节点的编号是手写的，一律整篇重写成 `{{Node <id>}}`，让服务端重算。详见 `mcp-pitfalls.md` §2.1。


## 4. 增删引用之前：先把该节点的引用全部锁成 `{{Node id}}`

**为什么必须先锁：**

| 操作 | 实际行为 | 后果 |
|---|---|---|
| `leftEnsure` | **只保证存在，不排序** | 新加的图可能插到中间，首帧位置变了 |
| `leftAdd` | **只追加到末尾** | 原本 `{{Image 1}}` 是首帧，追加后首帧仍是 1，但新图成了最后一张；若你同时把它写进 prompt 的 `{{Image 1}}` 位置，位序就错位了 |

**正确流程：**

```text
① read_node 拿当前 prompt 与 left
② 把 prompt 里所有 {{Image n}} 改写成 {{Node <对应 id>}}
③ 再执行 leftEnsure / leftAdd
④ 回读，确认每个 {{Node id}} 都能在 left 里找到，且顺序符合预期
```

**判据一句话**：只要 prompt 里还有 `{{Image n}}`，就不要动引用边。

## 5. 回读要核什么

| 项 | 判据 |
|---|---|
| `modeType` | 与意图一致（`text2image` / `image2image` / `mixed2video` / `image2video`） |
| `imageListOrder` | 长度与 `imageList` 相同；**先后不比**（顺序不承载语义，见 `mcp-pitfalls.md` §3.10），只用来反查编号 |
| prompt 里的占位符 | 数量与 `imageListOrder` 一致；每个 `{{Node id}}` 都能解析；**每个 `{{Image n}}` 反查回来对得上设计资产**；**`{{Mixed n}}` 出现即判缺陷**（§3.1） |
| 文本 hash | `render hash` 相同 ≠ 画面相同；**逐字 diff 才算文本一致** |
| 绑定 | `bindingStatus` 落后 10–20 分钟，**不可信、不可据此重投** |

## 6. 长文本回写的近形字风险

整段回写 700–1400 字提示词，会出现同位置字被换成近形/近音字，**字数一样、长度校验抓不到**。

**所以**：批量改 10 个以上节点不要靠人/模型逐字搬运；真要做必须**逐字 diff**，不能只看 `ok:true`（`ok` 只证明写入成功）。
