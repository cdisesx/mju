# StyleProfile 字段与用法

## 读取时机

建立或修改画风时；要确认"某个字段到底管什么"时；发现出图风格与预期不符、需要回查配置时。

## 规则

- 一份 profile 管一部剧。**换剧换文件，不换 skill。**
- `status` 未 `approved` 不得用于正式渲染。
- 修改生成新 `style_version`，**不重写已验收的旧版本**（旧图要对得上它的 `style_ref`）。

---

## 1. 字段映射（定稿六段 → JSON）

| 定稿六段 | 字段 | 类型 | 说明 |
|---|---|---|---|
| ① 一句话定调 | `visual_statement` | string | 人读的一句话；**若没写 `style_prefix`，它会被当作固定段使用** |
| ① 固定段 | **`style_prefix`** | string | **正向固定段**，图片与视频提示词的第一段，逐字复用 |
| ① 尾段 | `style_suffix` | string | 画质与材质尾段（分辨率感、渲染质感、边缘处理），可留空 |
| ② 影调与色温 | `tone` / `palette` / `color_temperature` | string | 主调、色板、色温 K |
| ③ 光 | `lighting` | string | 主光方向、硬软、逆光习惯、补光比例 |
| ④ 材质词 | `materials` | string | 金属／织物／皮肤／木石／水与烟 |
| ⑤ 构图与焦段 | `composition_defaults` / `aspect_defaults` | object | 景别偏好、机位高、焦段、画幅 |
| ⑥ 全局负面 | `global_negative` | array | **视频用**；防闪烁、跳帧、口型不同步 |
| ⑥ 图片负面 | **`image_negative`** | array | **图片用**；防照片化、平涂化、拼图化 |
| — | `category_overrides` | object | 按类别追加固定句（R 加底色、M 加无人、U 加纯黑底） |
| — | `prompt_framework_version` | string | 框架版本，改结构时 +1 |
| — | `slot_schema_ref` / `reference_policy_ref` | string | 槽位与参考策略的引用 |
| — | `trial_evidence_refs` | array | 试产证据（哪几张图让作者点了头） |
| — | `approved_ref` | string | 谁、何时批的 |
| — | `style_id` / `style_version` / `status` | string | 身份与版本 |

## 2. 两条负面为什么要分开

| | `image_negative` | `global_negative` |
|---|---|---|
| 用在 | R/C/X/M/S/P/U/KF | 视频节点 VP |
| 防什么 | 照片化、平涂化、拼图化、可读文字、分格线 | 闪烁、跳帧、口型不同步、BGM、镜头抖动 |
| 混用的后果 | 图片里塞"不要镜头抖动"→ 白占额度 | 视频里塞"不要毛孔"→ 误伤写实段落 |

## 3. `category_overrides` 怎么写

键是资产类别代码，值是**追加在固定段后面的那一两句**：

```json
"category_overrides": {
  "R": "设定板专用：背景为纯色平铺 <色值>，颜色均匀一致，不加渐变/纸纹/墨晕/暗角；左区为面部（正面大特写＋四分之三侧＋正侧），右区为三张等宽全身（正面与右侧90°无头、仅背面有头）。",
  "M": "全览专用：绝对无人，只画初始态。",
  "U": "特效专用：纯黑底，只画形状，不画人不画兵器。"
}
```

**只写"这一类别额外要什么"，不要重复 `style_prefix` 里已有的内容。**

## 4. 版本纪律

| 动作 | 做什么 |
|---|---|
| 改一句措辞、换一个材质词 | `style_version` +1（**这已经是换画风**） |
| 只补 `category_overrides` | 可不动版本，但要记变更 |
| 换整部剧的画风 | 新文件或用 `style_version` 大版本 +1，**全量重出** |

**判据**：只要出图会变，就是版本变更。别用"改一点点"骗自己。

## 5. 示例（结构参考，具体值随项目）

```json
{
  "style_id": "STYLE-PROJECT-A",
  "style_version": "1",
  "status": "approved",
  "visual_statement": "<一句话定调>",
  "style_prefix": "<正向固定段：类型 + 质感 + 它不是什么>",
  "style_suffix": "<画质尾段>",
  "tone": "<主调>",
  "palette": "<色板>",
  "color_temperature": "<色温>",
  "lighting": "<光>",
  "materials": "<金属；织物；皮肤；木石；水与烟>",
  "composition_defaults": { "aspect": "16:9" },
  "aspect_defaults": { "default": "16:9" },
  "image_negative": ["<图片负面>"],
  "global_negative": ["<视频负面>"],
  "category_overrides": { "R": "<R 专属固定句>" },
  "prompt_framework_version": "1",
  "slot_schema_ref": "<SLOT>",
  "reference_policy_ref": "<REF_POLICY>",
  "trial_evidence_refs": ["<试产图>"],
  "approved_ref": "<审批号>"
}
```
