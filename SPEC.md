# SPEC.md — Wallpaper Engine Web Manager 行为规格

本文档描述参考项目（ecokayiza/Wallpaper_Manager）的**可观察外部行为**。新实现只能依据本文档编写。

## 0. 来源与方法

本规格只使用以下来源：

1. 公开文档与构建文件：`README.md`、`config.json` 示例、`requirements.txt`、`build.bat`、`launcher.spec`。
2. 接口契约：README 的 API 表，以及页面表单元素的存在与用途。本任务没有读取、摘录或改写 `app.py`、`api/*.py`、`utils/*.py`、`static/js/app.js` 的实现逻辑。
3. 黑盒运行观察：
   - 在一个人工构造的 Steam 目录夹具上运行项目。夹具包含内容目录、多个用户的订阅文件、一个已安装清单文件，以及各种边界样例。
   - 用浏览器操作页面，并拦截请求与下载文件。
   - 在隔离的 `APPDATA` 下运行已打包的 exe。

文中标注：

- **[观察]**：运行时实测到的行为。
- **[README]**：仅来自 README，未单独验证。
- **[偏差]**：原项目的行为明显是缺陷。新实现必须按“要求”一栏处理，不得复刻缺陷。
- **[未验证]**：未测试。新实现可自行决定，但应保持保守。

### 0.1 术语

| 术语 | 含义 |
|---|---|
| 内容目录 | 配置项 `steam_library_path` 指向的目录，形如 `<Steam库>/steamapps/workshop/content/431960`，直接指向 `431960` 这一层 |
| 壁纸 | 内容目录下**名称全为数字**的子目录，目录名即 workshop ID。非数字名的目录、散落的文件都忽略，不计入任何统计 |
| 用户目录 | `userdata` 下以 Steam 用户 ID 命名的子目录 |
| 订阅文件 | `userdata/<用户ID>/ugc/431960_subscriptions.vdf` |
| 已安装清单 | `<内容目录>/../../appworkshop_431960.acf`，即内容目录上两级的 `workshop` 目录下。可由配置项 `workshop_file` 覆盖 |

### 0.2 通用响应约定

- 成功：`{"success": true, "data": ...}`。
- 失败：`{"success": false, "error": "<文本>"}`，并带相应的 HTTP 状态码。
- 部分操作（删除壁纸、打开文件夹）失败时返回 **HTTP 200**，正文是 `{"success": false, "message": "<文本>"}`。详见各模块。
- 所有 JSON 的非 ASCII 字符可以用 `\uXXXX` 转义，客户端必须能解析。

### 0.3 壁纸的可见元数据

每个壁纸目录内可以有一个 `project.json`（UTF-8）。

| 字段 | 取值与输出 |
|---|---|
| `title` | 字符串。**缺失**时输出为 `ID: <目录名>`。空字符串 `""` 与纯空白字符串原样保留，不回退。若 `workshopcache.json` 里该壁纸有非空 `title`，用缓存标题，不再用 `project.json` |
| `type` | 输出时转成小写。缺失或不可解析时输出 `null`。标签映射：`scene`→场景，`video`→视频，`web`→网页，其他任何值（含 `application`）和 `null`→未知。原始小写值仍在 `type` 字段里保留。若 `workshopcache.json` 里该壁纸有字符串 `type`，用缓存类型（转小写）覆盖 `project.json`；缓存文件不存在、损坏、没有该条目，或该字段缺失/类型不对时，仍用 `project.json` |
| `contentrating` | 输出字段名为 `content_rating`，**区分大小写，不做规范化**。缺失时输出 `null`。标签映射：`Everyone`→大众级，`Questionable`→家长指导级，`Mature`→成人级(R-18)，其他任何值（含小写的 `mature`、`Weird`）和 `null`→未分级。若内容目录同库的 `steamapps/common/wallpaper_engine/bin/workshopcache.json` 里该壁纸的标签含有 `Everyone`、`Questionable` 或 `Mature`，用这个标签覆盖 `project.json`（多个时取最后一个）。缓存文件不存在、损坏、没有该条目，或标签里没有这三档分级时，仍用 `project.json` |
| 大小 | 缓存条目有非负整数 `filesize` 时用它。没有这条缓存，或该字段缺失、类型不对时，用目录内**所有文件**（含 `project.json`、子目录中的文件）的字节数之和 |
| 大小文本 | 以 1024 为进制。单位依次为 `B`、`KB`、`MB`，更大的单位应自然延续。保留 1 位小数，例如 `0.0 B`、`500.0 KB`、`1004.1 KB`、`2.9 MB`。`GB` 以上 **[未验证]** |

`project.json` 不存在、JSON 语法错误，或带有 UTF-8 BOM 时，**所有字段都按缺失处理**。**[观察]**

## 1. 订阅判定逻辑

### 1.1 输入契约

**订阅文件**（Valve KeyValues 文本格式）的结构：

- 根节点名为 `subscribedfiles`。
- 根节点下有若干标量，如 `appid`、`time_last_updated`。读取时忽略它们。
- 根节点下还有若干以序号（`"0"`、`"1"`……）命名的子节点，每个子节点代表一条订阅，包含：
  - `publishedfileid`：workshop ID，字符串。
  - `time_subscribed`：Unix 时间戳，字符串。
  - `disabled_locally`：`"0"` 或 `"1"`。

**已安装清单**：根节点 `AppWorkshop`，其下 `WorkshopItemsInstalled` 的子节点键就是已安装的 workshop ID。

**用户集合**：`userdata` 下“含有订阅文件”的用户目录。**[观察]**

- 不含该文件的用户目录（没有 `ugc` 目录或没有该文件）不算用户，不出现在用户列表里。
- 订阅文件存在但**内容损坏**的用户**算**用户，出现在用户列表里，订阅数为 0。
- 用户之间按用户 ID 的**字符串升序**排列。例如 `1128121145` 排在 `720074591` 前面。

### 1.2 `disabled_locally` 的语义

- 条目的字段值**恰好等于字符串 `"1"`** 时，才视为本地禁用（不活跃）。**[观察]**
- 其他任何值都视为启用（活跃），包括 `"0"`、`"2"`、`"true"`、空串，以及字段缺失。
- 缺少 `time_subscribed` 时，详情中的订阅时间输出字符串 `Unknown`。
- 同一用户的文件里，同一个 `publishedfileid` 出现多次时，**最后一条生效**。例如先 `0` 后 `1` 视为禁用。
- 订阅文件里列出、但磁盘上没有对应文件夹的 ID，永远不会出现在列表和统计中。它也不计入用户的订阅数。

### 1.3 订阅判定规则

对某个磁盘上的壁纸 ID：

| 视图 | 已订阅的条件 |
|---|---|
| 所有用户（默认） | 至少有一个用户的**活跃**订阅包含它。即各用户活跃订阅的**并集**，并要求磁盘上有对应文件夹 |
| 单个用户 U | U 的活跃订阅包含它。其余磁盘上的壁纸一律是“未订阅”，**包括其他用户仍然在订阅的项** |

示例：

- 用户 A 对 X 本地禁用，用户 B 活跃订阅 X。
  - 所有用户视图：X 已订阅。
  - A 的视图：X 未订阅。
  - B 的视图：X 已订阅。
- 所有订阅它的用户都禁用了它的壁纸，在所有视图里都是未订阅。

### 1.4 输出契约

- **列表与统计**只使用订阅文件，**不使用**已安装清单。**[观察]**
  - 读不到任何用户的订阅文件时，磁盘上的壁纸全部归入未订阅，已订阅为 0。
- **详情接口**（`GET /api/wallpapers/<id>`）：
  - `subscribed`：见下面的回退规则。
  - `subscribed_by_users`：对该 ID 活跃的用户数。
  - `total_users`：订阅文件里**出现过**该 ID 的用户数，含已禁用的。
  - `subscription_details`：数组，每个出现过该 ID 的用户一项，字段为：
    - `user_id`
    - `time_subscribed`（字符串，可能是 `Unknown`）
    - `disabled_locally`（布尔）
    - `is_active`（布尔，等于 `!disabled_locally`）
  - `confidence`：观察到的值**恒为** `"high"`。
- **回退规则**（只影响详情的 `subscribed`）：**[观察]**
  - 当**根本没有任何用户订阅文件**时（`userdata` 为空目录，或各用户目录下都没有订阅文件），`subscribed` 取“该 ID 是否在已安装清单里”。此时 `subscribed_by_users`、`total_users` 为 0，`subscription_details` 为空数组。
  - 只要存在至少一个用户订阅文件，就只看订阅文件。即使该 ID 在已安装清单里，只要没有用户活跃订阅它，`subscribed` 也是 `false`。
  - 已安装清单也不存在时的结果 **[未验证]**，应当为 `false`。

### 1.5 边界条件

- 订阅数据**可能有最多约半分钟的缓存延迟**。手工修改订阅文件后，页面和接口可能暂时读到旧值。保存配置（`POST /api/config`）会立刻让缓存失效。**[观察]**
- `GET /api/users`：
  - 返回数组，每项为 `{id, display_name, subscription_count}`。
  - `display_name` 固定为 `用户 <id>`。
  - `subscription_count` = 该用户**活跃**且磁盘上存在文件夹的订阅数。
- `GET /api/stats?user=<id|all>`，`user` 省略等同 `all`：
  - 返回 `{total, subscribed, unsubscribed}`，每项为 `{count, size, size_formatted}`。
  - `total` 是磁盘上全部壁纸，**不受搜索或筛选影响**。
  - `subscribed + unsubscribed = total`。
  - 对**不存在的用户 ID**，三项全为 0（`total` 也是 0，`size_formatted` 为 `0.0 B`）。
  - 对存在但没有活跃订阅的用户，`total` 仍是全部壁纸，`subscribed` 为 0。
- 用户 ID 可能是任意字符串。找不到该用户时的行为见 2.5。

### 1.6 错误行为

- 订阅文件无法解析：该用户视为“零订阅”。不报错，页面不崩。
- 订阅文件读不到：同上。
- 整个 `userdata` 目录不存在或不可读：等同“没有用户”。见 4.4 的自动检测回退。

## 2. 列表与筛选

### 2.1 输入契约：`GET /api/wallpapers`

| 参数 | 规则 |
|---|---|
| `user` | 取 `all` 或省略时，结果是所有用户订阅的并集；取某个 Steam 用户 ID 时，只看该用户 |
| `search` | 标题子串，**不区分大小写**（含非 ASCII 字母）。首尾空白会被去掉。匹配的是**对外显示的标题**，所以回退标题 `ID: 100004` 也能被搜到，搜 `ID:` 会命中所有无标题壁纸。有真实标题的壁纸**不能**用 ID 数字搜到 |
| `wallpaper_type` | 空：不筛选。`scene`、`video`、`web`：与输出的小写 `type` 精确相等。`none`：`type` 缺失的壁纸。任何其他字面值（如 `application`）也按精确相等匹配。**参数值区分大小写**，`SCENE` 不匹配任何项 |
| `content_rating` | 空：不筛选。`Everyone`、`Questionable`、`Mature`：与上表得出的有效分级精确相等，**区分大小写**。`none`：有效分级缺失的壁纸。其他字面值也按精确相等匹配 |
| `favorite` | 空：不筛选。`1`：只保留缓存里 `favorite` 为 true 的壁纸（壁纸引擎里点过爱心的）。没有缓存条目的不算收藏 |
| `subscribed_page` / `unsubscribed_page` | 两栏各自的页码，从 1 开始 |
| `page` | 旧参数。同时作用于两栏，但被各栏的专用参数覆盖 |
| `page_size` | 见 2.3 |

- 搜索、类型、年龄分级、收藏四个条件之间是 **AND** 关系。搜索匹配的是对外显示的标题，所以缓存标题会盖过 `project.json` 的标题。
- 空字符串类型值（`type` 是 `""`）或空字符串年龄分级，既不被 `none` 匹配，也不属于任何标准值。**[观察，边缘情况]**

### 2.2 输出契约

```text
{ "success": true,
  "data": {
    "subscribed":   { "total", "page", "page_size", "total_pages", "wallpapers": [ ... ] },
    "unsubscribed": { 同上 } } }
```

壁纸项的字段：

- `id`（字符串。缓存里有该壁纸时用其 `workshopid`，否则用目录名）、`title`、`type`、`type_label`
- `content_rating`、`content_rating_label`
- `size`（字节整数）、`size_formatted`
- `path`（壁纸目录的绝对路径）
- `preview_available`（布尔）
- `preview_type`（`"image"`、`"gif"` 或 `null`）
- `subscribed`、`subscribed_by_users`、`total_users`
- `favorite`（布尔。缓存里点过爱心为 true）
- `workshop_url`（`steam://url/CommunityFilePage/<数字>`。优先用缓存里的合法链接，否则按上面的 `id` 拼出。非数字 ID 时为 `null`）

规则：

- 两栏分别按筛选结果统计 `total`。
- **每栏内部按对外显示的大小降序**（缓存 `filesize`，否则为目录字节数）。大小相等时的相对顺序不作要求。
- 目录扫描结果必须反映磁盘的实时变化，包括新增和删除。

### 2.3 分页参数

| `page_size` 取值 | 行为 |
|---|---|
| `10`、`20`、`50` | 按该值分页 |
| `0` | 不分页：返回该筛选条件下的**全部**结果，`page` 为 1，`total_pages` 为 1，响应里的 `page_size` 回显 0。导出用 |
| 其他整数（如 `7`、`-5`、`100`） | 按默认值 `20` 处理，响应的 `page_size` 为 20 |
| 省略 | `20` |
| 非数字（如 `abc`） | **[偏差]** 原实现返回 HTTP 500。**新要求**：按默认值 `20` 处理，或返回 400，不得崩溃 |

页码：

- 页码 ≤ 0：按 1 处理。
- 页码超过总页数：**夹到最后一页**，响应的 `page` 是实际返回的页。
- 非数字页码：**[偏差]** 原实现返回 500。新要求：按 1 处理，或返回 400。
- 一栏没有结果时，`page` 为 1，`total_pages` 为 1，`wallpapers` 为空数组，并非报错。
- `total_pages` = ⌈`total` / `page_size`⌉，最小为 1。

### 2.4 页面（UI）契约

- 两个标签页：**已订阅**（徽标显示数量）、**未订阅**（徽标显示数量）。默认显示已订阅。两栏各自分页，互不影响。
- 搜索框加搜索按钮，另有搜索历史下拉（见 4.6）。
- 用户下拉：
  - 第一项“所有用户”。
  - 其后是 `GET /api/users` 返回的每个用户，显示为“用户 <id>”。
- 类型下拉：全部类型、场景、视频、网页、未知。**未知**对应 `wallpaper_type=none`。
- 年龄分级下拉：全部分级、大众级、家长指导级、成人级(R-18)、未分级。**未分级**对应 `content_rating=none`。
- 收藏下拉：全部、我的收藏。**我的收藏**对应 `favorite=1`。
- 每个分页器包含：首页、上一页、页码按钮、下一页、尾页、每页条数下拉（10/20/50 条，默认 20）、页码跳转输入框和“跳转”按钮，以及“第 a-b 条，共 N 条”的文字。
- 每次翻页或刷新后，页面顶部的存储统计也会更新。统计包含：总占用、已订阅占用、未订阅占用、“可释放”（等于未订阅占用）、三类数量，以及已订阅/未订阅的占比条。
- 点击壁纸卡片打开详情弹窗：
  - 显示大预览、ID、标题、大小、类型、年龄分级、状态、路径（可复制）、各用户订阅详情。有工坊链接时多一行「工坊页面」，链接文字是「在 Steam 中打开」，地址是 `workshop_url`。点击后由系统拉起 Steam 客户端并打开该创意工坊页面。
  - 提供“打开所在文件夹”和“删除”按钮。
- 空结果显示“没有找到壁纸 / 当前分类下暂无壁纸数据”。

### 2.5 边界条件与错误行为

- **不存在的用户 ID**，或存在但没有订阅文件的用户目录：两栏的 `total` 都为 0，不报错。这与“用户存在但没有活跃订阅”**不同**（后者未订阅栏仍列出全部壁纸）。**[观察]**
- 内容目录为空、不存在，或 `steam_library_path` 留空：列表为空，统计全 0，**不报错**。详情返回 404。
- 非数字名的子目录和散落文件被忽略。
- **[偏差]** `project.json` 的顶层是数组而非对象，或 `title` 不是字符串（如数字）时，原实现在列表或搜索时抛 500。**新要求**：这些情况一律按字段缺失处理，不得影响整个列表。
- `GET /api/wallpapers/<id>`：
  - 成功时返回与列表项相同的字段，外加 `subscription_details`、`confidence`。
  - ID 不存在、非数字，或带后缀（如 `100001x`）：HTTP 404，`{"success": false, "error": "Wallpaper not found"}`。

## 3. 删除与导出

### 3.1 删除：输入契约与行为

**`DELETE /api/wallpapers/<id>`**

- 递归删除内容目录下该 ID 的整个文件夹。
- **不触碰 Steam 订阅**：
  - 不修改、不删除任何用户的订阅文件。
  - 不修改已安装清单。
  - 不联网，也不调用 Steam 退订。
  - 删除前后各订阅文件的哈希相同。**[观察]**
  - 所以一个已订阅壁纸被删后，订阅文件里仍然列着它，但因为磁盘上没有对应文件夹，它不再出现在任何列表和统计中。
- 服务端接口**不拒绝**删除已订阅的壁纸。“只允许删除未订阅项”是界面层的约束。界面只在“未订阅”标签页提供批量删除。详情弹窗的删除按钮对已订阅项的行为 **[未验证]**。
- 成功：HTTP 200，`{"success": true, "message": "Wallpaper deleted successfully"}`。
- 失败（目录不存在、ID 非数字、目录内有只读文件或被占用的文件等）：**HTTP 200**，`{"success": false, "message": "Failed to delete wallpaper"}`。失败后目录**可能仍然存在**，部分文件是否已被删除不作保证。
- 重复删除同一个 ID：第二次返回上面的失败形式。
- **[偏差，安全缺陷]** 原实现对 `DELETE /api/wallpapers/..%5C..` 这类含路径穿越的“ID”返回成功，并**真的删除了内容目录的上级目录**（已在隔离夹具里验证，删掉的是夹具里的 `workshop` 目录）。**新要求**：
  - 路径里的 ID 必须是纯数字，不满足时一律按失败处理。
  - 解析后的目标路径必须在内容目录之内，且必须是内容目录的直接子目录。
  - 任何情况下都不得删除内容目录之外的任何东西。

**`POST /api/wallpapers/<id>/open-folder`**

- 在系统文件管理器里打开该壁纸目录。Windows 使用 `explorer`，成功路径 **[README]**。
- 目录不存在或打开失败：HTTP 200，`{"success": false, "message": "Failed to open folder"}`。

### 3.2 界面上的批量删除

仅存在于“未订阅”标签页：

- **复选框**：每张卡片一个复选框，另有“全选”复选框（只作用于当前页）。
  - 当前页只选中了一部分，或有其他页的选中项时，“全选”处于**半选**状态。
- **跨页保留**：**[观察]** 选中的 ID 集合在翻页之后**仍然保留**。
  - “删除选中”的确认文案和实际删除数量都包含其他页上选中的项。
  - 观察到的细节：回到先前页面时，已选项的复选框**不会重新显示为勾选**，但仍在待删集合里。新实现应当把这类项显示为勾选。这是更好的行为，而不是必须复刻的缺陷。
- **删除选中**：
  - 弹出确认：`确定要删除选中的 N 个壁纸吗？此操作不可撤销！`，N 为全部选中项数。
  - 确认后，对每个选中的 ID **逐个**发 `DELETE /api/wallpapers/<id>` 请求。
  - 完成后提示（toast）“成功删除 N 个壁纸”，重新加载列表、统计和路径提示。
  - 没有选中任何项时的行为 **[未验证]**。
- **删除全部**：
  - 只针对未订阅栏**当前页已加载的那几项**，**不会**删除所有未订阅项。
  - 确认文案：`确定要删除所有 N 个未订阅壁纸吗？此操作不可撤销！`，N 为当前页项数。
  - 执行方式与“删除选中”相同，逐个删除这些项，然后提示“成功删除 N 个壁纸”。
- 已订阅标签页**没有**批量删除按钮，只有导出。

### 3.3 导出

**请求**

- 点击“导出列表”后，页面请求 `GET /api/wallpapers?subscribed_page=1&unsubscribed_page=1&page_size=0`，并在设置了时追加当前的 `search` 和 `user`。
- **不**携带 `wallpaper_type`、`content_rating` 和 `favorite`：类型、年龄分级与收藏筛选只影响屏幕上的列表，不影响导出。**[观察]**
- 导出的是**当前标签页对应那一栏**的全部匹配项，不是当前页，而是全部。
- 即使屏幕上因类型筛选而显示为空，导出仍然会导出该栏的全部匹配项。**[观察]**

**文件**

- 文件名：`wallpapers_subscribed_YYYY-MM-DD.csv` 或 `wallpapers_unsubscribed_YYYY-MM-DD.csv`。日期是本地当天日期。
- MIME 类型：`text/csv;charset=utf-8;`。
- **编码**：UTF-8，**带 BOM**（开头三个字节 `EF BB BF`），方便 Excel 识别。
- 行分隔符：`\n`。**最后一行后没有换行符**。
- 表头固定为：`ID,标题,类型,年龄分级,大小,状态,路径`。
- 每个壁纸一行，字段含义：

| 列 | 内容 |
|---|---|
| ID | 数字 ID，**不加引号** |
| 标题 | 对外显示的标题（含 `ID: <id>` 回退标题），**始终加双引号**，内部的 `"` 写成 `""` |
| 类型 | 中文标签（场景/视频/网页/未知），不加引号 |
| 年龄分级 | 中文标签（大众级/家长指导级/成人级(R-18)/未分级），不加引号 |
| 大小 | 人类可读文本，如 `2.0 MB`、`500.0 KB`，不加引号 |
| 状态 | `已订阅` 或 `未订阅`，不加引号 |
| 路径 | 壁纸目录的绝对路径，**始终加双引号** |

- 行顺序：与 API 返回的顺序一致，即按大小降序。
- 完成后提示“成功导出 N 条数据”。
- 以 `=`、`+`、`-`、`@` 开头的标题是否做防公式注入处理 **[未验证]**。新实现可以在这些字段前加 `'` 前缀，但这不属于原行为。

### 3.4 错误行为

- 导出时，列表请求失败：提示错误，不生成文件。
- 导出时，该栏没有任何匹配项时的行为 **[未验证]**。

## 4. 配置与路径

### 4.1 配置字段

配置文件是 JSON。

| 字段 | 说明 |
|---|---|
| `steam_library_path` | 内容目录，直接指向 `.../workshop/content/431960`，**不是** workshop 根目录 |
| `steam_userdata_path` | Steam 的 `userdata` 目录。可省略或留空，留空表示自动检测 |
| `server` | `{host, port, debug}`。默认 `127.0.0.1`、`6789`、`true`（开发入口） |
| `workshop_file` | 可选，覆盖已安装清单路径。网页弹窗不编辑它 |
| `content_path` | 可选，覆盖内容目录。网页弹窗不编辑它 |
| `preview` | 对象。目前使用 `show`（布尔，默认 `true`）：预览图开关，仅在调试模式下能在页面关闭。其余键原样存取 |
| `theme` | 字符串，`light` 或 `dark`，默认 `light`：界面主题（本实现新增，见 6.1） |
| `repkg` | 对象，解包选项（本实现新增，见 6.2）：`copy_project`（布尔，默认 `true`）、`overwrite`（布尔，默认 `false`）、`no_tex_convert`（布尔，默认 `false`）、`only_exts`、`ignore_exts`（字符串，默认 `""`） |

- 配置文件示例（README）：
  - `steam_library_path` 为 `F:\SteamLibrary\steamapps\workshop\content\431960`。
  - `server` 为 `{"host": "127.0.0.1", "port": 6789, "debug": true}`。

### 4.2 配置接口

**`GET /api/config`**

- 返回 `data` 对象，包含上表**全部键**。
- 未设置的键输出默认值：字符串键输出 `""`，`preview` 输出 `{}`，`theme` 输出 `light`，`server` 输出当前生效的 host、port、debug，`repkg` 输出带默认值的完整对象。

**`POST /api/config`**（正文 JSON）

- 只持久化白名单键：`steam_library_path`、`steam_userdata_path`、`workshop_file`、`content_path`、`server`、`preview`、`theme`、`repkg`。`theme` 不是 `light`/`dark` 时返回 400；`repkg` 的字段类型不对、或 `only_exts`/`ignore_exts` 含字母数字、点、下划线、逗号以外的字符时返回 400（`server`、`repkg` 都按字段合并，只改请求里出现的字段）。其他键（如 `evil`）**静默忽略**，不写入文件，也不出现在 GET 结果里。**[观察]**
- 成功：HTTP 200，`{"success": true, "message": "配置保存成功"}`。
- 请求正文为空对象或空：HTTP 400，`{"success": false, "error": "请求数据为空"}`。
- 写入前把**当前**配置文件备份为同目录的 `config.json.bak`，然后写新文件。**[观察，开发与打包均如此]**
- 路径类字段的修改**立即**参与下一次查询，并让订阅缓存失效。
- `server` 的 `port` 和 `debug` 要**重启进程**才生效。
- 接口本身接受任意 `server.host`。网页弹窗保存时会强制写成 `127.0.0.1`。**[README]**
- 网页配置弹窗只有这些输入：内容目录、userdata 目录、端口、调试开关。内容目录和 userdata 目录各带「浏览…」按钮，内容目录另有「自动查找」按钮（见 4.7）。
- 保存配置时 `preview` 会随请求带回，不会因为保存配置被清空。

### 4.3 数据目录

| 环境 | 配置、搜索历史所在目录 |
|---|---|
| 开发（`python app.py` 或启动器，从源码运行） | 项目根目录：`config.json`、`search_history.json` |
| 打包后的 exe | `%APPDATA%\wpmanager\`：`config.json`、`config.json.bak`、`search_history.json`。不写在 exe 旁边 |

**首次运行打包版**：**[观察]**

- 目录不存在时自动创建。
- 把**内置的默认 `config.json`** 复制到 `%APPDATA%\wpmanager\config.json`，之后读写都用这份。内置默认就是仓库里的示例配置：`steam_library_path` 为仓库里示例的 Steam 默认安装路径，`server` 为 `127.0.0.1:6789` 且 `debug: true`，没有 `steam_userdata_path`。
- 此后第一次保存配置时才会生成 `config.json.bak`。`search_history.json` 在第一次写入搜索历史时生成。
- 复制只发生一次。之后以 `%APPDATA%` 里的文件为准。

任何读写配置或历史的逻辑都必须走数据目录，不得使用相对于当前工作目录的路径。

### 4.4 `userdata` 目录的解析与回退

`GET /api/steam-paths` 返回：

```text
{ "configured_userdata_path": <配置值或 null>,
  "actual_userdata_path":     <实际使用的路径>,
  "content_path":             <实际使用的内容目录>,
  "using_fallback":           <布尔> }
```

解析顺序：**[README；以下为 [观察] 验证过的部分]**

1. 配置了 `steam_userdata_path` 且该目录**存在**：使用它。`using_fallback` 为 `false`。
   - 目录存在但里面没有用户，或用户目录下没有订阅文件时，**不再回退**。此时视为“没有用户”，用户列表为空。
2. 配置的路径**不存在**：自动检测，`using_fallback` 为 `true`。
3. 没有配置，或配置为空串：自动检测，`using_fallback` 为 `false`，`configured_userdata_path` 为 `null`。

**自动检测顺序**：

1. Windows 注册表 `HKLM\SOFTWARE\WOW6432Node\Valve\Steam` 的 `InstallPath`，拼上 `userdata`。
2. 若干常见的 Steam 安装路径（README 只说“依次尝试注册表和常见安装路径”，具体清单 **[未验证]**，由新实现自行选定）。

- 页面在发生回退时显示提示，说明实际使用的路径。
- 自动检测的注册表与常见安装路径，也用于 4.7 的内容目录查找。
- 自动检测到的目录就是正常的 `userdata` 目录：其中的订阅文件照常参与订阅判定，用户列表照常列出用户。
- `content_path` 取值：
  - 配置了 `steam_library_path`：取其值。
  - 留空：输出 `.`。这时列表为空，不报错。

### 4.7 内容目录的自动查找与目录选择

**`GET /api/detect-paths`**

- 返回 `{"content_dirs": [...], "userdata": <路径或 null>}`。
- `content_dirs`：存在的 `<库>/steamapps/workshop/content/431960` 列表，已去重，按发现顺序排列。库的来源依次为：Windows 注册表 Steam 安装位置与常见安装路径；每个 Steam 根目录下 `steamapps/libraryfolders.vdf` 登记的所有库；各盘符下的常见目录名（`Steam`、`SteamLibrary`、`Games\Steam` 等）。
- `userdata`：沿用 4.4 的自动检测结果。

**`POST /api/browse-directory`**，正文 `{"kind": "content" | "userdata", "initial": "<当前值，可选>"}`

- 在运行服务的这台机器上弹出系统文件夹选择框。只支持 Windows；其他系统返回 HTTP 500 和说明文字。
- 用户取消：`{"success": true, "data": {"path": null, "cancelled": true}}`。
- 选中后把所选目录规整为目标目录，`resolved` 表示是否找到：
  - `content`：接受 `<库>`、`<库>/steamapps`、`.../workshop`、`.../content`、`.../content/431960` 等，最终落到 `.../431960`。
  - `userdata`：接受 Steam 根目录（取其下的 `userdata`）或 `userdata` 本身。
- 找不到时原样返回所选路径，`resolved` 为 `false`，页面提示用户确认。
- `kind` 不是上面两个值：HTTP 400。

### 4.5 启动入口

| 入口 | 行为 |
|---|---|
| `python app.py` | 开发用，按配置的 `server.debug`（默认开启）运行，监听 `server.host:server.port`，默认 `http://127.0.0.1:6789` |
| `python launcher.py` 与打包后的 exe | 关闭调试与热重载，**约 2 秒后自动打开默认浏览器**。`build.bat` 通过 `launcher.spec` 打出单文件 `dist/wpmanager.exe`，控制台窗口保留 |

打包时需要带上模板、静态资源和默认配置，并依赖 Flask 与 vdf。`requirements.txt` 另外列了 Pillow，但运行行为并不使用它。

### 4.6 搜索历史

- 存储在数据目录的 `search_history.json`。
- `GET /api/search-history`：返回字符串数组，**最新的在前**，最多 **20** 条。
- `POST /api/search-history`，正文 `{"keyword": "..."}`：
  - 先去掉首尾空白。
  - 空串、纯空白或缺少 `keyword`：HTTP 400，`{"success": false, "error": "搜索关键词不能为空"}`。
  - 否则放到最前面。已有**完全相同**的关键词时，先删除旧项再放到最前面（去重）。
  - **去重区分大小写**：`alpha` 与 `ALPHA` 是两条。
  - 超过 20 条时丢弃最旧的。
  - 响应的 `data` 是更新后的完整数组。
- `DELETE /api/search-history`：清空，响应 `data` 为 `[]`。

## 5. 预览图查找

### 5.1 输入契约与输出

- 每个壁纸目录独立查找一张预览图。
- `GET /api/wallpapers/<id>/preview`：返回选中的文件，原样输出，`Content-Type` 按扩展名给出：`image/jpeg`、`image/png`、`image/gif`、`image/bmp`、`image/webp` 等。
- 没有可用预览图，或 ID 不存在：HTTP 404，`{"success": false, "error": "Preview not available"}`。README 提到的 `static/images/no-preview.png` 在仓库里不存在，因此实际就是 404。**[README + 观察]**
- 列表和详情里的 `preview_available` 与 `preview_type` 必须和上面的结果一致：
  - 选中的文件扩展名是 `.gif`：`preview_type` 为 `gif`。
  - 其他图片：`image`。
  - 没有预览图：`preview_available` 为 `false`，`preview_type` 为 `null`。
- **不做任何图像处理**：不缩放、不转码、不抽取 GIF 帧、不生成临时文件。直接返回文件字节。

### 5.2 查找规则（按顺序）

**第 1 步：标准名。** **[观察]**

- 只看壁纸目录的**顶层**（不看子目录），文件名主干为 `preview`。
- 扩展名按下面的优先级取第一个存在的：

  `jpg` > `jpeg` > `png` > `gif` > `webp` > `bmp` > `tga`

- **标准名的文件不受大小限制**。已验证 51 MB 的 `preview.jpg` 仍被选中并整文件返回。
- 其他名字（`thumbnail`、`cover`、`pic` 等）都不是标准名，只能走第 2 步。

**第 2 步：回退扫描。** 第 1 步没有结果时：**[观察]**

- **递归**扫描目录内所有文件，包括子目录。
- 只考虑扩展名属于下面集合的文件：`jpg`、`jpeg`、`png`、`gif`、`bmp`、`webp`、`tga`。
  - `svg`、`tif`、`tiff`、`ico`、`avif`、`jfif`、`apng`、视频文件等**一律不算图片**，即使它们是最后剩下的候选。
- 只考虑大小**不超过 50 MiB**（52,428,800 字节，含）的文件。**多一个字节就排除。**
  - 50,000,000 字节的文件仍然被考虑。
  - 0 字节的文件也被考虑，不会因为是空文件而跳过。
- 在候选中按扩展名优先级选一个，注意**这一步的顺序与第 1 步不同**：

  `jpg` > `jpeg` > `png` > `gif` > `bmp` > `webp` > `tga`

- 同一扩展名内：
  - 顶层的文件优先于子目录里的文件。
  - 同一目录内，按文件名升序取第一个。
  - 子目录之间、更深层级之间的先后 **[未验证]**。
- 扩展名比较与文件名匹配不区分大小写（在 Windows 上，`PREVIEW.JPG` 被当作标准名）。

**结果**：

- 第 1、2 步都没有结果，包括只有超过 50 MiB 的图片：`preview_available` 为 `false`。
- 只有被排除的非图片文件、没有任何图片：同上。

### 5.3 前端对预览的使用

- 卡片缩略图和详情弹窗的大预览都使用 `GET /api/wallpapers/<id>/preview`。
- `preview_available` 为 `false` 时卡片显示“无预览”占位。
- 预览图开关关闭时（见 6.1），卡片和详情都显示「预览已隐藏」占位，不请求预览接口。接口本身不受开关影响，仍按本节返回。

## 6. 其他已验证的接口与界面细节

- `GET /` 返回主页（HTTP 200）。页面右上角有“配置”和“刷新”按钮。
- “刷新”重新加载列表、统计和路径提示。
- 每次翻页、删除、保存配置后，页面还会重新请求 `/api/stats` 和 `/api/steam-paths`。
- 默认配置只监听本机回环地址 `127.0.0.1`。**[README]**

### 6.1 页面的预览图开关与加载态（本实现新增）

- **预览图开关**：只在 `server.debug` 为 `true` 时，顶部栏显示「显示预览图」复选框，默认勾选，状态写入 `preview.show`，即时生效并持久化。
  - 关闭后：列表卡片和详情弹窗都不显示图片，显示「预览已隐藏」占位，页面不请求 `/api/wallpapers/<id>/preview`。
  - `debug` 为 `false` 时开关隐藏，预览图一律显示。
- **加载态**：请求进行中，页面顶部显示进度条，列表和分页器变暗且不可点击；「搜索」「保存」等按钮显示忙碌状态。
  - 第一次加载时列表显示「加载中…」，失败时显示「加载失败,请点击刷新重试」。
  - 较早发出的列表请求即使后返回，也会被丢弃，不覆盖较新的结果。
  - 网络错误显示「网络错误,无法连接服务」，不静默失败。
- **明亮/暗色主题**：顶部栏有主题切换按钮（明亮模式显示月亮图标，暗色模式显示太阳图标），点击即时切换并写入 `theme`。
  - 页面渲染时就按 `theme` 设置 `<html data-theme>`，刷新后不会闪一下另一种主题。默认 `light`。
  - 保存失败时提示错误，当前页面保持已切换的主题。

### 6.2 解包(RePKG)（本实现新增）

这一节不是参考项目的行为，是本实现自己的功能。它调用第三方命令行工具 [RePKG](https://github.com/notscuffed/RePKG)（作者 NotScuffed，MIT 许可证，随程序分发的是未经修改的官方 v0.4.0-alpha `RePKG.exe`），把场景壁纸里的 `scene.pkg` 解成文件，并把 `.tex` 转成图片。来源与许可见 [ATTRIBUTION.md](ATTRIBUTION.md)。

**适用对象**：只有 `project.json` 里 `type` 为 `scene`（大小写不敏感）的壁纸。其他类型一律拒绝。

**界面**

- 详情弹窗：场景壁纸显示「解包」按钮，其他类型不显示。
- 批量解包：「已订阅」「未订阅」两个标签页的工具栏各有「批量解包」按钮。进入后出现选择条（全选本页场景、已选数量、解包选中、退出批量解包），只有场景壁纸出现勾选框，其他壁纸变暗且不可选。选择在翻页、搜索、筛选后保留，切换标签页或开始解包后退出批量模式。批量模式下未订阅栏的删除勾选框隐藏。
- 解包弹窗：开始前显示选项（复制项目文件、覆盖已有文件、不把 TEX 转成图片、仅提取/忽略扩展名）、保存位置和将要解包的壁纸；开始后隐藏选项，显示每个壁纸的状态和实时日志，运行中有「取消任务」。只有一张壁纸时，结束后有「打开输出目录」。同一时间只有一个任务，已有任务在运行时再次点击解包会直接显示它的进度。开始时使用的选项会写回 `repkg` 配置，下次沿用。

**输出位置**：每张壁纸的结果写在它自己的目录里，固定为 `<内容目录>/<id>/extracted`。没有总输出目录，也不能由请求指定路径。删除该壁纸时，这个文件夹会一起被删除。列表里的占用大小包含这些文件。预览图查找会跳过这个文件夹，避免把解出的贴图当成预览图。

**`POST /api/extract`**，正文 `{"ids": ["<id>", ...], "options": {...}}`

- `ids`：非空的字符串列表，去重后最多 500 个；每个 ID 必须是内容目录下存在的壁纸，且为场景类型。否则 HTTP 400，不启动任何进程。接口不接受路径，输入路径只由内容目录、ID 和固定文件名 `scene.pkg` 拼出。
- `options`：可选，字段同 `repkg` 配置，按 4.2 的规则校验，覆盖配置里的值，但不写回配置。
- 没有 `scene.pkg` 的场景壁纸不报错，任务里标为 `skipped`。
- 找不到随程序分发的 `RePKG.exe`：HTTP 500。已有任务在运行：HTTP 409。某一张壁纸的 `extracted` 目录创建失败时，这一张记为失败，其余继续。
- 成功时 `data` 是任务快照（同下）。壁纸按请求顺序逐个处理，一个失败不影响后面的。
- 命令为 `RePKG.exe extract [-c] [--overwrite] [--no-tex-convert] [-e <exts>] [-i <exts>] -o <输出子目录> <scene.pkg>`，所有值作为独立参数传递，不经过 shell。

**`GET /api/extract/<job>?since=<n>`**，`<job>` 可以用 `current` 表示最近一个任务

- `data`：`{id, status, output_dir, items, counts, log, next}`。`output_dir` 在只有一张壁纸时是它的 `extracted` 目录，多张时为空字符串。每条 `items` 的 `dir` 是该壁纸的 `extracted` 目录。
  - `status`：`running`、`done`、`cancelled`。
  - `items`：`[{id, title, status, message, dir}]`，`status` 为 `pending`、`running`、`ok`、`failed`、`skipped`、`cancelled`。
  - `log`：从第 `since` 行起的日志行；`next` 是下次传给 `since` 的值。日志在内存里最多保留 5000 行，更早的行被丢弃，`since` 小于保留的最早行时从最早行开始返回。
- 任务不存在（或已被淘汰，只保留最近 5 个）：HTTP 404。

**判定成功**：RePKG 退出码为 0 **且**输出里出现 `Done` 行。RePKG 对不存在的输入文件也返回 0，所以只看退出码会把失败当成成功；损坏的 PKG 同样不会打印 `Done`。

**`DELETE /api/extract/<job>`**：取消。终止正在运行的子进程，未开始的壁纸标为 `cancelled`，已经写出的文件**不删除**。对已结束的任务无害，返回当前快照。

**`POST /api/extract/<job>/open-output`**：任务只有一张壁纸时，在资源管理器里打开它的 `extracted` 目录。多张壁纸没有一个总目录，返回 HTTP 400。目录打不开时的响应格式同 `open-folder`。

## 7. 给新实现的汇总要求

1. 订阅判定只依赖各用户订阅文件，`disabled_locally` 只有字符串 `"1"` 表示禁用，多用户取活跃并集，详情接口在完全没有订阅文件时才回退到已安装清单。
2. 列表分已订阅、未订阅两栏，各栏按大小降序，筛选为 AND，分页按 2.3 的规则处理，**异常输入不得返回 500**。
3. 删除只删本地目录，不改动 Steam 订阅数据，ID 必须严格校验为纯数字，且目标必须位于内容目录之内。
4. 导出采用 3.3 的格式：UTF-8 带 BOM，固定表头，标题和路径加引号。
5. 配置只持久化白名单键，写入前备份，打包版把数据放在 `%APPDATA%\wpmanager`，首次运行复制默认配置。内容目录支持自动查找与选择框（4.7）。
6. 预览图按 5.2 的两步规则查找，不做任何图像处理。
7. 面对损坏或异常的 `project.json`、订阅文件，一律按“字段缺失”处理，不得让整个列表失败。

---

本规格不包含原代码的表达性内容，新实现应仅依据本规格编写。
