<h1 align="center">My Doh Dictionary</h1>

---

<p align="center">
  <a href="README.md">简体中文</a> | <b>English</b>
</p>

<p align="center">
  <a href="#"><img src="https://img.shields.io/badge/Platform-Windows%2010%20%7C%2011-0078D6?style=flat-square&labelColor=555555" alt="Platform"></a>
  <a href="#"><img src="https://img.shields.io/badge/Architecture-x86--64-0078D6?style=flat-square&labelColor=555555" alt="Architecture"></a>
  <a href="#"><img src="https://img.shields.io/badge/GUI-tkinter-8957e5?style=flat-square&labelColor=555555" alt="GUI"></a>
  <a href="#"><img src="https://img.shields.io/badge/Runtime-Python%203%20stdlib-8957e5?style=flat-square&labelColor=555555" alt="Runtime"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0-2da44e?style=flat-square&labelColor=555555" alt="License"></a>
</p>

<p align="center">
  <img src="preview_light.png" width="680" alt="My Doh Dictionary light theme">
</p>

## Overview

**My Doh Dictionary** is a compact DNS / DoH utility for Windows: a single native window in a Material 3 style (rounded cards, pill buttons, custom dropdowns, dark / light themes), with no browser, no local service and no system title bar. Closing the window exits the app.

It configures primary and secondary DNS servers along with their DNS-over-HTTPS settings for both IPv4 and IPv6 in one go — encrypted primary + plaintext backup (or the reverse) can be set independently.

## Features

- **Status overview**: shows the active IPv4 / IPv6 DNS servers and DoH state (`[DoH✓]` enabled, `[明文]` plaintext), read straight from the registry under `DohInterfaceSettings\Doh\<IP>` / `Doh6\<IP>`.
- **IPv4 / IPv6 cards**: four dropdowns per family (`DNS primary / DNS backup / DoH primary / DoH backup`) and an independent "Restore automatic" button that resets only that protocol family.
- **Independent primary / backup switches**: separate switches for primary and backup DoH, and for primary and backup plaintext fallback. Any combination works, and toggling writes to the system immediately.
- **Custom dropdowns**: two-line items (IP or DoH host + region · provider), live latency on the right colored by speed, a 400px wide popup with a draggable capsule scrollbar, wheel / arrow-key / Enter / Esc support, and ellipsis for overly long values.
- **Latency probing**: all built-in DNS servers are probed concurrently on startup (DNS query over port 53), IPv4 and IPv6 pooled separately and sorted by latency.
- **Action bar**: Apply (writes DNS, both DoH slots and switch states), Probe all, Flush cache, and a gear button for Settings.
- **Settings window**: four-page sidebar navigation (General / DNS / DoH / About). DNS entries are listed per individual IP with comma-separated batch import and per-entry removal; DoH is decoupled from DNS, accepts domain-based templates only, and supports add / remove / restore defaults. The About page shows the version, creation date, and a clickable GitHub icon with hover motion that opens the project page.
- **Themes and languages**: Simplified Chinese, Traditional Chinese, English, Japanese and Korean built in, plus custom language-pack JSON import. System UI fonts switch per language (Microsoft YaHei UI / Microsoft JhengHei UI / Yu Gothic UI / Malgun Gothic / Segoe UI).
- **Anti-aliased edges**: rounded corners are rasterized with the system GDI+ renderer (cached); Win11 uses native DWM rounded window corners; switches are drawn as a single composed bitmap so no corner artifacts appear.
- **Smooth motion**: switch thumbs glide (~170ms) while track and thumb colors cross-fade, and the thumb grows slightly on hover; pill buttons, "Restore automatic", title-bar icons and settings nav fade on hover, and buttons shrink slightly when pressed; dropdown fields fade on hover/open. All motion uses lightweight `after`-based tweens (~60fps) that stop automatically when idle, with no impact on click latency.
- **Responsive**: all write operations run on background threads, combining DNS + DoH writes + state read-back into a single PowerShell call. Switch clicks are debounced and coalesced (rapid toggles collapse into the latest intent, and toggles made during an in-flight write are queued instead of being dropped or reverted). Startup always reflects the current system DNS / DoH; afterwards, background state refreshes and switch write-backs never overwrite unsaved DNS / DoH dropdown choices — only a successful Apply or Reset syncs them to the system state. Settings pages are built once and cached; long lists fill in batches.
- **Clear feedback**: the window opens centered in the screen work area (excluding the taskbar); clicking Apply while another write is in flight queues it and runs it automatically once idle, instead of silently dropping the click. On success the Apply button gives a brief green pulse and a Windows notification appears (WinRT Toast, falling back to a classic balloon if needed).
- **Single-file release**: packaged with PyInstaller into one ~9.4 MB exe with an embedded `requireAdministrator` manifest, plus a single-instance guard that brings the existing window to front.

## Screenshots

| Dark theme | Light theme |
| :---: | :---: |
| ![Dark theme](preview.png) | ![Light theme](preview_light.png) |
| **Dropdown popup** | **Settings window** |
| ![Dropdown popup](preview_dropdown.png) | ![Settings window](preview_settings.png) |

## Running

- Requirements: **Windows 10 / 11 (x86-64)**. The tool relies on the registry, PowerShell and `gdiplus.dll`; macOS and Linux are not supported.
- Download `MyDohDictionary.exe` from the releases page and run it. Windows shows a single UAC prompt, after which the app starts elevated.
- Run from source:

```bash
python main.py
```

There is no manifest elevation in source mode; write actions ask to restart as administrator (then apply again). Flushing the cache does not need admin rights.

The app creates a `data\` folder next to the exe (or `main.py`) for all writable data — nothing is written to temp folders on C:.

```
data\
├── launch.log     # startup trace (troubleshooting)
├── crash.log      # tracebacks (created on error only)
├── config.json    # language / theme preferences
├── library.json   # user-added / hidden DNS and DoH entries
└── langs\         # imported custom language packs
```

> Packaging uses `--runtime-tmpdir data`, so PyInstaller's extraction cache also lives under `data\` and is cleaned up on normal exit.

## Built-in DNS / DoH library

Compiled from publicly available provider addresses: **22 providers**, **54 IPv4 addresses** (including DNSPod `1.12.12.12`), **22 IPv6 addresses** (76 IPs in total, each listed as its own entry and removable / restorable in Settings), and **19 domain-based DoH endpoints**. Regions use two-letter codes (US / CN / TW / DE / RU / KR / JP / HK / MO / FR). Only domain-based DoH templates (e.g. `https://dns.alidns.com/dns-query`) are included.

Registry locations used:

```
HKLM\SYSTEM\CurrentControlSet\Services\Dnscache\InterfaceSpecificParameters\<GUID>\
  DohInterfaceSettings\
    Doh\<IPv4>\{ DohTemplate (REG_SZ), DohFlags (REG_QWORD) }
    Doh6\<IPv6>\{ DohTemplate (REG_SZ), DohFlags (REG_QWORD) }
```

`DohFlags` bits: `0x2` enable template, `0x4` allow plaintext fallback, `0x1` auto template; higher bits are preserved.

## Project structure

```
my-doh-dictionary/
├── main.py          # entry: tcl/tk bootstrap, startup trace, crash handler, single instance
├── paths.py         # path / version / data-dir helpers (all point to data/ next to the exe)
├── ui.py            # main window: title bar, status card, IPv4/IPv6 cards, actions and events
├── dropdown.py      # custom RoundedSelect, rounded popup, capsule scrollbar
├── widgets.py       # RoundedCard / RoundedHeader / PillButton / PillSwitch / GitHubLink / ScrollArea
├── settings_ui.py   # settings window: sidebar (General / DNS / DoH / About with version, date and GitHub link)
├── store.py         # DNS / DoH store (built-in + custom + hidden, persisted to library.json)
├── theme.py         # Material 3 palettes, GDI+ rounded bitmaps, vector GitHub mark renderer, DWM window corners, set_owner
├── fonts.py         # per-language system UI font selection
├── core.py          # system layer: PowerShell bridge, DNS/DoH probing, ping pool, registry writes
├── notify.py        # Windows notifications (WinRT Toast with classic balloon fallback)
├── dns_lib.py       # built-in DNS / DoH library
├── langs/           # language packs (one JSON per language, _name is the display name)
│   ├── zh-CN.json
│   ├── zh-TW.json
│   ├── en.json
│   ├── ja.json
│   └── ko.json
├── icon.ico         # icon (exe / window / taskbar)
├── icon.png         # PNG icon (title bar and About page)
├── build.bat        # one-click build
├── preview*.png     # README screenshots
├── LICENSE          # GPL-3.0
└── README.md
```

Language packs are fully self-contained: copy `en.json`, translate it, set `_name`, and you have a new language — or import it as JSON from Settings.

## Building

Requires Python 3 (with tkinter) and PyInstaller. Pillow and other third-party runtime dependencies are not needed.

Run `build.bat`, or execute from the repo root:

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

The output is `dist\MyDohDictionary.exe` (~9.4 MB); `build.bat` also copies it to the parent folder. To avoid the UAC prompt on every launch, remove `--uac-admin` and rebuild.

**How the size was reduced to 9.4 MB**

1. Dropped Pillow: rounded corners now use the system `gdiplus.dll` renderer, with pixels encoded to an in-memory PNG via `zlib` and shown through Tk 8.6 `PhotoImage`. This removes `PIL.*` and the `urllib / http / email / ssl / libcrypto` dependency chain.
2. Replaced `ThreadPoolExecutor` with plain `threading` threads, avoiding the `multiprocessing → xmlrpc → urllib → http → email` chain.
3. Excluded unused stdlib modules and dropped the redundant `--collect-all tkinter` flag.

> If a future feature needs `hashlib` / `urllib` or another excluded module, remove the matching `--exclude-module` flag from `build.bat`.

## Notes

- This tool modifies system network settings (DNS server addresses and DoH registry keys). Make sure you understand what it does before using it.
- Built-in DNS / DoH entries come from publicly available provider information and may change over time; edit them in Settings as needed.
- This project is not affiliated with any DNS provider; all names and trademarks belong to their respective owners.

## License

Released under the [GNU General Public License v3.0](LICENSE). You are free to use, modify and distribute it; derivative works must also be open-sourced under GPL-3.0.
