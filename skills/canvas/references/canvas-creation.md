# 画布创建（前置链路）

> 本文件补的是**「画布从哪来」**——原技能的入口假设画布已存在，缺了这一环。
> 结论来自 2026-11-19 在 LibTV 真实环境的多次实测（含一次把画布搬丢的事故）。

## 读取时机

要新建画布（一集一张、或一次任务一张）时。**在建任何节点之前**。

## 第一步：先认准「目标空间」的 id（这一步错，后面全错）

**一个 space 的 id 怎么拿**：

```text
list_projects → 找到该 space 下【已有的任意一个项目】
             → 取它的 projectSpaceId   ← 这就是 space id
```

**验证这个 id 是对的**：该项目的 `folderId` 与 `projectSpaceId` **相等**。相等才说明它挂在一个真实 space 上。

**最容易犯的错**：拿 `list_asset_folders` 返回的 id 当 space id。

| 来源 | 是什么 | 能不能当 space id |
|---|---|---|
| `list_projects` 里的 `projectSpaceId` | 真实的项目空间 | ✅ 这就是 |
| `manage_asset_folder` 建的 folder | 资产库**分类**（服务 `save_asset_from_node`） | ❌ **不可以** |
| `list_asset_folders` 返回的 `id` | 资产库分类的 id（`spaceType: 3` 不代表它是项目空间） | ❌ **不可以** |

> **事故**：把资产库分类的 id 当成 space id 传进 `update_project`，5 张画布全部从界面上"消失"了——它们被挂进一个没有 `projectSpaceId` 的资产库分类里。返回里 `projectSpaceId` 字段直接消失，就是这个错误的信号。
> **判据**：`update_project` 之后，返回里**必须有 `projectSpaceId` 且等于你传的 `folderId`**。字段没了 = 挂错地方。

**空 space 拿不到 id**：如果一个 space 里一个项目都没有，API 无法反查它的 id。做法是先建一个项目（它会拿到该 space 的 `projectSpaceId`），再拿这个 id 去挂其他项目。

## 第二步：建画布（不传 folderId）

```text
create_project(name, idempotencyKey)
  → 返回 projectId(uuid)，服务端临时分配一个 projectSpaceId
```

**不要传 `folderId`**——传了不生效，会被改写成新分配的 space。

## 第三步：搬进目标 space（必须做）

```text
update_project(projectId, folderId=<上一步认准的 space id>, idempotencyKey)
  → 成功标志：返回里 folderId == projectSpaceId == 你传的值，currentStateVerification: "verified"
```

**不搬的后果**：每张画布各占一个 space，「全部项目」里一堆散落卡片，进项目空间却看不到它们。

## 四条硬规则

1. **同一部剧的所有画布，`projectSpaceId` 必须全等**（不是 folderId 全等——两者相等时才可靠）。交付前逐个 `read_project` 自查。
2. **定位画布只认 `projectId`（32 位 uuid）**。space 的分配会变，写死必断。
3. **建错可原地改**：`update_project(projectId, folderId=<正确 space>)`，节点／边／图全保留、零计费。**不要删画布重建。**
4. **资产库分类与本剧画布空间是两回事**，都能当 `folderId` 传，但只有后者能让作者在项目空间里找到画布。

## 实测对照

| 场景 | 操作 | 结果 |
|---|---|---|
| 建画布传 folderId | `create(folderId=<资产库分类>)` | folderId 被改写，没落进目标 |
| 建画布不传 | `create()` | 得到临时 space，画布可用但不在项目空间 |
| **搬对了** | `update(folderId=<真实 projectSpaceId>)` | **folderId == projectSpaceId，verified** |
| **搬错了** | `update(folderId=<资产库分类>)` | **projectSpaceId 字段消失，界面上找不到画布** |

## 症状对照

| 现象 | 原因 | 处理 |
|---|---|---|
| 项目空间里看不到刚建的画布 | 少做了第三步 | `update_project` 搬进去 |
| 搬完之后画布反而"消失"了 | 把资产库分类 id 当成了 space id | 换真实 `projectSpaceId` 重搬；`read_project` 里 `projectSpaceId` 字段消失就是信号 |
| 「全部项目」里一堆散落卡片 | 都没搬 | 批量 `update_project` |

## 与 CanvasPlan 的关系

```text
认准 space id → create_project → update_project(搬进去)
              → CanvasPlan（main/experiment/asset_panel）
              → create_node（显式 x/y、不传 run）
              → 回读 → 授权 → 生成
```

CanvasPlan 里的 `canvas_id` 记 **projectId**，不要记 space 的 id。
