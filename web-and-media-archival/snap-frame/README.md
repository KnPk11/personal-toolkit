# SnapFrame (v1.0)

A lightweight, zero-dependency Windows 11 **Per-Monitor DPI v2** click-through screenshot overlay inspired by CropperCapture—built for selectively archiving Discord, Telegram, and WhatsApp chats as `YYYY-MM-DD - 001.png` or `YYYY.MM.DD - 001.png`.

![SnapFrame overlay preview](preview.jpg)

## Building & Self-Testing
Requires only the built-in Windows .NET Framework 4.x compiler (`csc.exe`)—no external SDKs or packages needed.

```powershell
# Build SnapFrame.exe
powershell -ExecutionPolicy Bypass -File .\build.ps1

# Build, verify PerMonitorV2 manifest, and run all 21 automated self-tests
powershell -ExecutionPolicy Bypass -File .\build.ps1 -Test
```

*(Compiled `SnapFrame.exe` binaries and local `settings.ini` configs are excluded by the repository `.gitignore`.)*

## How to Run
Double-click the built `SnapFrame.exe`:

1. Drag the top bar (`:: SnapFrame`) to position the frame over your chat pane.
2. Drag any edge or corner of the cyan border to resize, pick a size preset from the `{W} x {H} ▾` dropdown, or click/hold **`-10` / `+10`** to adjust height (`Shift` for `50 px` steps).
3. Scroll the chat **directly through the translucent frame**—the interior is completely click-through.
4. Pick your **save folder**, choose **`YYYY-MM-DD`** or **`YYYY.MM.DD`**, and set the date prefix using `<` / `>` or by typing directly.
5. Press **`F9`** (global hotkey, works while your messenger stays focused) to capture and auto-save losslessly with automatic running numbers (`001`, `002`, ...).

## Shortcuts
| Shortcut | Action |
|---|---|
| `F9` (global) | Capture & auto-save (customizable in **Settings**) |
| `Shift+F9` (global) | Undo last capture (sends to Recycle Bin & restores Ghost Strip) |
| `Enter` (bar focused) | Capture & auto-save |
| `Ctrl+Z` (bar focused) | Undo last capture |
| `Arrow` keys (`Arrows: ON` mode) | Nudge frame by `1 px` per tap, accelerates smoothly when held (sticky until toggled OFF) |

## Features
- **Per-Monitor DPI v2 Awareness:** Embedded via `app.manifest` so captures grab crisp 1:1 physical pixels on scaled and multi-monitor Windows 11 setups, while the 3-row control bar rescales dynamically on `WM_DPICHANGED`.
- **Click-Through Translucent Tint:** Clearly marks capture bounds without blocking scrolling or clicking underneath. Click **Tint** to cycle `0% / 8% / 14% / 22%`, or adjust in **Settings**.
- **Clean, Zero-Focus-Steal Capture:** Briefly hides only the tint and ghost layers and flushes DWM twice before snapping so saved PNGs contain clean, uncontaminated pixels without pulling focus from your messenger.
- **Ghost Strip Alignment:** Displays a faint translucent strip of the bottom edge of your previous screenshot at the top of the frame so you can scroll to the exact right spot without duplicating or skipping messages.
- **Smart Archival Naming:** Supports both `YYYY-MM-DD` and `YYYY.MM.DD` via a persistent toggle button; scans the save folder to continue numbering for the active date and resets cleanly to `001` when switching dates.
- **Size Presets & Hold-to-Repeat Height Adjust:** Defaults to `750 × 1050` with presets (`750×1000`–`1050×1200` and width-only presets). Click or hold `-10` / `+10` to trim or extend height smoothly (`Shift` for `50 px` steps).
- **Sticky Arrow-Key Pixel Alignment:** Click **Arrows** to keep pixel-nudge mode ON across captures, date edits (temporarily paused while typing in the Date box), and restarts until you toggle it OFF.
- **Taskbar Minimize & Persistent Settings:** Properly minimizes/restores from the Windows taskbar and saves frame geometry, folder, hotkeys, date format, and preferences to a local `settings.ini` beside `SnapFrame.exe`.
