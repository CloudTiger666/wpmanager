# ATTRIBUTION

## 参考来源

本项目是一个**独立实现**的工具，**不是** fork，也**不是**对任何现有项目的二次开发或修改版。

在产品思路上，本项目参考了开源项目
[ecokayiza/Wallpaper_Manager](https://github.com/ecokayiza/Wallpaper_Manager)
（Wallpaper Engine Web Manager）所解决的问题和公开可见的功能形态，包括：
功能范围、HTTP 接口形态、界面布局思路。感谢原作者。

## 实现的独立性

- 本项目的代码依据 `SPEC.md` 编写。`SPEC.md` 描述的是参考项目**可观察的外部行为**，
  来源为其公开文档、配置示例和黑盒运行观察，不包含其源代码。
- 本仓库不包含参考项目的源代码、模板、样式、脚本或注释，也不包含其 git 历史。
- 接口路径、JSON 字段名、错误文案、配置键名、CSV 表头等由规格规定的外部契约与参考项目一致，
  这是兼容性的需要，不代表代码来源。
- 作者此前接触过参考项目的源代码，因此**不能**主张这是严格意义上的洁净室实现。
  为降低风险，已对新旧实现做过相似度比对，并重写了相似的部分。
  比对方法、结果和局限见 [VERIFICATION.md](VERIFICATION.md) 第 2、3 节。

## 参考项目的许可状态

核查时（2026-12-21），参考项目没有 `LICENSE` 文件，默认保留全部版权。
本文件不主张对参考项目的代码拥有任何权利，也不代表获得其授权。
如原作者后续提供许可证或授权，应据此更新本文件。

## 解包功能:RePKG

「解包」功能(把场景壁纸的 `scene.pkg` 解成文件、把 `.tex` 转成图片)由第三方工具
[RePKG](https://github.com/notscuffed/RePKG) 完成,作者 [NotScuffed](https://github.com/notscuffed)。感谢原作者。

- **版本与来源**:随本仓库分发的 `vendor/RePKG.exe` 是官方发布包 `RePKG.zip`
  ([v0.4.0-alpha](https://github.com/notscuffed/RePKG/releases/tag/v0.4.0-alpha))里的原始文件,
  SHA-256 为 `B5E0D603BAD5BE7C6605C31B96DDFB8BC2391658F777872A56F283AB2038ACF1`,与官方发布包逐字节一致。
- **使用方式**:只把它当作独立的外部命令行程序启动(`RePKG.exe extract …`),读取它的文本输出。
  本项目**不修改**它、**不反编译或逆向**它,也不包含、不链接、不移植它的任何源代码。
- **许可证**:RePKG 以 MIT 许可证发布(Copyright (c) 2019 notscuffed)。许可证全文放在
  `vendor/RePKG-LICENSE.txt`,也收录在 [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) 第三部分。
  RePKG 使用的第三方库(CommandLineParser、LZ4、Newtonsoft.Json、ImageSharp 和一段 DXT 解压代码)的声明
  原样放在 `vendor/RePKG-THIRD-PARTY-NOTICES.txt`,同样收录在 THIRD_PARTY_LICENSES.md 里。
  打包出的 exe 会带上这三个文件。
- **调用方式的参考**:`extract` 子命令各选项的含义,参考了 RePKG 官方的 `--help` 输出,
  以及作者 liu-yunhu 的 RePKG GUI 包装器 `RePKG_GUI_Python`(tkinter 界面,同样只是调用 `RePKG.exe`)
  对这些选项的使用方式。只参考了思路,**没有复制**它的代码:界面、任务管理和后端都是按本项目的结构重新编写的。
- **与 RePKG 作者的关系**:本项目与 RePKG 作者没有隶属或背书关系。
- **用途提醒**:解包得到的壁纸内容版权属于原作者,应仅用于个人学习、研究或备份自己已订阅的壁纸,
  未经授权不得用于商业用途或重新分发。

## 本项目的许可证

本项目自身的代码以 [MIT 许可证](LICENSE) 发布。该许可证只覆盖本仓库中由作者编写的内容。
