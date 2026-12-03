# SceneContract

## 读取时机
交接分镜、外部平面图 renderer，或给视频节点挂场景资产时。

## 规则
- 包含 scene_state_ref、blocking、axis、time_group、camera_requests、asset_refs 与 continuity_invariants。
- 多机位/复杂调度场景增加 `layout_ref`（L 俯视布局图），单机位简单场景留空。
- P2 仅输出契约和 handoff，不宣称已生成平面图。

## 字段口径

| 字段 | 内容 |
| --- | --- |
| scene_state_ref | 该场景初始状态（含时段、地表、陈设） |
| blocking | 各角色站位点、朝向、移动路径（与 L 图同号） |
| axis | 轴线基准、机位侧、越轴依据 |
| time_group | 时间组（清晨/上午/夜…），同一场景内不许跳变 |
| camera_requests | 每个机位的 CameraSpec（站哪、朝哪、焦段、可见范围） |
| layout_ref | L 图引用；无 L 时标"单机位·无 L" |
| asset_refs | M、L、S 及道具/特效引用，须同源同版本 |
| continuity_invariants | 站位、接触、出入口、光源等连续不变量 |

## 同源铁律
- 同一 SceneContract 下的 M、L、S 必须来自同一空间母版/同一 3D 粗模，几何对齐。
- 母版升版，挂它的 L、S 全部作废重出，不许拿旧版混用。
