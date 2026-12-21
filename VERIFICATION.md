# VERIFICATION.md

检查对象:`dev` 分支工作区(提交 `f86e93b` 之上的未提交修改:来源隔离整改、新增 5 个测试)。
检查日期:2026-12-21。所有输出都来自本次实际运行。

> 说明:本文是当时检查的原始记录。文中的“原仓库”“原实现”“`main` 分支”指重构前的旧代码(参考项目及作者基于它的旧版本),
> 它已经不在本仓库及其历史中;`dev` 分支后来成为现在的 `main`。文中的命令和路径不能在当前仓库里原样复现。

---

## 0. 本次检查中对代码做了哪些改动

| 改动 | 原因 |
|---|---|
| `wallpapers.py`:`folder_size`、`format_size` 重写 | 来源隔离检查(§2)发现与原实现近似 |
| 重命名 11 个标识符(见 §2.4) | 同上,降低偶然重名 |
| 新增 `tests/test_ui_contract.py`(4 个)、`test_delete.py` 增加 1 个 | 行为覆盖检查(§1)发现“删除只在未订阅栏”没有自动化测试,以及变异测试(§1.3)发现一条删除防线没有被测试 |

整改后重新跑了全量测试:

```
$ python -m pytest -v -p no:cacheprovider
...
============================= 153 passed in 5.65s =============================
```

(整改前 148 个,新增 5 个。0 失败、0 跳过。)

---

## 1. 行为覆盖

标记含义:**通过** = 有自动化测试且通过;**失败** = 有测试且不通过(本次没有);**未覆盖** = 没有自动化测试。
“未覆盖”里有一部分我手工做过验证,在备注列注明,并在 §1.2 附了日志;手工验证不等于自动化覆盖,所以仍标“未覆盖”。

### 1.1 逐条对照

| # | SPEC 契约 | 对应测试 | 结果 | 备注 |
|---|---|---|---|---|
| §0.1 | 壁纸 = 名称全为数字的子目录;非数字目录、散落文件被忽略 | `test_listing::test_only_numeric_directories_are_wallpapers_and_scan_is_live` | 通过 | |
| §0.2 | 成功/失败响应形态;部分操作失败返回 HTTP 200 + `message` | `test_delete::test_repeated_delete_returns_failure_with_http_200`、`test_open_folder`、`test_config_history::test_post_config_rejects_empty_body` | 通过 | |
| §0.3 | `title` 缺失→`ID: <目录名>`;空串/纯空白原样保留 | `test_missing_title_falls_back_to_id_but_empty_and_blank_titles_are_kept` | 通过 | |
| §0.3 | `type` 转小写;缺失→`null`;标签映射(含 `application`→未知) | `test_item_fields_and_labels`、`test_type_and_rating_labels`(4 参数) | 通过 | |
| §0.3 | `contentrating` 区分大小写、不规范化;小写 `mature`→未分级 | `test_type_and_rating_labels[100003-…-mature-…]` | 通过 | |
| §0.3 | 大小 = 目录内所有文件字节数之和(含 `project.json`、子目录) | `test_size_is_sum_of_all_files_including_project_json_and_subfolders` | 通过 | |
| §0.3 | 大小文本:`0.0 B`/`500.0 KB`/`1004.1 KB`/`2.9 MB`,更大单位延续 | `test_format_size`(8 参数,含 GB) | 通过 | TB 及以上规格标注“未验证”,未测 |
| §0.3 | `project.json` 缺失/语法错/带 BOM → 全部字段按缺失 | `test_broken_project_json_is_treated_as_all_fields_missing`(6 参数) | 通过 | |
| §1.1 | 只有含订阅文件的用户目录才算用户;损坏文件的用户算用户且订阅数 0 | `test_subscription::test_users_only_those_with_subscription_file_sorted_as_strings` | 通过 | |
| §1.1 | 用户按 ID **字符串**升序(`1128121145` 在 `720074591` 前) | 同上(夹具 `1128121145`/`42`/`720074591`) | 通过 | |
| §1.2 | **`disabled_locally` 恰为字符串 `"1"` 才禁用**;`"0"`、`"2"`、`"true"`、空串、缺失都算启用 | `test_only_exact_string_1_means_disabled` | 通过 | 变异 M1 被捕获(§1.3) |
| §1.2 | 缺 `time_subscribed` → `Unknown` | `test_detail_missing_time_subscribed_is_unknown` | 通过 | |
| §1.2 | 同一用户同一 ID 多次出现,最后一条生效 | `test_duplicate_id_in_one_file_last_entry_wins` | 通过 | 变异 M4 被捕获 |
| §1.2 | 磁盘上没有的 ID 不出现在列表/统计,不计入订阅数 | `test_ids_listed_in_subscription_file_but_missing_on_disk_never_appear`、`test_subscription_count_is_active_and_on_disk_only` | 通过 | |
| §1.3 | **所有用户视图 = 各用户活跃订阅的并集** | `test_all_users_view_is_union_of_active_subscriptions` | 通过 | 变异 M2 被捕获 |
| §1.3 | 单用户视图:其余壁纸一律未订阅,包括其他用户仍在订阅的项 | `test_single_user_view_treats_other_users_subscriptions_as_unsubscribed` | 通过 | 变异 M3 被捕获 |
| §1.3 | A 禁用、B 活跃:所有用户视图已订阅,A 视图未订阅,B 视图已订阅 | `test_user_a_disabled_user_b_active` | 通过 | |
| §1.3 | 所有订阅者都禁用 → 所有视图都未订阅 | `test_wallpaper_disabled_by_every_subscriber_is_unsubscribed_everywhere` | 通过 | |
| §1.4 | 列表与统计不使用已安装清单;读不到订阅文件时全部未订阅 | `test_no_subscription_files_means_everything_unsubscribed_in_list_and_stats` | 通过 | |
| §1.4 | 详情:`subscribed_by_users`、`total_users`、`subscription_details` 字段、`confidence: "high"` | `test_detail_subscription_fields`、`test_detail_of_unsubscribed_wallpaper` | 通过 | |
| §1.4 | 回退:**完全没有订阅文件时**才用已安装清单 | `test_detail_falls_back_to_installed_manifest_only_without_any_subscription_file` | 通过 | |
| §1.4 | 有订阅文件时忽略已安装清单;清单也不存在 → `false` | `test_detail_ignores_manifest_when_a_subscription_file_exists`、`test_detail_without_users_and_without_manifest_is_false` | 通过 | 变异 M11 被捕获 |
| §1.4 | `workshop_file` 配置项覆盖清单路径 | `test_manifest_path_can_be_overridden_by_workshop_file` | 通过 | 这是我对 §0.1/§4.1 的解读 |
| §1.5 | 订阅数据缓存约 30 秒;`POST /api/config` 立即失效 | `test_subscription_cache_is_invalidated_by_saving_config` | 通过 | 测试断言了“缓存期内读到旧值” |
| §1.5 | `/api/users`:`{id, display_name, subscription_count}`,`display_name` = `用户 <id>`,计数 = 活跃且在磁盘上 | `test_subscription_count_is_active_and_on_disk_only` | 通过 | |
| §1.5 | `/api/stats`:三项 `{count,size,size_formatted}`,`subscribed+unsubscribed=total` | `test_stats_totals_and_sizes` | 通过 | |
| §1.5 | 不存在的用户 ID → 三项全 0,`0.0 B` | `test_unknown_user_and_user_without_file_give_empty_columns` | 通过 | |
| §1.5 | 存在但没有活跃订阅的用户:`total` 仍是全部壁纸 | `test_user_with_corrupt_file_has_zero_subscriptions_but_all_wallpapers_unsubscribed` | 通过 | |
| §1.5 | `total` 不受搜索/筛选影响 | `test_stats_total_is_unaffected_by_search` | 通过 | `/api/stats` 本来不接受筛选参数,该测试偏弱 |
| §1.6 | 订阅文件损坏 → 该用户零订阅,不报错 | `test_user_with_corrupt_file_…` | 通过 | |
| §1.6 | 订阅文件**读不到**(权限等)→ 零订阅 | — | 未覆盖 | 代码有 `try/except`,没有造“不可读”的测试 |
| §1.6 | `userdata` 目录不存在 → 等同没有用户 | `test_missing_userdata_directory_means_no_users` | 通过 | |
| §2.1 | `search`:不区分大小写(含非 ASCII)、去首尾空白、匹配显示标题(含回退标题);有标题者不能用 ID 搜到 | `test_search_is_case_insensitive_substring_and_trimmed`、`test_search_matches_displayed_title_including_fallback_title`、`test_search_is_case_insensitive_for_non_ascii`、`test_blank_search_means_no_filter` | 通过 | |
| §2.1 | `wallpaper_type`:空/标准值/`none`/字面值;参数区分大小写 | `test_type_filter` | 通过 | |
| §2.1 | `content_rating`:精确且区分大小写;`none`=缺失 | `test_content_rating_filter_is_exact_and_case_sensitive` | 通过 | |
| §2.1 | 空串类型/分级既不被 `none` 匹配也不属于标准值 | `test_empty_string_type_and_rating_match_neither_none_nor_standard_values` | 通过 | |
| §2.1 | 三个条件 AND | `test_filters_combine_with_and` | 通过 | 变异 M12 被捕获 |
| §2.1 | `page` 旧参数作用于两栏,被专用参数覆盖 | `test_legacy_page_applies_to_both_columns_and_is_overridden` | 通过 | |
| §2.2 | 两栏结构、条目字段(含 `path` 绝对路径、`preview_*`) | `test_item_fields_and_labels`、`test_preview_flags_in_list_and_detail_match_the_selected_file` | 通过 | |
| §2.2 | 两栏分别统计 `total`;每栏按大小降序 | `test_filters_apply_to_each_column_total`、`test_each_column_is_sorted_by_size_descending` | 通过 | |
| §2.2 | 目录扫描实时反映磁盘新增与删除 | `test_only_numeric_directories_are_wallpapers_and_scan_is_live` | 通过 | |
| §2.3 | `page_size` ∈ {10,20,50} 生效;`0` 不分页;`7`/`-5`/`100`/`abc`/省略 → 20 | `test_page_size_values`(8 参数)、`test_default_page_size_is_20` | 通过 | |
| §2.3 | `page_size=0`:返回全部、`page=1`、`total_pages=1`、回显 0 | `test_page_size_zero_returns_everything_on_page_one` | 通过 | 变异 M7 被捕获 |
| §2.3 | 页码 ≤0→1;超范围夹到最后一页;非数字→1;空栏 `page=1,total_pages=1`;`total_pages=⌈total/size⌉` | `test_page_clamping_and_invalid_pages`、`test_empty_column_reports_page_one_of_one`、`test_pages_partition_a_column_in_size_order` | 通过 | |
| §2.3 | 异常输入不返回 500 | `test_malformed_requests_never_return_500` | 通过 | |
| §2.3 | 两栏分页互不影响 | `test_columns_paginate_independently` | 通过 | |
| §2.4 | 两个标签页(默认已订阅)、徽标;搜索框与按钮;用户/类型/分级下拉的选项与取值 | `test_ui_contract::test_filter_dropdowns`、`test_header_buttons_and_tabs` | 通过 | 只检查 HTML 结构 |
| §2.4 | 默认显示已订阅标签页 | — | 未覆盖 | 手工:首次加载截图中“已订阅”为激活标签 |
| §2.4 | 分页器:首页/上一页/页码/下一页/尾页/10-20-50 下拉/跳转输入框与按钮/“第 a-b 条，共 N 条” | — | 未覆盖 | 手工:点过“下一页”、改过每页条数,文字显示 `第 1-10 条，共 23 条`、`第 11-20 条，共 23 条`;首页/尾页/跳转按钮没点过 |
| §2.4 | 存储统计面板(总占用、已订阅/未订阅占用、可释放、三类数量、占比条) | — | 未覆盖 | 手工:截图中面板有数值与占比条;“可释放 = 未订阅占用”目测一致 |
| §2.4 | 详情弹窗内容与“打开所在文件夹”“删除”按钮 | — | 未覆盖 | 手工:弹窗能打开并显示 ID/标题/大小/类型/分级/状态/路径/订阅详情;按钮存在 |
| §2.4 | 空结果显示“没有找到壁纸 / 当前分类下暂无壁纸数据” | — | 未覆盖 | 未手工验证;文案在 `app.js` 里(grep 可见) |
| §2.5 | 不存在的用户/无订阅文件的用户目录 → 两栏都为 0 | `test_unknown_user_and_user_without_file_give_empty_columns` | 通过 | |
| §2.5 | 内容目录为空/不存在/留空 → 列表空、统计 0、详情 404,`content_path` 输出 `.` | `test_empty_missing_or_blank_content_directory_is_not_an_error` | 通过 | |
| §2.5 | 顶层为数组或 `title` 非字符串 → 按缺失,不影响列表 | `test_broken_project_json_…`(参数 `[1,2,3]`、`{"title":12345,…}`) | 通过 | |
| §2.5 | 详情 404:`{"success":false,"error":"Wallpaper not found"}`(不存在/非数字/带后缀) | `test_detail_not_found_variants` | 通过 | |
| §3.1 | 递归删除整个目录;成功响应原文 | `test_delete_removes_whole_folder_recursively_and_only_that_folder` | 通过 | |
| §3.1 | **不触碰订阅文件与已安装清单(删除前后哈希相同)** | `test_deleting_a_subscribed_wallpaper_does_not_touch_steam_data` | 通过 | |
| §3.1 | 失败(不存在/非数字/只读文件)→ HTTP 200 + 失败 `message`;重复删除失败 | `test_non_numeric_or_missing_ids_fail`(10)、`test_repeated_delete_…`、`test_readonly_file_makes_delete_fail_with_http_200` | 通过 | 只读用例仅 Windows 运行,本次已运行 |
| §3.1 | **路径穿越:ID 必须纯数字、目标必须是内容目录的直接子目录、不得删除目录外任何东西** | `test_path_traversal_never_deletes_anything_outside_content_dir`(13)、`test_service_level_validation_rejects_traversal_strings`、`test_numeric_entry_that_links_outside_…`、`test_link_to_an_identically_named_folder_outside_…` | 通过 | 变异 M5、M6 被捕获(M6 起初存活,已补测试,见 §1.3) |
| §3.1 | **服务端接口不拒绝删除已订阅壁纸** | `test_server_does_not_refuse_deleting_a_subscribed_wallpaper` | 通过 | |
| §3.1 | **“只允许删除未订阅项”是界面层约束:批量删除控件只在未订阅标签页** | `test_ui_contract::test_bulk_delete_controls_exist_only_in_unsubscribed_pane`、`test_export_button_exists_in_both_panes` | 通过 | 只检查 HTML 结构;行为见 §1.2-B |
| §3.1 | `open-folder`:成功;目录不存在/失败 → HTTP 200 + `Failed to open folder` | `test_open_folder`(打开动作被替身替换) | 通过 | 真正调用 `explorer` 没有测 |
| §3.1 | 详情弹窗“删除”对已订阅项的行为 | — | 未覆盖 | 规格标注“未验证”;我的取舍是允许并多一句警告 |
| §3.2 | 批量删除仅未订阅标签页;全选只作用于当前页;半选状态;跨页保留;已选项回到原页应显示勾选 | — | 未覆盖 | 手工(脚本驱动真实页面):见 §1.2-B |
| §3.2 | 删除选中:确认文案含全部选中数;逐个发 `DELETE`;toast “成功删除 N 个壁纸”;之后重新加载 | — | 未覆盖 | 手工:见 §1.2-B |
| §3.2 | 删除全部:只针对当前页已加载项;确认文案 N=当前页项数 | — | 未覆盖 | 手工:见 §1.2-B |
| §3.3 | **导出请求 `subscribed_page=1&unsubscribed_page=1&page_size=0`,按需追加 `search`、`user`,不带类型/分级** | `test_csv_export::test_export_request_carries_search_and_user_but_never_type_or_rating` | 通过 | 变异 M8 被捕获;真实页面里抓到的请求见 §1.2-A |
| §3.3 | **导出整栏全部匹配项,不是当前页;类型筛选导致屏幕为空时仍导出** | `test_export_contains_all_matches_not_just_one_page`、`test_export_search_narrows_but_type_filter_is_not_part_of_export` | 通过 | 变异 M7 被捕获;真实页面验证见 §1.2-A |
| §3.3 | 文件名 `wallpapers_<栏>_YYYY-MM-DD.csv`(本地日期) | `test_export_filename_uses_local_date` | 通过 | |
| §3.3 | MIME `text/csv;charset=utf-8;`;UTF-8 **带 BOM** | `test_header_and_bom_and_mime` | 通过 | |
| §3.3 | 行分隔 `\n`,末尾无换行 | `test_no_trailing_newline_and_only_lf_separators` | 通过 | 变异 M10 被捕获 |
| §3.3 | 固定表头 `ID,标题,类型,年龄分级,大小,状态,路径` | `test_header_and_bom_and_mime` | 通过 | |
| §3.3 | ID 不加引号;标题与路径始终加双引号,内部 `"`→`""`;类型/分级为中文标签;大小为文本;状态已订阅/未订阅 | `test_rows_fields_quoting_and_order`、`test_status_column_for_subscribed_export`、`test_export_id_is_unquoted_and_title_and_path_always_quoted` | 通过 | 变异 M9 被捕获 |
| §3.3 | 行顺序与 API 一致(大小降序) | `test_rows_fields_quoting_and_order` | 通过 | |
| §3.3 | 完成后提示“成功导出 N 条数据” | — | 未覆盖 | 手工:真实页面出现 `成功导出 28 条数据` |
| §3.4 | 导出时列表请求失败 → 提示错误、不生成文件 | — | 未覆盖 | 没有构造失败请求 |
| §3.3 | 该栏没有匹配项时的行为(规格“未验证”) | — | 未覆盖 | 我的取舍:提示“没有可导出的数据”,不生成文件 |
| §4.1/4.2 | `GET /api/config` 六个键与默认值 | `test_get_config_returns_all_six_keys_with_defaults`、`test_get_config_reads_existing_file` | 通过 | |
| §4.2 | `POST` 只持久化白名单键,其他键静默忽略 | `test_post_config_persists_whitelist_only_and_ignores_other_keys` | 通过 | |
| §4.2 | 写入前备份为 `config.json.bak` | `test_post_config_backs_up_previous_file` | 通过 | |
| §4.2 | 空正文 → 400 `请求数据为空` | `test_post_config_rejects_empty_body`(4 种) | 通过 | |
| §4.2 | 路径修改立即参与下一次查询;接受任意 `server.host` | `test_path_changes_take_effect_on_next_query`、`test_server_host_is_accepted_as_is` | 通过 | |
| §4.2 | 网页保存时 `host` 强制 `127.0.0.1` | — | 未覆盖 | 前端行为;代码在 `app.js` 的配置保存函数里,未执行过 |
| §4.2 | `port`/`debug` 重启才生效 | — | 未覆盖 | 按设计(运行期不重绑端口),没有测试 |
| §4.3 | 打包版:数据目录 `%APPDATA%\wpmanager`,首次运行复制内置默认配置,只复制一次 | `test_frozen_mode_data_dir_and_first_run_copy` | 通过 | 另外手工打了 exe 并在隔离 `APPDATA` 下运行过 |
| §4.3 | 开发环境数据放在项目根目录 | — | 未覆盖 | 测试都注入了 `data_dir` |
| §4.4 | `steam-paths`:配置存在/配置不存在→回退/留空→自动检测,`using_fallback`、`configured_userdata_path` 的取值,自动检测目录参与订阅判定 | `test_userdata_resolution_rules` | 通过 | |
| §4.4 | 注册表检测与常见安装路径 | — | 未覆盖 | 测试里把自动检测替换成了替身 |
| §4.4 | 发生回退时页面显示提示 | — | 未覆盖 | |
| §4.5 | `python app.py` / `launcher.py` / exe 行为;约 2 秒后自动开浏览器 | — | 未覆盖 | 手工:exe 起得来、`/` 与静态文件返回 200;“2 秒开浏览器”没有断言 |
| §4.6 | 搜索历史:最新在前、去重(区分大小写)、上限 20、去空白;400 文案;`DELETE` 清空 | `test_history_newest_first_deduplicated_case_sensitive_capped_at_20`、`test_history_rejects_blank_keywords_and_can_be_cleared` | 通过 | |
| §5.1 | 预览接口返回原始字节与 Content-Type;不存在 → 404 `Preview not available` | `test_preview_endpoint_returns_raw_bytes_with_content_type` | 通过 | |
| §5.1 | `preview_available`/`preview_type` 与所选文件一致 | `test_preview_flags_in_list_and_detail_match_the_selected_file` | 通过 | |
| §5.2 | 标准名 `preview.*` 优先级 jpg>jpeg>png>gif>webp>bmp>tga;不限大小;只看顶层;不区分大小写 | `test_standard_name_priority_…`、`test_standard_name_has_no_size_limit`、`test_standard_name_only_counts_in_top_level`、`test_standard_name_is_case_insensitive` | 通过 | |
| §5.2 | 回退扫描:递归;扩展名集合;≤50 MiB(含);0 字节也算;优先级 jpg>jpeg>png>gif>bmp>webp>tga;顶层优先;同目录文件名升序 | `test_standard_name_order_differs_from_fallback_order`、`test_fallback_size_boundary_is_50_mib_inclusive`、`test_fallback_accepts_empty_files`、`test_non_image_extensions_are_never_previews`(9)、`test_fallback_extension_priority_and_top_level_preference`、`test_fallback_extension_matching_is_case_insensitive` | 通过 | |
| §5.3 | 前端用预览接口;无预览时显示“无预览”占位 | — | 未覆盖 | `app.js` 里有对应分支,没有执行过占位分支 |
| §6 | `GET /` 返回主页 200;“配置”“刷新”按钮 | `test_index_page_is_served`、`test_ui_contract::test_header_buttons_and_tabs` | 通过 | |
| §6 | 每次翻页/删除/保存配置后重新请求 `/api/stats` 与 `/api/steam-paths` | — | 未覆盖 | 手工:翻页与删除后统计数字有更新;没有抓请求验证 `steam-paths` |
| §7 | “异常输入不得返回 500”“损坏数据按缺失处理” | `test_malformed_requests_never_return_500`、`test_broken_project_json_…` | 通过 | |

#### 汇总(由脚本统计上表)

```
契约条目总数: 100   通过: 79   失败: 0   未覆盖: 21
```

(一条“契约条目”可能对应多个测试用例;全部测试用例:153 个通过。)
“未覆盖”的条目主要是前端交互、真实系统调用(注册表、`explorer`、自动开浏览器)和规格标注“未验证”的取舍,逐条见上表备注列,其中一部分有手工验证记录。

### 1.2 重点项的原始输出

#### A. CSV 导出 `page_size=0` 全量行为(真实页面,非单元测试)

在 47 个壁纸的演示数据上(19 个已订阅、28 个未订阅),启动应用,在浏览器里先把类型筛选设为“场景”,切到“未订阅”标签页,再点“导出列表”。通过 CDP 在页面里拦截 `fetch` 与 `Blob`:

```
tabs(无筛选时徽标):            已订阅=19  未订阅=28
设置类型=scene 之后屏幕上的徽标: 已订阅=4   未订阅=7
屏幕上未订阅栏实际卡片数:        7
导出时发出的请求:               /api/wallpapers?subscribed_page=1&unsubscribed_page=1&page_size=0
Blob.type:                      text/csv;charset=utf-8;
前 3 字节:                      ef bb bf
下载文件名:                      wallpapers_unsubscribed_2026-12-21.csv
行数(含表头):                   29         <- 28 个未订阅项全部导出,不受屏幕上的类型筛选影响
以 \n 结尾:                     false
toast:                          成功导出 28 条数据
前 4 行:
  ID,标题,类型,年龄分级,大小,状态,路径
  5047,"W ""47"", x",未知,大众级,905.0 B,未订阅,"C:\...\431960\5047"
  5046,"W ""46"", x",网页,大众级,890.0 B,未订阅,"C:\...\431960\5046"
  5045,"W ""45"", x",视频,大众级,885.0 B,未订阅,"C:\...\431960\5045"
```

对应的自动化测试:`test_export_contains_all_matches_not_just_one_page`(30 项 > 默认页大小 20 全部导出)和 `test_page_size_zero_returns_everything_on_page_one`。变异 M7(把 `page_size=0` 当成默认 20)导致 `test_csv_export::test_export_contains_all_matches_not_just_one_page` 等 2 个测试失败。

#### B. 删除仅限未订阅栏(界面层)与批量删除行为(真实页面)

自动化部分:`test_bulk_delete_controls_exist_only_in_unsubscribed_pane` 断言 `select-all`、`btn-delete-selected`、`btn-delete-all`、`grid-unsubscribed` 的祖先里有 `pane-unsubscribed`,且没有任何删除控件位于 `pane-subscribed`。

手工(脚本驱动真实页面,把 `window.confirm` 换成记录函数)。每页 10 条,未订阅栏共 28 项:

```
已订阅栏内的删除相关控件数(#btn-delete-selected/#btn-delete-all/#select-all/.card-check): 0

第 1 页勾选 2 项 → 翻到第 2 页再勾选 1 项 → 点“删除选中”
confirm 文案:   确定要删除选中的 3 个壁纸吗？此操作不可撤销！      <- 3 = 跨页选中总数
toast:          成功删除 3 个壁纸
徽标:           未订阅 28 → 25;已订阅 19 → 19

再点“删除全部”(当前页 10 项)
confirm 文案:   确定要删除所有 10 个未订阅壁纸吗？此操作不可撤销！  <- 10 = 当前页项数
徽标:           未订阅 25 → 15;已订阅 19 → 19
发出的 DELETE 请求共 13 个(3 + 10),逐个发送:DELETE /api/wallpapers/5047, /5046, /5037, ...
被删 ID 中包含已订阅壁纸(5001-5019):否
```

上一轮在页面里还观察到:“全选”只勾当前页;换每页条数后,第 2 页上已选项重新显示为勾选(10 个);当前页只有部分选中或有其他页选中项时“全选”为半选。

**需要指出的一点**:服务端接口不拒绝删除已订阅壁纸(§3.1 要求如此,有测试);“只能删未订阅”完全靠界面不提供入口。详情弹窗的“删除”按钮对已订阅项是可用的(多一句警告),这是我对规格“未验证”项的取舍。

#### C. 多用户订阅并集 / `disabled_locally` 语义

```
tests/test_subscription.py::test_all_users_view_is_union_of_active_subscriptions PASSED
tests/test_subscription.py::test_single_user_view_treats_other_users_subscriptions_as_unsubscribed PASSED
tests/test_subscription.py::test_only_exact_string_1_means_disabled PASSED
tests/test_subscription.py::test_duplicate_id_in_one_file_last_entry_wins PASSED
tests/test_subscription.py::test_wallpaper_disabled_by_every_subscriber_is_unsubscribed_everywhere PASSED
tests/test_subscription.py::test_user_a_disabled_user_b_active PASSED
```

`test_only_exact_string_1_means_disabled` 的数据:`"0"`、`"2"`、`"true"`、`""`、字段缺失都应为活跃,`"1"` 为禁用。

### 1.3 变异测试:这些测试会不会真的发现错误

在临时副本里每次只改一处实现,跑全量测试:

```
M1  disabled_locally:非 '1' 的真值也算禁用          被捕获; 失败 1  (test_only_exact_string_1_means_disabled)
M2  订阅并集改成只取第一个用户                       被捕获; 失败 4  (test_each_column_is_sorted_by_size_descending 等)
M3  单用户视图把其他用户的订阅也算已订阅             被捕获; 失败 3  (test_single_user_view_treats_other_users_…)
M4  重复 ID 改为第一条生效                           被捕获; 失败 1  (test_duplicate_id_in_one_file_last_entry_wins)
M5  删除:去掉纯数字 ID 校验                         被捕获; 失败 1  (test_non_numeric_or_missing_ids_fail[notes])
M6  删除:去掉“必须是内容目录直接子目录”检查         首次运行:存活(未被捕获)  <-- 测试缺口
    补充 test_link_to_an_identically_named_folder_outside_is_not_deleted 后重跑:被捕获; 失败 1
M7  page_size=0 当成默认 20                          被捕获; 失败 2  (test_export_contains_all_matches_not_just_one_page)
M8  导出请求多带上类型筛选(JS)                      被捕获; 失败 5  (test_rows_fields_quoting_and_order 等)
M9  CSV 标题不加引号(JS)                            被捕获; 失败 3
M10 CSV 末尾多一个换行(JS)                          被捕获; 失败 5
M11 回退规则:有订阅文件时仍用已安装清单              被捕获; 失败 2  (test_detail_subscription_fields)
M12 筛选里搜索条件在有 type/rating 时被绕过           被捕获; 失败 1  (test_filters_combine_with_and)
```

M6 暴露的缺口:旧的链接测试里链接目标的目录名(`outside`)不等于 ID,会被另一道检查(目录名必须等于 ID)挡住,于是“必须是内容目录的直接子目录”这一条从未被单独验证过。已补测试,链接目标改成同名目录 `elsewhere/300`。

### 1.4 没有被自动化覆盖的部分(汇总)

- **前端交互整体没有自动化测试**:分页器各按钮、跨页勾选、半选、确认文案、toast、配置弹窗、详情弹窗、搜索历史下拉。我只在真实页面里手工、脚本化地验证了其中一部分(§1.2-A、B 与上一轮的跨页勾选)。要覆盖它们需要引入浏览器自动化(Playwright 之类),目前没有。
- 导出的前端衔接代码(`app.js` 的导出函数)只在真实页面里跑过一次,不在 pytest 里。pytest 里测的是 `export.js`(CSV 构造与请求参数)与列表 API。
- 注册表检测、`explorer` 真正启动、“2 秒后自动开浏览器”、订阅文件不可读。

---

## 2. 来源隔离

### 2.1 方法与局限

用脚本(`wp_similarity.py`,放在系统临时目录,没有加入仓库)把新实现与 `main` 分支里的原实现逐项比较。脚本通过 `git show main:<路径>` 读取原文件,**我只看到它输出的聚合数字、相同的标识符名、完全相同的行和相似函数的名字,没有查看过原函数的完整正文**。比较范围:

| 原实现文件 | 对应的新实现 |
|---|---|
| `app.py`、`launcher.py`、`api/*.py`、`utils/*.py` | `app.py`、`launcher.py`、`wpmanager/*.py` |
| `static/js/app.js` | `static/js/app.js`、`static/js/export.js` |
| `templates/*.html` | `templates/index.html` |
| `static/css/style.css`、`launcher.spec`、`build.bat` | 同名文件 |

不比较:压缩/第三方文件(`bootstrap.min.css` 等)、`README.md`、`CLAUDE.md`/`AGENTS.md`。只比较 `main` 的最新提交。

检查项:Python/JS 标识符重合;规范化后相同的非平凡代码行(≥28 字符);连续 4 行片段;注释与 docstring;Python 函数体 token 序列相似度(difflib);文件级相似度。

这是机器筛查,不是法律结论。**规格强制的东西必然相同**,没有当作问题:API 路径、JSON 字段名、错误文案(如 `Wallpaper deleted successfully`、`Preview not available`)、配置键名、文件名(`431960_subscriptions.vdf`、`appworkshop_431960.acf`)、CSV 表头。

### 2.2 整改前的结果

```
[1] Python 标识符:重合且长度>=5 的 39 个(其中有意义的:invalidate_cache、APP_ID、get_users、delete_wallpaper、
    get_config、index、matches、stack、…)
[2] JS 标识符:重合 9 个: deleteSelected, doJump, items, openFolder, saveConfig, select, start, toast, total
[3] 完全相同的非平凡代码行: Python 4 行, JS 0, HTML 0, CSS 0
      (1 行缓存失效方法的签名,3 行目录大小累加循环里的 scandir 判断与累加语句;此处不再引用原文)
[4] 4 行片段重合: Python 8 个(目录大小累加的循环;format_size 的 `if size < 1024: return … size /= 1024 return … PB`)
[5] 注释:完全相同 0 条(相似度>=0.8 的只有“------”分隔线)
[6] 函数体 token 相似度 >=0.55:
      0.92  wpmanager/wallpapers.py:folder_size   <->  api/wallpaper.py:_compute_folder_size
      0.79  wpmanager/wallpapers.py:format_size   <->  api/wallpaper.py:_format_size
[7] 文件级相似度: app.py 0.012 | launcher.py 0.108 | app.js 0.023 | style.css 0.003 | index.html 0.055 |
                 launcher.spec 0.269 | build.bat 0.074
```

### 2.3 判定

**需要处理的(非偶然相似)**:

1. `folder_size`:与原 `_compute_folder_size` 的 token 相似度 0.92,且有 4 行完全相同。算法是“用栈迭代 + `os.scandir` + `follow_symlinks=False` + `except OSError: continue`”。这类写法本身是惯用法,但 0.92 加上同样的变量名(`stack`)和同样的 `try/except` 结构,我不能说是偶然。**而且我知道原因**:系统在会话开头自动注入的 `CLAUDE.md`/`AGENTS.md` 里写着“递归 `os.scandir` 累加文件大小(`_compute_folder_size`,用栈而非 rglob,更快)”。我写的时候受了这句话的影响(详见 §3)。
2. `format_size`:相似度 0.79,循环结构 `for unit in …: if size < 1024: return …; size /= 1024` 相同。同样属于“按单位逐级除 1024”这种常见写法,但 0.79 偏高。
3. `invalidate_cache`:方法名与原实现同名,也出现在上述注入文档里(`steam_parser.invalidate_cache()`)。

**判定为偶然/规格要求,不处理**:

- `appdata`:读取环境变量 `APPDATA` 的局部变量,规格 §4.3 规定。
- `items`、`select`、`start`、`total`、`entry`、`current`、`value`、`title`、`keyword`、`user_id`、`using_fallback`(规格 JSON 字段)等通用词。
- `__init__`、`create_app`、`main`(规格 §4.5 与工厂约定)。
- `launcher.spec` 0.269、`build.bat` 0.074:PyInstaller 的 `Analysis/PYZ/EXE` 样板与单行批处理,必然相似。
- 注释中的 `-----` 分隔线。

### 2.4 整改方式

| 项 | 处理 |
|---|---|
| `folder_size` | 重写为 `os.walk(followlinks=False)` + `os.lstat` + `stat.S_ISREG`,不再有显式栈、不再用 `scandir`/`DirEntry`。行为不变:不计符号链接,不进入链接目录 |
| `format_size` | 重写为“用 `1024 ** level` 找到单位等级,再一次性除”,不再有逐级除法循环。行为不变(同样的测试 8 个参数全部通过) |
| `invalidate_cache`(服务层与调用点) | 改名 `reset_subscription_cache` |
| `SubscriptionCache.get_users` | 改名 `users_for` |
| `APP_ID` | 改名 `WORKSHOP_APP_ID` |
| 路由函数 `index`/`delete_wallpaper`/`get_config` | 改名 `home`/`remove_wallpaper`/`read_config` |
| 过滤闭包 `matches` | 改名 `passes_filters` |
| JS `toast`/`deleteSelected`/`doJump`/`openFolder`/`saveConfig` | 改名 `notify`/`removeSelected`/`jumpToPage`/`openDetailFolder`/`submitConfig` |

### 2.5 整改后的结果(同一个脚本重跑)

```
[1] Python 标识符:重合且长度>=5 的 30 个 -> 其中除 appdata 外都是通用词/类型名,无 invalidate_cache/APP_ID/get_users
[2] JS 标识符:重合 4 个: items, select, start, total
[3] 完全相同的非平凡代码行: Python 0, JS 0, HTML 0, CSS 0
[4] 4 行片段重合: Python 0, JS 0
[5] 注释: 完全相同 0; 相似度>=0.8: 0   (去掉纯分隔线后)
[6] 函数体 token 相似度 >=0.55: 命中 0 对
    最相似的新函数: _fail <-> internal_error 0.55;  content_dir <-> get_content_path 0.53;
                    clear_history <-> get_config 0.51 ... (均为短小的通用函数)
[7] 文件级相似度: 与整改前相同(app.py 0.012 | launcher.py 0.108 | app.js 0.023 | style.css 0.003 | index.html 0.055)
```

整改后重新跑全量测试:153 个通过;`node --check` 对两份 JS 通过。

### 2.6 整改本身的污染说明

重写 `folder_size`/`format_size` 时,我已经看到过比较脚本输出的“原函数名、相同的 4 行、相似度数字”。我是按规格行为用另一种算法写的,没有再去看原函数正文,但这不是严格意义上的洁净室,因为我知道原来的大致形态。如果要最严格的隔离,这两个函数应该由没见过原代码的人重写。这两个函数加起来约 25 行,换人重写的成本很小。

---

## 3. 原代码接触记录

### 3.1 实现阶段(第一轮)

| 项 | 记录 |
|---|---|
| 打开/读取过原仓库的实现文件(`app.py`、`api/*.py`、`utils/*.py`、`templates/*.html`、`static/js/app.js`、`static/css/*.css`) | **没有** |
| 读取过 `SPEC.md` | 是(唯一的需求来源) |
| 读取过 `AGENT-RULES.md` | 否(未打开;该文件是内部过程规则,未随公开仓库发布) |
| 对原仓库执行过的 git 命令 | ① `git branch -a`(分支名)② `git log --all --format="%h %d %s"`(**看到了 `main` 的提交标题**,例如 `refactor(config): 重构配置文件管理和搜索历史路径逻辑`,只有标题,没有 diff)③ `git ls-files`(在 `dev` 上,只有 `AGENT-RULES.md`、`SPEC.md`)④ `git ls-tree -r --name-only main \| Measure-Object -Line`(**只取行数 28,没有看文件名**) |
| 浏览器/网络访问 | 没有访问过 GitHub 上的原仓库 |

### 3.2 需要明确标出的间接接触

**系统自动注入的 `CLAUDE.md` 与 `AGENTS.md`(两份内容相同)。** 它们出现在我的上下文里,不是我主动读取的,内容是对原实现的**架构说明**,不是源码,但包含大量实现细节。其中可能影响了我的设计的内容:

| 文档里的描述 | 我的实现里的对应物 | 说明 |
|---|---|---|
| “`_compute_folder_size`,用栈而非 rglob” | 第一版 `folder_size` 用栈 + scandir | **确认受影响**,已重写(§2.4) |
| `steam_parser.invalidate_cache()` | `invalidate_cache` | **确认受影响**,已改名 |
| `SteamParser.APP_ID` | `APP_ID` | 已改名 |
| 订阅缓存 30 秒 TTL | `CACHE_TTL_SECONDS = 30` | 规格 §1.5 也写了“约半分钟”,不算污染 |
| 配置白名单 `_CUSTOM_CONFIG_KEYS`、备份 `.json.bak` | `CONFIG_KEYS`、`config.json.bak` | 规格 §4.2 明确要求 |
| “列表阶段只取 ID 排序,本页阶段才算完整信息” | `list_wallpapers` 先算全体大小、再只给当前页构造完整条目 | 这是自然的做法,规格 §2.2 的排序与分页要求也会推出它;但我不能排除受到文档影响 |
| `ThreadPoolExecutor`(8 workers)并行算本页信息 | **没有采用** | |
| `utils/paths.py`、`get_data_dir()`/`get_config_path()` | `wpmanager/paths.py`、`prepare_data_dir()`/`config_path()` | 模块文件名 `paths` 相同,函数名不同;`paths` 是通用词 |
| 目录结构 `api/`、`utils/` | `wpmanager/`(单包) | 有意避开 |

我没有办法证明这些文档没有潜移默化地影响别的设计选择。以上是我能识别出来的全部。

### 3.3 本次检查阶段(第二轮)

| 项 | 记录 |
|---|---|
| 读取原仓库实现文件 | **是,由比较脚本通过 `git show main:<路径>` 读取**,范围见 §2.1。这是本次来源隔离检查必须做的,和你在第一轮禁止的“实现阶段读取”不同,但按你的要求标出 |
| 另外 | 为确认“原仓库有没有 LICENSE”,我执行了 `git ls-tree -r --name-only main`,**完整看到了 `main` 的文件清单**(28 个文件名,没有内容) |
| 我实际看到的内容 | 脚本打印的:相同/重合的标识符名;4 行完全相同的代码行(`def invalidate_cache(self) -> None:` 和三行 `scandir` 相关语句);8 个 4 行片段(目录大小循环与 `format_size` 的循环);原函数名与相似度数字(`_compute_folder_size`、`_format_size`、`internal_error`、`get_content_path`、`get_config`、`get_preview_path`、`_invalidate_wallpaper_cache`、`_save_search_history`、`_load_search_history`、`_check_vdf_subscription`);文件级相似度 |
| 我**没有**看到的内容 | 任何原函数的完整正文、原 HTML/CSS 的内容、原 `app.js` 的内容 |
| 之后是否据此修改了新代码 | 是:§2.4 的重写与改名 |

---

## 4. 许可证处置

### 4.1 事实

- 原仓库(`main` 分支文件清单)里**没有 `LICENSE` 文件**(`git ls-tree -r --name-only main` 的输出里没有)。没有许可证意味着默认保留全部权利,不能复制或改编其代码。这正是需要洁净室式实现和 §2/§3 这套记录的原因。
- 新代码没有内置第三方前端库(没有 Bootstrap、Font Awesome,也不引用 CDN)。运行时依赖:Flask(BSD-3-Clause)、vdf(MIT)。测试依赖:pytest(MIT)。打包 exe 用 PyInstaller(GPL-2.0 加引导程序例外,允许任意许可证分发产物);exe 里会带上 Flask/Werkzeug/Jinja2/vdf 等,分发时应附它们的许可证声明。

### 4.2 我的选择

**新代码建议用 MIT 许可证。** 理由:最宽松、与全部依赖兼容、对一个本地小工具没有强制开源的诉求。

**我没有创建 `LICENSE` 文件**,原因有两个:版权人姓名与年份只有你能定;许可证选择是你的决定,我只是按你的要求说明倾向。你确认后我可以加上。

另外有一件我无法替你确认的事:**`SPEC.md` 自称不含原代码的表达性内容,并说明它只来自 README、配置示例和黑盒观察。我没办法验证这一点**,也不知道写规格的人有没有读过原代码。如果你要分发,这条来源链需要由你自己担保。

### 4.3 ATTRIBUTION.md

已按你的建议在仓库根目录添加了 `ATTRIBUTION.md`(见该文件)。措辞做了克制:它说明**产品概念、功能与接口行为**来自原项目,并说明实现是独立完成的、没有复制代码,没有写成“基于原项目修改”。这与你第一轮的约束 5 一致。如果你更希望写得更强或更弱,直接改这个文件即可。

---

## 5. 结论

- 行为覆盖:见 §1.1 汇总。四个重点项:多用户订阅并集、`disabled_locally` 语义、CSV 导出 `page_size=0`、删除边界都有自动化测试且通过,并经变异测试验证有效。“删除仅限未订阅栏”这一条,服务端部分(不拒绝)有测试,界面部分只有静态结构测试加一次手工真实页面验证,**前端交互整体没有自动化覆盖**。
- 来源隔离:发现 `folder_size`、`format_size` 与原实现非偶然相似,以及若干同名标识符,已重写/改名并用同一脚本复测为 0 命中。但这是在已看到比对结果之后做的,严格的洁净室要求这两个函数由别人重写。
- 接触记录:实现阶段没有读过原实现文件;但自动注入的 `CLAUDE.md`/`AGENTS.md` 带入了设计信息,并确认影响了两处。
- 许可证:建议 MIT,未创建 `LICENSE`;已添加 `ATTRIBUTION.md`。

---

## 6. 增量功能检查(2026-12-21)

本节覆盖之后新增的功能:调试模式下的预览图开关、加载态、内容目录自动查找与目录选择、`preview` 配置项、数据目录与 exe 名称改为 `wpmanager`。§0–§5 是此前的记录,其中的测试数字(153)保持原样。

### 6.1 自动化测试

```
$ python -m pytest -q
159 passed in 5.31s
```

新增 `tests/test_path_detect.py`(6 个用例),覆盖:
- `resolve_content_dir`:选择 Steam 根、库根、`steamapps`、`workshop`、`content`、`431960` 都能落到 `.../431960`;选到不相关目录返回 `None`。
- `resolve_userdata_dir`:Steam 根取其下 `userdata`;`userdata` 本身原样返回。
- `detect_content_dirs`:读取 `libraryfolders.vdf` 的多个库,且候选重复时去重。
- `GET /api/detect-paths` 的返回结构。
- `POST /api/browse-directory`:选中后规整路径与 `resolved` 标志;取消;非法 `kind` 返回 400;选择框不可用时返回 500。

`dialogs.pick_directory` 在测试里被替换,**真正弹出系统选择框没有自动化覆盖**。

### 6.2 静态检查

- `static/js/app.js` 通过 `node --check`。
- `dialogs.py` 内嵌的 PowerShell 脚本通过 `Parser::ParseFile`,语法错误数为 0。

### 6.3 未验证

以下内容只做了代码阅读,没有在浏览器或真机上执行:
- 预览图开关的显示/隐藏、与 `debug` 的联动、刷新后是否保持。
- 加载态的进度条、列表变暗、按钮忙碌态,以及快速连续操作时丢弃过期响应。
- 「自动查找」「浏览…」按钮的实际交互,以及选择框在 Windows 上的表现。
- 用 `build.bat` 重新打包后的 `dist\wpmanager.exe` 在新机器上的首次运行。

---

## 7. 解包(RePKG)功能检查(2026-12-21)

本节覆盖集成第三方工具 RePKG 后新增的解包功能。设计和决策见 `docs/repkg-integration-plan.md`,行为约定见 SPEC.md §6.2,来源与许可见 ATTRIBUTION.md。

### 7.1 RePKG.exe 的来源核查

- 本机有两个 `RePKG.exe`:一个是 v0.2.2(2020),一个是 v0.4.0(2025,`RePKG 0.4.0+e69a76d…`)。集成用的是后者,因为官方 v0.4.0-alpha 增加了 TEXB0004 支持。
- 从 GitHub 官方发布页下载 `RePKG.zip`(v0.4.0-alpha),解出的 `RePKG.exe` 的 SHA-256 为 `B5E0D603BAD5BE7C6605C31B96DDFB8BC2391658F777872A56F283AB2038ACF1`,与 `vendor/RePKG.exe` 逐字节一致。
- 许可证全文取自官方仓库 `LICENSE`(MIT,Copyright (c) 2019 notscuffed);第三方声明取自发布包里的 `THIRD-PARTY-NOTICES.txt`。
- 没有对 `RePKG.exe` 做任何修改或逆向,只运行它并读取文本输出。

### 7.2 命令行为实测

用真实的场景壁纸 `scene.pkg` 和手工生成的 PKG 实测得到,实现依据这些结果,不是依据 GUI 包装器的假设:

- `extract -c --overwrite -o <目录> <scene.pkg>`:文件直接解到 `<目录>` 下(按包内路径分子目录),`.tex` 同时输出 `.jpg`/`.tex-json`,`-c` 把 `project.json` 复制进输出目录,结尾打印 `Done`。v0.2.2 和 v0.4.0 在这个样本上的输出文件一致。
- `-e json` 与 `-e .json` 效果相同;`-i tex,frag` 排除对应扩展名;`--no-tex-convert` 保留 `.tex` 且不生成图片。
- **输入文件不存在时退出码是 0**,只打印 `Input file not found`。所以不能只看退出码,实现以「退出码为 0 且出现 `Done` 行」判定成功。
- 损坏的 PKG(随意字节)同样得到失败判定(见 7.3 的真实测试)。

### 7.3 自动化测试

```
$ python -m pytest -q
208 passed in 5.85s
```

新增 `tests/test_extract.py`(46 个用例),另改 `test_config_history.py` 里对 `GET /api/config` 完整键集的断言(加入 `repkg`)。覆盖:

- 配置:`repkg` 字段的默认值、按字段合并、非法值(类型错误、扩展名含 `;` 或以 `-` 开头)返回 400、文件里手写坏值时回退默认。
- 纯函数:命令拼装(选项顺序、输入路径在最后)、输出子目录名清洗(路径分隔符、`..`、冒号、结尾点和空格、长度)、`is_inside`。
- 请求校验:空/非列表/非字符串 ID、路径穿越形式的 ID、不存在的 ID、视频类型(哪怕里面有 `scene.pkg`)、超过 500 个、非法选项,都返回 400 且不启动任何进程。
- 任务(假进程):成功路径的命令和输出目录、请求选项覆盖配置、配置的输出目录与相对路径、批量按顺序执行且单个失败不影响后续、退出码 0 但没有 `Done` 判为失败、没有 `scene.pkg` 标为跳过且不启动进程、重复 ID 只解一次、进程启动失败。
- 约束:输出目录位于或等于内容目录被拒绝、输出目录无法创建返回 500、缺少 `RePKG.exe` 返回 500、标题不能让输出逃出输出目录。
- 并发与取消:运行中再启动返回 409、取消终止进程并把未完成的壁纸标为 `cancelled`(第二个没有启动)、取消已结束的任务无害、未知任务 404、日志增量读取、日志上限与偏移一致、只保留最近的任务、`open-output` 打开的目录。
- 页面:解包相关元素和两个标签页的批量入口存在(只检查结构)。
- `POST /api/browse-directory` 的 `extract` 类型。
- **真实 `RePKG.exe`**(Windows 且 `vendor/RePKG.exe` 存在才运行):用手工拼的 PKGV0001 文件解包,断言文件内容、子目录和复制的 `project.json`;`ignore_exts` 过滤生效;损坏的 PKG 被判为失败而不是成功。
- `test_extract.py` 连续运行 8 次,每次都通过,没有发现不稳定的用例。

### 7.4 手工验证(真实环境)

用本机真实的壁纸库(只读)和临时数据目录,在浏览器里操作,没有改动壁纸库:

- 批量解包:筛选场景类型后进入批量模式,只有场景卡片有勾选框;跨搜索选择 2 个壁纸后「已选 2 个」,开始解包,两个壁纸状态变为「完成」,日志实时显示,输出目录下文件数正确,`project.json` 已复制。
- 不筛选类型时,当前页全是视频壁纸:全部变暗且没有勾选框。
- 详情弹窗:场景壁纸显示「解包」按钮,点击后弹出解包弹窗,选项取自上次保存的值,输出目录显示配置值。
- 取消:任务运行中打开详情再点「解包」,会提示并直接显示正在运行的任务;点「取消任务」后其余壁纸变为「已取消」,系统里没有残留的 `RePKG.exe` 进程。
- 配置弹窗:解包输出目录保存后写入 `repkg.output_dir`,解包弹窗里显示新值。
- 明亮和暗色主题下弹窗显示正常。
- 打包:`build.bat` 打出的 `dist\wpmanager.exe`,用临时 `APPDATA` 运行,通过接口解包一个真实壁纸成功(`RePKG.exe` 取自打包内的 `vendor`,输出写到 `%APPDATA%\wpmanager\extracted`);`wpmanager.exe --licenses` 能打印出 RePKG 的许可证部分。
- `static/js/app.js` 通过 `node --check`。

### 7.5 未验证

- 前端没有自动化测试,上面的手工验证只做了一轮,没有覆盖所有窗口尺寸和键盘操作(焦点、Esc 关闭等沿用已有的弹窗机制,没有单独验证)。
- 「浏览…」按钮对解包输出目录的系统选择框没有实际点开验证(后端只测了 `extract` 类型的返回)。
- 没有解包过大批量(几百个)壁纸,也没有测量大包的耗时;一次最多 500 个是接口上限,不是性能测试结论。
- 没有在另一台机器、不同杀毒软件环境下运行打包后的 exe。单文件 exe 会把 `RePKG.exe` 解压到临时目录再启动,可能被个别安全软件拦截。
- 个别壁纸的 `.tex` 格式可能转换失败(RePKG 自己的限制),这类情况会在日志里如实显示;本次抽样的几个壁纸都成功。
- 取消时可能在输出目录留下不完整的文件,实现不会自动清理。