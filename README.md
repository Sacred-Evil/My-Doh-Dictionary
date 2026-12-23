<h1 align="center">My Doh Dictionary</h1>

---

<p align="center">
  <b>简体中文</b> | <a href="README.en.md">English</a>
</p>

<p align="center">
  <a href="#"><img src="https://img.shields.io/badge/Platform-Windows%2010%20%7C%2011-0078D6?style=flat-square&labelColor=555555" alt="Platform"></a>
  <a href="#"><img src="https://img.shields.io/badge/Architecture-x86--64-0078D6?style=flat-square&labelColor=555555" alt="Architecture"></a>
  <a href="#"><img src="https://img.shields.io/badge/GUI-tkinter-8957e5?style=flat-square&labelColor=555555" alt="GUI"></a>
  <a href="#"><img src="https://img.shields.io/badge/Runtime-Python%203%20stdlib-8957e5?style=flat-square&labelColor=555555" alt="Runtime"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0-2da44e?style=flat-square&labelColor=555555" alt="License"></a>
</p>

<p align="center">
  <img src="preview.png" width="680" alt="My Doh Dictionary 深色主界面">
</p>

## 简介

**My Doh Dictionary** 是一个紧凑的 Windows DNS / DoH 小工具：单个原生窗口，Material 3 风格（圆角卡片、胶囊按钮、自绘下拉、明暗主题），无浏览器、无本地服务、无系统标题栏，关闭窗口即退出。

用它可以在几秒内把 IPv4 / IPv6 的主用、备用 DNS 与对应的加密 DoH 一次性配好——主用走加密、备用走明文也可以分别设置。

## 功能特性

- **状态总览**：状态条常驻显示系统当前生效的 IPv4 / IPv6 DNS 与 DoH 状态（`[DoH✓]` 已启用、`[明文]` 未启用），数据直接读自注册表 `DohInterfaceSettings\Doh\<IP>` / `Doh6\<IP>`。
- **IPv4 / IPv6 双列卡片**：每列四行下拉 `DNS 主 / DNS 备 / DoH 主 / DoH 备`，标题栏各有独立的「恢复自动」按钮，只重置所属协议族。
- **主 / 备各自独立的 DoH 与回退开关**：`DoH 主`、`DoH 备` 各一枚开关，`明文回退 主`、`明文回退 备` 各一枚开关，主加密 + 备明文可任意组合；点击即时写入系统（对应槽位未设 DNS 时会提示）。
- **自绘下拉**：每项两行（IP 或 DoH 域名 + `地区 · 名称`），右侧显示实测延迟并按快慢着色；弹层宽 400px，带胶囊滚动条，支持拖动 / 滚轮 / 方向键 / Enter / Esc；选项过长时触发框自动省略，不压到箭头。
- **延迟测速与自动排序**：启动即并发 ping 全部内置 DNS（53 端口 DNS 查询），IPv4 / IPv6 分开成池、各自按延迟升序排列。
- **操作行**：`应用`（写入 DNS + 主备 DoH + 开关状态）、`测速全部`、`刷新缓存`，右下角齿轮打开设置。
- **设置窗口**：左侧四项导航（通用 / DNS 管理 / DoH 管理 / 关于）。DNS 按单个 IP 独立成条，支持逗号批量添加、单条移除；DoH 与 DNS 解耦，只接受域名型模板，支持添加 / 移除 / 恢复默认。「关于」页显示版本号、创建日期，以及可点击的 GitHub 图标（指向项目主页，带悬停动效）。
- **明暗主题与多语言**：内置简体中文、繁體中文、English、日本語、한국어，支持导入自定义语言包 JSON；字体按语言自动切换（Microsoft YaHei UI / Microsoft JhengHei UI / Yu Gothic UI / Malgun Gothic / Segoe UI）。
- **抗锯齿边缘**：卡片、按钮、开关、弹层的圆角由系统自带 GDI+ 抗锯齿光栅化（带缓存），窗口外轮廓在 Win11 上使用 DWM 原生圆角；开关轨道与滑块合成在同一张位图里，不露白角。
- **轻盈动效**：开关滑块平滑滑动（约 170ms，轨道与滑块颜色同步渐变，悬停时滑块轻微放大）；药丸按钮、`恢复自动`、标题栏图标与设置导航悬停时颜色平滑过渡，按下时轻微收缩回弹；下拉框悬停/展开底色淡入。全部基于 `after` 的轻量补间（60fps），静止后自动停止，不占 CPU，且不影响点击响应速度。
- **轻量流畅**：`应用`、开关、`恢复自动`、`刷新缓存` 全部在后台线程执行，并把「写 DNS + 写多个 DoH + 回读状态」合并成一次 PowerShell 调用；开关点击做了防抖合并（连点多个开关只写最新意图，写入期间再点会排队合并，不会被旧结果回弹），界面即时响应不丢点击；首次启动始终准确显示系统当前 DNS / DoH，此后后台状态刷新与开关写入回读不会覆盖尚未点「应用」的 DNS / DoH 下拉选择，只有真正落盘后才同步到系统状态；设置页首次构建后缓存，长列表按批填充。
- **及时反馈**：窗口启动即居中于屏幕工作区（自动排除任务栏）；点击「应用」时若后台仍有写入，会自动排队并在完成后补执行，不再静默丢点击；应用成功后「应用」按钮泛起成功色脉冲，并弹出 Windows 通知栏提示（WinRT Toast，异常时回退经典气泡）。
- **单文件发布**：PyInstaller 打包为单个 exe（约 9.4MB），内嵌 `requireAdministrator` 清单，启动即管理员；自带单实例保护，再次双击只会把已有窗口唤到前台。

## 界面预览

| 深色主题 | 浅色主题 |
| :---: | :---: |
| ![深色主题](preview.png) | ![浅色主题](preview_light.png) |
| **自绘下拉弹层** | **设置窗口** |
| ![下拉弹层](preview_dropdown.png) | ![设置窗口](preview_settings.png) |

## 运行

- 系统要求：**Windows 10 / 11（x86-64）**。程序依赖注册表、PowerShell 与 `gdiplus.dll`，不支持 macOS / Linux。
- 从发布页下载 `MyDohDictionary.exe` 双击即可；会先弹出一次 UAC 确认，确认后直接以管理员身份启动。读状态、测速本身不需要管理员权限，写入 DNS / DoH 时才需要。
- 从源码运行：

```bash
python main.py
```

源码模式没有清单提权，点「应用 / 恢复自动 / 开关」等写操作时会提示以管理员身份重启，重启后再点一次即可；「刷新缓存」不需要管理员。

程序会在 **exe（或 `main.py`）同目录**创建 `data\` 保存运行数据，不往 C 盘临时目录写任何东西：

```
data\
├── launch.log     # 启动轨迹（排障用）
├── crash.log      # 异常堆栈（仅出错时生成）
├── config.json    # 语言 / 主题偏好
├── library.json   # 用户添加 / 隐藏的 DNS 与 DoH 条目
└── langs\         # 用户导入的自定义语言包
```

> 打包时使用了 `--runtime-tmpdir data`，PyInstaller 的临时解包目录也会落在 `data\`，正常退出时自动清理。

## 内置 DNS / DoH 库

整理自各服务商公开的 DNS 服务地址，共 **22 家服务商**：**54 个 IPv4**（含腾讯 DNSPod `1.12.12.12`）、**22 个 IPv6**（共 76 个 IP，按 IP 独立成条，均可在设置里移除或恢复默认）、**19 个域名型 DoH 端点**。归属地用地区缩写表示（US / CN / TW / DE / RU / KR / JP / HK / MO / FR）。DoH 列表只保留域名型模板（如 `https://dns.alidns.com/dns-query`），不混入裸 IP 模板。

程序实际读写的注册表位置：

```
HKLM\SYSTEM\CurrentControlSet\Services\Dnscache\InterfaceSpecificParameters\<GUID>\
  DohInterfaceSettings\
    Doh\<IPv4>\{ DohTemplate (REG_SZ), DohFlags (REG_QWORD) }
    Doh6\<IPv6>\{ DohTemplate (REG_SZ), DohFlags (REG_QWORD) }
```

`DohFlags` 位含义：`0x2` 启用模板，`0x4` 允许明文回退，`0x1` 自动模板，高位原样保留。

## 源码结构

```
my-doh-dictionary/
├── main.py          # 入口：tcl/tk 引导、启动轨迹、全局异常捕获、单实例
├── paths.py         # 路径 / 版本 / 数据目录管理（统一指向同目录 data/）
├── ui.py            # 主窗口：标题栏、状态卡、双列卡片、操作与事件
├── dropdown.py      # 自绘下拉 RoundedSelect + 圆角弹层 + 胶囊滚动条
├── widgets.py       # RoundedCard / RoundedHeader / PillButton / PillSwitch / GitHubLink / ScrollArea
├── settings_ui.py   # 设置窗口：侧边导航（通用 / DNS 管理 / DoH 管理 / 关于，含版本日期与 GitHub 入口）
├── store.py         # DNS / DoH 数据仓库（内置 + 自定义 + 隐藏，持久化 library.json）
├── theme.py         # Material 3 配色、GDI+ 抗锯齿圆角位图、GitHub 矢量图标渲染、Win11 DWM 窗口圆角、set_owner
├── fonts.py         # 按界面语言切换系统 UI 字体族
├── core.py          # 系统层：PowerShell 桥接、DNS/DoH 探测、测速、注册表写入
├── notify.py        # Windows 通知栏提示（WinRT Toast + 经典气泡回退）
├── dns_lib.py       # 内置 DNS / DoH 库
├── langs/           # 语言包（每种语言一个 JSON，_name 为显示名）
│   ├── zh-CN.json
│   ├── zh-TW.json
│   ├── en.json
│   ├── ja.json
│   └── ko.json
├── icon.ico         # 图标（exe / 窗口 / 任务栏）
├── icon.png         # 图标 PNG（标题栏与关于页）
├── build.bat        # 一键打包
├── preview*.png     # README 预览图
├── LICENSE          # GPL-3.0
└── README.md
```

语言包完全独立：要加语言，复制 `en.json` 改名翻译并补上 `_name` 即可，或在设置里导入 JSON。

## 重新打包

依赖：Python 3（带 tkinter）与 PyInstaller，不需要 Pillow 或其他第三方运行时。

双击 `build.bat`，或在本目录执行：

```bat
python -m PyInstaller --noconfirm --clean --onefile --noconsole ^
  --uac-admin ^
  --runtime-tmpdir data ^
  --icon icon.ico ^
  --add-data "langs;langs" ^
  --add-data "icon.ico;." ^
  --add-data "icon.png;." ^
  --exclude-module PIL --exclude-module hashlib --exclude-module _hashlib ^
  --exclude-module importlib.metadata --exclude-module email --exclude-module urllib ^
  --name "MyDohDictionary" main.py
```

产物在 `dist\MyDohDictionary.exe`（约 9.4MB），`build.bat` 会顺带复制一份到上级目录。不想每次启动都过 UAC，去掉 `--uac-admin` 重新打包即可恢复普通权限启动。

**体积是怎么减到 9.4MB 的**

1. 去掉 Pillow：抗锯齿圆角改调系统自带的 `gdiplus.dll`，像素用 `zlib` 写成内存 PNG 交给 Tk 8.6 的 `PhotoImage`，不再带入 `PIL.*` 及 `urllib/http/email/ssl/libcrypto` 依赖链。
2. 测速池改用普通 `threading` 线程，避免 `ThreadPoolExecutor` 把 `multiprocessing → xmlrpc → urllib → http → email` 整条链编进包里。
3. 用 `--exclude-module` 排除用不到的模块，并去掉多余的 `--collect-all tkinter`。

> 若以后新增功能用到了 `hashlib` / `urllib` 等被排除的模块，记得从 `build.bat` 里删掉对应排除项。

## 说明

- 本工具会修改系统网络设置（写入 DNS 服务器地址与 DoH 注册表项），请确认你了解其作用后再使用。
- 界面里的 DNS / DoH 列表来自各服务商公开信息，可能随服务商调整而变化；可在设置中自行增删。
- 本项目与任何 DNS 服务商均无关联，相关名称与商标归各自所有者所有。

## 许可证

本项目以 [GNU General Public License v3.0](LICENSE) 发布。你可以自由使用、修改与分发，但基于本项目的衍生作品同样需要以 GPL-3.0 开源。
