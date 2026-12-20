[中文](./README.md) · [English](./README.en.md) · [日本語](./README.ja.md)

# video-script-aroll-broll

把代码动画、AI 工具教程和产品演示视频的策划、拍摄、剪辑交接统一到一份可执行脚本：强制五段顶部结构、A-roll / B-roll 露脸三色规则、逐镜参考图与 BGM/音效卡点、文末 100% 同步提词器口播稿，并附零依赖 Python 3 自动机检脚本。

## 快速安装

```bash
npx skills add LearnPrompt/carl-skills --skill video-script-aroll-broll -g
```

## 一步使用

安装后，直接把你的主题、已有录屏/成品素材和目标平台一次性发给 Agent，例如：

> 用 `video-script-aroll-broll` 为「4 招告别 AI 模板感」写一份完整视频脚本，覆盖小红书、抖音、视频号和 B 站，并跑自动格式检查确保 0 FAIL。

或者直接校验你手头已有的 Markdown 脚本：

```bash
python3 scripts/check_standard_script.py /绝对路径/你的脚本.md
```

运行内置回归自检：

```bash
python3 scripts/check_standard_script.py --self-test
```

## 自动检查覆盖的 6 项硬指标

| 编号 | 检查项 | 自动判定规则 |
|---|---|---|
| 1 | 五段顶部结构顺序 | 强制 `封面 → 文案 → 标题 → tag → 脚本`，缺失或顺序错误即报 `FAIL` |
| 2 | 平台标题字数上限 | 小红书主推 **≤20 字**；视频号短标题 **6–16 字** |
| 3 | 文案纯净度 | 严禁在「文案」节混入 `#tag` |
| 4 | 标准三列表格 | 固定三列 `字幕 ｜ 画面 ｜ 备注`（时间码统一写进备注，禁止加第 4 列） |
| 5 | A/B-roll 三色与音画卡点 | 检查全屏真人（标黄）、30% 小圆窗（标蓝）、纯 B-roll（无底色）及 BGM/音效标注 |
| 6 | 文末同步提词器稿 | 检查文末是否附纯净提词器口播稿，并核对与表格「字幕」列的文本同步度 |

## 目录结构

```text
video-script-aroll-broll/
├── SKILL.md                         # Agent 加载入口与执行规范
├── references/
│   └── template.md                  # 五段结构、露脸三色、BGM/音效词表与完整样例
├── scripts/
│   └── check_standard_script.py     # 零依赖 Python 3 自动格式检查器（含 --self-test）
├── README.md
├── README.en.md
└── README.ja.md
```

## 许可证

MIT License
