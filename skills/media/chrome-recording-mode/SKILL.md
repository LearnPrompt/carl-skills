---
name: chrome-recording-mode
description: 把当前网页放进无标签栏、无地址栏、无书签栏的独立 Chrome 录屏窗口，按显示器可用空间放到最大并校准为 4:3、3:4、16:9、9:16、1:1 或 3:2，支持点选隐藏网页左右侧栏。用于安装、更新或排查这款 Chrome 录屏比例扩展时。
license: MIT
metadata:
  version: "0.3.0"
---

# Chrome 录屏比例模式

本 Skill 内置了一个零上传、纯本地运行的 Chrome Manifest V3 扩展，源码位于 [extension/](extension/)，完整使用说明见 [README.md](README.md)。

## 帮用户安装或更新扩展

1. 扩展目录路径为 `<此Skill路径>/extension/`（里面包含 `manifest.json`、`background.js`、`content.js`）。
2. 如需方便用户在访达中直接选择，可将 `extension/` 复制到用户指定的常驻目录，或在终端运行 `open <此Skill路径>/extension`。
3. 引导用户在 Chrome 完成加载：
   - 地址栏打开 `chrome://extensions`；
   - 开启右上角「开发者模式」；
   - 点击「加载已解压的扩展程序」，选择 `extension` 文件夹；
   - 在浏览器右上角扩展菜单中固定「Chrome 录屏比例模式」。
4. 如用户此前加载过旧版：先退出正在使用的录屏窗口，替换目录文件后在 `chrome://extensions` 点击「重新加载」。

## 默认快捷键与操作

- `⌘⇧Y`（Windows：`Ctrl+Shift+Y`）：进入或退出录屏比例模式（默认 4:3，后续记住上次比例）。
- `⌘⇧U`（Windows：`Ctrl+Shift+U`）：显示或隐藏顶部控制条。
- 点击「点选隐藏区域」可临时隐藏网页左右侧栏，退出录屏模式后自动恢复，不会改动原网页文件。
- 快捷键若与其他扩展冲突，可在 `chrome://extensions/shortcuts` 中修改。

## 边界说明

- 仅处理普通 `http` / `https` 网页；Chrome 内部页面、扩展页及跨域 iframe 不支持点选隐藏。
- 本扩展只负责把网页可视区校准为干净的目标比例，不自行录屏或导出视频；需配合 Screen Studio、ScreenSage Pro 或系统区域录屏使用。
