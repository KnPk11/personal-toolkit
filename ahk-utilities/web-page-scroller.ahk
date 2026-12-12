#Requires AutoHotkey v2.0
#SingleInstance Force
Persistent(true)
CoordMode("Mouse", "Screen")
CoordMode("ToolTip", "Screen")

; Web Page Scroller (v2.1 — AutoHotkey v2)
;
; Browser-agnostic auto-scroller and "Load more" auto-clicker for pre-loading
; long feeds, infinite-scroll pages, and chat histories before offline archival.
;
; Trigger via clickable GUI buttons OR global hotkeys:
;   F6         Wheel down          Shift+F6   Wheel up (chat history)
;   F7         Page Down           Shift+F7   Page Up
;   F8         Auto-click under pointer ("Load more" / "See more")
;   Esc        Stop (pressing/clicking the active mode again also stops)
;
; Closing the window hides it to the system tray; quit from the tray icon.

iniFile := A_ScriptDir "\page-scroller.ini"
state := {
    running: false,
    countingDown: false,
    countdownLeft: 0,
    mode: "",
    dir: 1,
    anchorX: 0,
    anchorY: 0,
    anchorArmed: false,
    targetWin: 0,
    lastExternalWin: 0,
    inTick: false
}

try {
    savedSpeed := Integer(IniRead(iniFile, "main", "speed", "5"))
} catch {
    savedSpeed := 5
}
if (savedSpeed < 1 || savedSpeed > 10)
    savedSpeed := 5

; Both checkboxes default to OFF so the window isn't stuck on top and mouse nudges don't kill scrolling
stopChecked := IniRead(iniFile, "main", "stopOnMouseMove", "0") = "1"
topChecked  := IniRead(iniFile, "main", "alwaysOnTop", "0") = "1"

g := Gui(topChecked ? "+AlwaysOnTop" : "", "Page Scroller")
g.SetFont("s9", "Segoe UI")

btnWheelDown := g.AddButton("xm w165 h30", "Wheel Down (F6)")
btnWheelUp   := g.AddButton("x+10 yp w165 h30", "Wheel Up (Shift+F6)")
btnPageDown  := g.AddButton("xm y+6 w165 h30", "Page Down (F7)")
btnPageUp    := g.AddButton("x+10 yp w165 h30", "Page Up (Shift+F7)")
btnClick     := g.AddButton("xm y+6 w165 h30", "Auto-Click (F8)")
btnStop      := g.AddButton("x+10 yp w165 h30", "Stop (Esc)")

g.AddText("xm y+12", "Speed")
speedSlider := g.AddSlider("x+8 yp-4 Range1-10 ToolTip w195", savedSpeed)
speedLabel  := g.AddText("x+8 yp+4 w95", "")

chkStopOnMove := g.AddCheckbox("xm y+8 " (stopChecked ? "Checked" : ""), "Stop when mouse moves")
chkOnTop      := g.AddCheckbox("x+18 yp " (topChecked ? "Checked" : ""), "Keep on top")

statusLabel := g.AddText("xm y+10 w340 h34", "Idle — click a button above or press F6–F8.")

btnWheelDown.OnEvent("Click", (*) => ToggleMode("wheel", 1, true))
btnWheelUp.OnEvent("Click",   (*) => ToggleMode("wheel", -1, true))
btnPageDown.OnEvent("Click",  (*) => ToggleMode("page", 1, true))
btnPageUp.OnEvent("Click",    (*) => ToggleMode("page", -1, true))
btnClick.OnEvent("Click",     (*) => ToggleMode("click", 1, true))
btnStop.OnEvent("Click",      (*) => StopMode("Stopped"))

speedSlider.OnEvent("Change", (*) => (UpdateSpeedDisplay(), SaveSettings()))
chkStopOnMove.OnEvent("Click", (*) => (state.anchorArmed := false, SaveSettings()))
chkOnTop.OnEvent("Click", (*) => (g.Opt(chkOnTop.Value ? "+AlwaysOnTop" : "-AlwaysOnTop"), SaveSettings()))
g.OnEvent("Close", (*) => g.Hide())
g.OnEvent("Escape", (*) => (state.running || state.countingDown) ? StopMode("Stopped") : g.Hide())
OnExit((*) => SaveSettings())

A_TrayMenu.Add()
A_TrayMenu.Add("Show", (*) => g.Show())
A_TrayMenu.Add("Stop", (*) => StopMode("Stopped"))
A_TrayMenu.Default := "Show"
A_IconTip := "Page Scroller"

; Track the most recent browser/app window so GUI button clicks know which window to scroll
TrackActiveWindow()
SetTimer(TrackActiveWindow, 250)

UpdateSpeedDisplay()
ShowMainWindow()

; Native RegisterHotKey bindings (no '$' low-level hook restriction)
F6::  ToggleMode("wheel", 1, false)
+F6:: ToggleMode("wheel", -1, false)
F7::  ToggleMode("page", 1, false)
+F7:: ToggleMode("page", -1, false)
F8::  ToggleMode("click", 1, false)

#HotIf (state.running || state.countingDown)
Esc:: StopMode("Stopped")
#HotIf

IsUsableWindow(hwnd) {
    if (!hwnd || hwnd = g.Hwnd)
        return false
    try {
        cls := WinGetClass(hwnd)
        if (cls = "Progman" || cls = "WorkerW" || cls = "Shell_TrayWnd" || cls = "Shell_SecondaryTrayWnd")
            return false
        if (WinGetMinMax(hwnd) = -1)
            return false
        if !(WinGetStyle(hwnd) & 0x10000000) ; WS_VISIBLE
            return false
        if (WinGetExStyle(hwnd) & 0x00000080) ; WS_EX_TOOLWINDOW
            return false
        return true
    } catch {
        return false
    }
}

TrackActiveWindow() {
    try {
        activeHwnd := WinExist("A")
        if IsUsableWindow(activeHwnd)
            state.lastExternalWin := activeHwnd
    }
}

ResolveTargetWindow(underMouseHwnd := 0) {
    if IsUsableWindow(underMouseHwnd)
        return underMouseHwnd
    if IsUsableWindow(state.lastExternalWin)
        return state.lastExternalWin
    for hwnd in WinGetList() {
        if IsUsableWindow(hwnd)
            return hwnd
    }
    return 0
}

ToggleMode(mode, dir, fromGui := false) {
    if ((state.running || state.countingDown) && state.mode = mode && state.dir = dir)
        StopMode("Stopped")
    else
        StartMode(mode, dir, fromGui)
}

StartMode(mode, dir, fromGui := false) {
    SetTimer(CountdownTick, 0)
    SetTimer(RunTick, 0)
    state.countingDown := false
    state.running := false

    MouseGetPos(&mx, &my, &underWin)

    ; Clicking "Auto-Click (F8)" inside the GUI gives 3 seconds to place the pointer over the target button
    if (mode = "click" && (fromGui || underWin = g.Hwnd)) {
        state.mode := "click"
        state.dir := 1
        state.countingDown := true
        state.countdownLeft := 3
        msg := "Move pointer onto target button... " state.countdownLeft "s"
        UpdateUiStatus(msg)
        ShowPopupHint(msg)
        SetTimer(CountdownTick, 1000)
        return
    }

    targetHwnd := ResolveTargetWindow(underWin != g.Hwnd ? underWin : 0)
    if (!targetHwnd && mode = "page") {
        UpdateUiStatus("Open or click a browser window first, then try again.")
        return
    }

    state.targetWin := targetHwnd
    state.mode := mode
    state.dir := dir
    state.running := true

    if (underWin != g.Hwnd) {
        state.anchorX := mx
        state.anchorY := my
        state.anchorArmed := true
    } else {
        state.anchorArmed := false
    }

    ; Focus the target browser window if Page Scroller currently holds focus
    if (targetHwnd && (fromGui || mode = "page" || WinActive(g.Hwnd))) {
        try {
            WinActivate(targetHwnd)
            WinWaitActive(targetHwnd, , 0.25)
        }
    }

    SetTimer(RunTick, GetDelayMs())
    RunTick()
    UpdateUiStatus()
    ShowPopupHint(BuildStatusText())
}

CountdownTick() {
    if !state.countingDown
        return
    state.countdownLeft -= 1
    if (state.countdownLeft > 0) {
        msg := "Move pointer onto target button... " state.countdownLeft "s"
        UpdateUiStatus(msg)
        ShowPopupHint(msg)
        return
    }

    SetTimer(CountdownTick, 0)
    state.countingDown := false

    MouseGetPos(&mx, &my, &underWin)
    if (underWin = g.Hwnd) {
        StopMode("Cancelled — pointer was still over Page Scroller.")
        return
    }

    state.targetWin := underWin
    state.anchorX := mx
    state.anchorY := my
    state.anchorArmed := true
    state.running := true
    SetTimer(RunTick, GetDelayMs())
    RunTick()
    UpdateUiStatus()
    ShowPopupHint(BuildStatusText())
}

StopMode(reason := "Stopped") {
    wasActive := state.running || state.countingDown
    state.running := false
    state.countingDown := false
    state.anchorArmed := false
    SetTimer(RunTick, 0)
    SetTimer(CountdownTick, 0)
    A_IconTip := "Page Scroller"
    if wasActive {
        UpdateUiStatus(reason)
        ShowPopupHint(reason)
    } else {
        UpdateUiStatus()
    }
}

RunTick() {
    if (!state.running || state.inTick)
        return
    state.inTick := true
    try {
        MouseGetPos(&mx, &my, &underWin)

        ; Arm stop-on-move once the pointer has left the Page Scroller window
        if (!state.anchorArmed && underWin != g.Hwnd) {
            state.anchorX := mx
            state.anchorY := my
            state.anchorArmed := true
        }

        limit := state.mode = "click" ? 40 : 200
        if (chkStopOnMove.Value && state.anchorArmed && (Abs(mx - state.anchorX) > limit || Abs(my - state.anchorY) > limit)) {
            StopMode("Stopped — mouse moved.")
            return
        }

        if (state.mode = "wheel") {
            notches := GetWheelNotches()
            if (underWin = g.Hwnd) {
                ; Pointer is still resting on the GUI button: scroll the activated target window via arrow keys
                if (state.targetWin && !WinActive(state.targetWin)) {
                    try {
                        WinActivate(state.targetWin)
                    }
                }
                arrowKey := state.dir > 0 ? "Down" : "Up"
                Send("{" arrowKey " " (notches * 3) "}")
            } else {
                wheelKey := state.dir > 0 ? "WheelDown" : "WheelUp"
                Send("{" wheelKey " " notches "}")
            }
        } else if (state.mode = "page") {
            if (state.targetWin && WinActive(g.Hwnd)) {
                try {
                    WinActivate(state.targetWin)
                }
            }
            Send(state.dir > 0 ? "{PgDn}" : "{PgUp}")
        } else {
            if (underWin = g.Hwnd) {
                StopMode("Stopped — pointer moved over Page Scroller.")
                return
            }
            Click()
        }
    } finally {
        state.inTick := false
    }
}

GetSpeedLevel() {
    lvl := Round(speedSlider.Value)
    if (lvl < 1)
        return 1
    if (lvl > 10)
        return 10
    return lvl
}

; Milliseconds between actions. Speed 1 matches the v1.0 wheel / Page Down loop.
GetDelayMs() {
    lvl := GetSpeedLevel()
    if (state.mode = "page")
        return 460 - (lvl - 1) * 40
    if (state.mode = "click")
        return 520 - (lvl - 1) * 40
    return 170 - (lvl - 1) * 16
}

GetWheelNotches() {
    lvl := GetSpeedLevel()
    if (lvl >= 9)
        return 3
    if (lvl >= 7)
        return 2
    return 1
}

UpdateSpeedDisplay() {
    names := ["old pace", "old pace", "steady", "steady", "quicker", "quicker", "fast", "fast", "max", "max"]
    lvl := GetSpeedLevel()
    speedLabel.Text := lvl " · " names[lvl]
    if state.running {
        SetTimer(RunTick, GetDelayMs())
        UpdateUiStatus()
    }
}

BuildStatusText() {
    if !state.running
        return "Idle — click a button above or press F6–F8."
    every := "every " GetDelayMs() " ms"
    if (state.mode = "wheel") {
        way := state.dir > 0 ? "Wheel down" : "Wheel up"
        notches := GetWheelNotches()
        extra := notches > 1 ? " · " notches " notches" : ""
        return way " · " every extra
    }
    if (state.mode = "page")
        return (state.dir > 0 ? "Page Down" : "Page Up") " · " every
    return "Auto-clicking under pointer · " every
}

UpdateUiStatus(customText := "") {
    txt := customText != "" ? customText : BuildStatusText()
    statusLabel.Text := txt
    g.Title := (state.running || state.countingDown) ? "Page Scroller — Active" : "Page Scroller"
    A_IconTip := state.running ? txt : "Page Scroller"
}

ShowPopupHint(msg) {
    ToolTip(msg, 24, 24)
    SetTimer(ClearPopupHint, -1500)
}

ClearPopupHint() {
    ToolTip()
}

SaveSettings() {
    IniWrite(GetSpeedLevel(), iniFile, "main", "speed")
    IniWrite(chkStopOnMove.Value ? "1" : "0", iniFile, "main", "stopOnMouseMove")
    IniWrite(chkOnTop.Value ? "1" : "0", iniFile, "main", "alwaysOnTop")
    try {
        WinGetPos(&wx, &wy, &ww, &wh, g.Hwnd)
        if (wx > -10000 && wy > -10000) {
            IniWrite(wx, iniFile, "main", "x")
            IniWrite(wy, iniFile, "main", "y")
        }
    }
}

ShowMainWindow() {
    wx := IniRead(iniFile, "main", "x", "")
    wy := IniRead(iniFile, "main", "y", "")
    if (wx != "" && wy != "")
        g.Show("x" wx " y" wy)
    else
        g.Show()
}
