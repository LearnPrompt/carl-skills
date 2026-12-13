---
name: wechat-layout
description: 将本地 Markdown 或飞书文章转为干净的微信公众号排版。自动清理语音录入多余空格、转换外链防检测、支持多列并排图、竖屏长图滚动卡与提示词滚动卡，生成可离线打开并一键复制到微信编辑器的本地网页，并按正文顺序编号整理手动上传素材。
license: MIT
metadata:
  version: "1.0.0"
---

# 公众号本地排版

把本地 Markdown 或飞书导出的文章，转成干净、可直接一键复制进微信公众平台的离线预览网页和有序素材包。不依赖第三方会员、不配置图床、不自动上传或发布到公众号，所有文件全部留在本地。

## 核心版式特点

样式文件见 [assets/style.css](assets/style.css)：

- **纯黑正文**：16px、2 倍行高、段落上下 16px、左右 8px、首行不缩进、两端对齐；首段采用紧凑顶距（`margin: 0 8px 16px; line-height: 1em`），打开即见第一行。
- **统一黑底白字标题**：`h1`–`h6` 统一为 17px 黑底白字圆角标签，避免多级字号造成阅读干扰。
- **提示词滚动卡片**：Markdown 写为 `> [!tip] 提示词标题`，保留全部原始换行和空行（含代码块提示词），超过 10 行才出现纵向滚动。
- **竖屏长图滚动卡片**：宽高比严格小于 9:17 的长图可在图片外包 `<section class="wl-long-image">`（标签与图片间留空行），自动加「↕️ 滑动查看长图」与固定高度滚动视窗，保留整张原图和比例。
- **多列并排图**：使用 `<section class="wl-columns">` 和 `<section class="wl-column">` 排等宽列，保留原比例。
- **语音录入空格清理**：自动清理中文与英文/数字之间、模型版本与数字单位之间误断开的多余空格，保留正常英文词间空格、代码、文件名和媒体占位。
- **外链防检测**：自动去掉非 `mp.weixin.qq.com` 外部链接的 `https://`，把域名中的 `.` 换成中文「点」（例如 `github点com/owner/repo`），不修改原文文件。
- **可选文末署名**：默认不追加个人署名；需要时在命令行传 `--author "你的名字"`（可选 `--footer-badge /路径/徽章.jpg`），或在文章开头 YAML 里写 `作者: 你的名字` 与 `显示结尾: true`。

## 图片体积与手动素材规则

- 单张正文图片超过 5 MB 时先尝试无损优化，绝不覆盖原图；无法无损达标时保留原图并记录报告。
- 剪贴板富文本 HTML（含 Base64 内嵌图）超过 **10 MB** 时，网页自动切换出「复制正文（图片占位）」主按钮，并把全部正文原图按顺序复制到 `~/Downloads/公众号手动上传素材/` 方便逐张插入。
- 正文里的视频/音频使用 `【视频 01｜原名.mp4】` / `【音频 01｜原名.mp3】` 统一连续编号占位；导出时自动生成 `手动上传素材/`、`上传素材清单.json` 和 `上传顺序.csv`。
- 飞书多图拼图回写与交付规范见 [references/feishu-montage-workflow.md](references/feishu-montage-workflow.md)。

## 运行命令

依赖 Python 包：`markdown`、`beautifulsoup4`、`PyYAML`、`Pillow`（见 [requirements.txt](requirements.txt)）。

```bash
python3 scripts/render.py \
  --note /绝对路径/文章.md \
  --media /绝对路径/media.json \
  --out /绝对路径/输出目录 \
  --source-id my-article-01
```

需要文末作者署名模块时加上 `--author "你的名字"`（可选 `--footer-badge /绝对路径/badge.jpg`）。

无音视频素材时，`media.json` 写 `[]` 即可；有音视频时按正文顺序排列：

```json
[
  {"index": 1, "kind": "video", "path": "/本地原素材/demo.mp4", "original_name": "demo.mp4"},
  {"index": 2, "kind": "video", "path": "/本地原素材/clip.mp4", "original_name": "clip.mp4", "gif_path": "/已验收/clip.gif", "gif_approved": true}
]
```

## 输出产物

输出目录会生成：
- `预览与复制.html`：浏览器打开即可预览、一键复制标题/正文、逐个预览和下载音视频素材；
- `公众号富文本.html`：纯正文富文本备份；
- `手动上传素材/`、`上传素材清单.json`、`上传顺序.csv`、`验收.json`、`空格清理记录.json`。

## 交付前核对

1. 用浏览器打开 `预览与复制.html`，确认首屏、提示词卡、长图滚动卡与图片均正常显示。
2. 点击复制按钮，先粘贴到微信公众平台草稿箱，确认图片、长图滚动和排版效果，再按顺序手动插入视频/音频。
