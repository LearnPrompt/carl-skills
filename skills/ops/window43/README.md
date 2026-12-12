# ⌨️ Window43，一个快捷键把窗口摆回你的录屏尺寸

> 录屏、截图、做教程的时候，最烦的是每次都要手动拖窗口到同一个位置、同一个大小。Window43 把这件事压成一个快捷键。

**Window43** 是一个很小的 macOS 菜单栏外常驻工具（没有 Dock 图标、没有窗口）。你先把窗口摆成想要的样子，按一次「捕获」快捷键，它就记住这个位置和大小。之后在任何 App 里按 `Control + Option + 3`，当前窗口立刻回到那个尺寸。默认比例是 4:3，方便录 4:3 的教程视频。

| 快捷键 | 做什么 |
|---|---|
| `Control + Option + 3` | 把最前面的窗口吸附到参考位置和大小 |
| `Control + Option + Shift + 3` | 把最前面的窗口「捕获」为新的参考位置和大小 |

快捷键都能在配置文件里改。

---

## 它怎么适配你的屏幕

参考窗口不是写死的，是你自己捕获的：

1. 捕获时，Window43 记下窗口的位置、大小，以及它所在屏幕的分辨率（`referenceScreen`）。位置是相对那块屏幕左上角的。
2. 吸附时，如果当前屏幕和参考屏幕**分辨率一样**，窗口按原样放回，精确到点。
3. 如果是**别的屏幕**（比如接了外接显示器），就进入「适配模式」：保持参考窗口的宽高比，在可见区域（菜单栏下面、Dock 旁边）里尽量放大，贴左上角。
4. 还没捕获过参考？默认也是适配模式，比例 4:3。装上就能用。
5. 原生全屏的窗口不会被动。

---

## 安装

需要 macOS 13+ 和 Xcode 命令行工具（`xcode-select --install`，里面带 `swiftc`）。

```bash
git clone https://github.com/LearnPrompt/carl-skills.git
cd carl-skills/skills/ops/window43
bash scripts/install.sh --dry-run   # 先看会写什么，不改任何东西
bash scripts/install.sh             # 编译到 ~/Applications/Window43.app，装 LaunchAgent 并启动
```

也可以分两步：`bash scripts/build.sh [输出目录]` 只编译，不装自启动。

### 授权辅助功能（必须）

移动别的 App 的窗口需要「辅助功能」权限，系统不允许脚本代你点：

1. 打开 **系统设置 → 隐私与安全性 → 辅助功能**
2. 点 `+`，选 `~/Applications/Window43.app`，打开开关
3. 第一次按快捷键时系统也会弹提示，同样去这里勾上

> 重新编译会换掉 App 的签名，系统有时会要求重新授权：把旧的 Window43 从列表里删掉再加一次即可。

检查有没有授权：

```bash
~/Applications/Window43.app/Contents/MacOS/Window43 --check-trust
```

---

## 设置你自己的参考窗口

**方法一：快捷键（推荐）**

1. 把任意一个窗口拖成你想要的位置和大小（比如 4:3 录屏区）
2. 保持它在最前面，按 `Control + Option + Shift + 3`
3. 听到「啵」一声就保存好了，配置写在 `~/.config/window43/config.json`
4. 换个窗口按 `Control + Option + 3` 试试

**方法二：命令行**

```bash
# 3 秒内切到目标窗口，时间到后保存它的位置和大小
~/Applications/Window43.app/Contents/MacOS/Window43 --capture --delay 3
# 或者指定某个 App 的窗口
~/Applications/Window43.app/Contents/MacOS/Window43 --capture --app Safari
# 看当前生效的配置和屏幕信息
~/Applications/Window43.app/Contents/MacOS/Window43 --show
# 只吸附一次
~/Applications/Window43.app/Contents/MacOS/Window43 --apply --app Safari
```

> 从终端运行时，「辅助功能」权限算在终端 App 头上，需要给你用的终端也勾一下；用快捷键则不需要。

**方法三：手写配置**

复制 `config.example.json` 到 `~/.config/window43/config.json` 再改：

| 字段 | 意思 |
|---|---|
| `x`、`y` | 参考窗口左上角，相对所在屏幕左上角，单位是点 |
| `width`、`height` | 参考窗口的大小。没有 `referenceScreen` 时只用它们的比例 |
| `referenceScreen` | 参考屏幕的分辨率（点）。可以不写，不写就总是适配模式 |
| `hotkey` | 吸附快捷键。`keyCode` 是 macOS 虚拟键码，`20` 是数字 3，其余键码查 Carbon `kVK_ANSI_*` |
| `captureHotkey` | 捕获快捷键，设成 `null` 就关掉 |

改完配置，吸附动作下次按键就生效；**改快捷键本身要重启 Window43**：

```bash
launchctl kickstart -k gui/$(id -u)/com.learnprompt.window43
```

配置文件路径可用环境变量 `WINDOW43_CONFIG` 临时换掉，方便测试。

---

## 开机自启（LaunchAgent）

`scripts/install.sh` 会用 `launchagent/com.learnprompt.window43.plist.template` 生成 `~/Library/LaunchAgents/com.learnprompt.window43.plist`，把模板里的 `__APP_BINARY__` 和 `__LOG_PATH__` 换成你家目录下的真实路径。想手动装也行：

```bash
sed -e "s|__APP_BINARY__|$HOME/Applications/Window43.app/Contents/MacOS/Window43|" \
    -e "s|__LOG_PATH__|$HOME/Library/Logs/window43.log|" \
    launchagent/com.learnprompt.window43.plist.template \
    > ~/Library/LaunchAgents/com.learnprompt.window43.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.learnprompt.window43.plist
```

卸载自启动：`bash scripts/install.sh --uninstall`（App 和配置保留）。日志在 `~/Library/Logs/window43.log`。

---

## 常见问题

- **按了没反应**：先跑 `--check-trust`，多半是没授权辅助功能；其次看快捷键有没有被别的软件占用（日志里 `snapStatus` 不是 0 就是被占了）。
- **窗口大小差一点点**：有些 App 有最小尺寸或固定比例，Window43 会再试一次，仍不行就是 App 自己不让。
- **多个显示器**：窗口中心在哪块屏幕就按哪块屏幕算。
- **App 没有 Dock 图标**：这是有意的（`LSUIElement`）。想退出：`launchctl bootout gui/$(id -u)/com.learnprompt.window43`。

## 目录

```
window43/
├── SKILL.md                      给 Agent 读的安装与配置说明
├── README.md                     本文件
├── src/main.swift                全部源码，一个文件
├── assets/Info.plist             App 的 Info.plist
├── config.example.json           配置模板
├── launchagent/…plist.template   LaunchAgent 模板
└── scripts/build.sh, install.sh  编译、安装
```

---

## English summary

Window43 is a tiny background macOS tool: put a window where you want it (e.g. a 4:3 screen-recording area), press `Control+Option+Shift+3` to capture its frame as the reference, then press `Control+Option+3` in any app to snap the front window back to it. On a screen with the same resolution as the reference the rect is applied exactly; on any other screen it falls back to the same aspect ratio, fitted to the visible area. With no reference captured it simply fits 4:3.

Install: `bash scripts/install.sh` (needs Xcode Command Line Tools), then grant the app **Accessibility** access in System Settings → Privacy & Security. Config lives in `~/.config/window43/config.json`; see `config.example.json`. CLI: `--apply`, `--capture [--delay S] [--app NAME]`, `--show`, `--check-trust`.

License: MIT, same as the collection.
