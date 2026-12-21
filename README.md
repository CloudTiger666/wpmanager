# wpmanager

本地 Web 工具：对照 Steam 的订阅记录，浏览并清理 Wallpaper Engine 创意工坊里**已取消订阅但仍占着磁盘**的壁纸。

壁纸标题、类型、年龄分级、大小和订阅状态都从本机文件解析，不联网，也不调用 Steam Web API。

> 仅支持 Windows（依赖 Windows 注册表自动检测 Steam 路径，并用资源管理器打开文件夹）。

## 功能

- **订阅对照**：把创意工坊内容目录里的壁纸分成“已订阅”和“未订阅”两栏，默认按文件夹大小从大到小排列。
- **多用户**：读取本机每个 Steam 用户的订阅文件，可查看全部用户的并集，也可切换到单个用户。
- **筛选与搜索**：按标题搜索，按类型（场景 / 视频 / 网页 / 未知）和年龄分级筛选，并保留最近 20 条搜索历史。
- **分页**：每页 10 / 20 / 50 条。
- **详情**：查看类型、分级、路径、各用户的订阅时间和本地禁用状态，可直接打开所在文件夹。
- **清理**：删除壁纸文件夹。批量删除只出现在“未订阅”标签页。
- **导出**：把已订阅或未订阅列表导出为 UTF-8（带 BOM）的 CSV。
- **存储统计**：数量、占用空间，以及可释放空间（即未订阅壁纸的占用）。
- **网页配置**：在页面里修改内容目录、`userdata` 路径、端口和调试开关。内容目录可以点「自动查找」，也可以点「浏览…」用系统对话框选择。
- **预览图开关**：调试模式下，顶部出现「显示预览图」复选框（默认勾选）。取消勾选后，列表和详情里都不显示预览图，适合在公共场合使用。
- **加载状态**：刷新、搜索、翻页、筛选和保存配置时，页面顶部显示进度条，列表变暗并暂时不可点击；请求失败会给出提示。

> **删除是永久的。** 删除操作直接移除整个壁纸文件夹，不经过回收站，也不会修改 Steam 的订阅数据。
> 删除前请确认列表里的内容。

## 快速开始

需要 Python 3（开发和测试使用 3.14）。

```powershell
pip install -r requirements.txt
python app.py
```

然后在浏览器打开 <http://127.0.0.1:6789>。

如果希望启动后自动打开浏览器，并关闭调试和热重载，用启动器：

```powershell
python launcher.py
```

首次使用请先在页面的配置里确认**内容目录**，它应当直接指向 `431960` 这一层，例如：

```text
C:\Program Files (x86)\Steam\steamapps\workshop\content\431960
```

不确定路径时，可以在配置弹窗里点「自动查找」：程序会检查 Steam 安装位置、`libraryfolders.vdf` 登记的所有 Steam 库和常见盘符目录。找不到时点「浏览…」手动选择，选 Steam 根目录、库根目录、`workshop` 或 `content` 都可以，程序会自动补全到 `431960`。

## 配置

配置是一个 JSON 文件 `config.json`：

| 字段 | 说明 |
|---|---|
| `steam_library_path` | 内容目录，指向 `.../steamapps/workshop/content/431960`，不是 workshop 根目录 |
| `steam_userdata_path` | Steam 的 `userdata` 目录。留空则自动检测（注册表和常见安装路径） |
| `server` | `{ "host", "port", "debug" }`，默认 `127.0.0.1`、`6789`、`true` |
| `workshop_file` | 可选，覆盖“已安装清单” `appworkshop_431960.acf` 的路径 |
| `content_path` | 可选，覆盖内容目录 |
| `preview` | `{ "show": true }`，预览图开关。只在调试模式下能在页面里关闭；默认显示 |
| `theme` | 界面主题，`"light"`（明亮，默认）或 `"dark"`（暗色）。页面右上角的按钮可切换并自动保存 |

- 从源码运行时，配置和搜索历史放在项目根目录。
- 打包后的 exe 把它们放在 `%APPDATA%\wpmanager\`，不写在 exe 旁边。
- 保存配置时，旧文件会先备份为 `config.json.bak`。端口和调试开关需要重启才生效。
- 服务默认只监听本机。它没有登录认证，请不要把端口暴露到局域网或公网。

## 打包

```powershell
pip install pyinstaller
build.bat
```

产物是单文件 `dist\wpmanager.exe`，已带上模板、静态资源、默认配置，以及第三方许可证声明。

查看内置的第三方许可证声明：

```powershell
wpmanager.exe --licenses
```

第三方组件的许可证说明见 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)。该文件在每次发布前都应根据实际依赖重新生成。

## 测试

```powershell
python -m pytest
```

测试覆盖订阅判定、筛选与分页、删除边界（含路径穿越）、CSV 导出、配置与搜索历史、内容目录查找与目录选择接口等行为。
前端交互没有自动化测试（预览图开关、加载态、选择框等只做了静态检查或未验证），详见 [VERIFICATION.md](VERIFICATION.md)。

## 接口

页面通过下面这些接口工作，也可以直接调用：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/wallpapers` | 壁纸列表（两栏、搜索、筛选、分页） |
| GET | `/api/wallpapers/<id>` | 壁纸详情 |
| GET | `/api/wallpapers/<id>/preview` | 预览图 |
| DELETE | `/api/wallpapers/<id>` | 删除壁纸文件夹 |
| POST | `/api/wallpapers/<id>/open-folder` | 在资源管理器中打开 |
| GET | `/api/users` | Steam 用户列表及订阅数 |
| GET | `/api/stats` | 存储统计 |
| GET | `/api/steam-paths` | 实际使用的 `userdata` 与内容目录 |
| GET | `/api/detect-paths` | 自动查找到的内容目录列表与 `userdata` 目录 |
| POST | `/api/browse-directory` | 弹出系统文件夹选择框（仅 Windows），`kind` 为 `content` 或 `userdata` |
| GET / POST | `/api/config` | 读取 / 保存配置 |
| GET / POST / DELETE | `/api/search-history` | 搜索历史 |

完整的行为约定见 [SPEC.md](SPEC.md)。

## 项目结构

```text
app.py              开发入口
launcher.py         启动器（打包入口，自动打开浏览器）
wpmanager/          后端：配置、路径、Steam 解析与目录查找、壁纸扫描、服务层、
                    系统目录选择框（dialogs.py）、Flask 路由
templates/ static/  前端页面
tests/              pytest 测试
SPEC.md             行为规格
VERIFICATION.md     验证与来源核查记录
ATTRIBUTION.md      参考来源与署名
```

## 参考来源与许可证

本项目是独立实现，思路参考了 [ecokayiza/Wallpaper_Manager](https://github.com/ecokayiza/Wallpaper_Manager)，
**不是**它的 fork 或二次开发版本，也不包含它的代码。详见 [ATTRIBUTION.md](ATTRIBUTION.md)。

本项目以 [MIT 许可证](LICENSE) 发布。
