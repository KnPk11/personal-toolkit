#Requires AutoHotkey v2.0
#SingleInstance Force
Persistent(true)
CoordMode("Mouse", "Screen")
CoordMode("ToolTip", "Screen")

; Web Page Scroller (v2.0 — AutoHotkey v2)
;
; Works in any browser, because it sends ordinary scroll and click input to
; whatever window is under the pointer. Double-click this file. Point the
; mouse at the feed. Then:
;
;   F6         wheel down          Shift+F6   wheel up (chat history)
;   F7         Page Down           Shift+F7   Page Up
;   F8         click under the pointer, again and again (Load more, See more)
;   Esc        stop
;   same key   stop that action
;
; F7 reaches whatever is focused, so click the page first and leave the caret
; out of a comment box. F6 and F8 use the pointer, which is the reliable one
; for a column that scrolls inside the page. Speed 1 is about the v1.0 script.
; Speed 10 is as fast as this approach can go.
;
; Closing the window leaves the hotkeys running. Quit from the tray icon.
; Needs AutoHotkey v2: https://www.autohotkey.com/

iniFile := A_ScriptDir "\page-scroller.ini"
state := {running: false, mode: "", dir: 1, anchorX: 0, anchorY: 0, inTick: false}

savedSpeed := Integer(IniRead(iniFile, "main", "speed", "5"))
if (savedSpeed < 1 || savedSpeed > 10)
    savedSpeed := 5
stopChecked := IniRead(iniFile, "main", "stopOnMove", "1") != "0"
topChecked := IniRead(iniFile, "main", "onTop", "1") != "0"

g := Gui(topChecked ? "+AlwaysOnTop" : "", "Page scroller")
g.SetFont("s10", "Segoe UI")
g.AddText("w340", "Point the mouse at the feed, then press a hotkey.")
g.AddText("xm y+8", "Speed")
speedSlider := g.AddSlider("x+8 yp-4 Range1-10 ToolTip w200", savedSpeed)
speedLabel := g.AddText("x+8 yp+4 w70", "")
stopOnMove := g.AddCheckbox("xm y+8 " (stopChecked ? "Checked" : ""), "Stop when the mouse moves")
onTop := g.AddCheckbox("x+16 yp " (topChecked ? "Checked" : ""), "Keep on top")
status := g.AddText("xm y+10 w340 h40", "")
g.AddButton("xm w80", "Stop").OnEvent("Click", (*) => Stop())
g.AddText("xm y+10 w340", "F6 wheel down`tShift+F6 wheel up")
g.AddText("xm w340", "F7 Page Down`tShift+F7 Page Up")
g.AddText("xm w340", "F8 click the button under the pointer")
g.AddText("xm y+6 w340 cGray", "Esc stops. The same hotkey stops it too.")

speedSlider.OnEvent("Change", (*) => (ApplySpeed(), SaveIni()))
stopOnMove.OnEvent("Click", (*) => SaveIni())
onTop.OnEvent("Click", (*) => (g.Opt(onTop.Value ? "+AlwaysOnTop" : "-AlwaysOnTop"), SaveIni()))
g.OnEvent("Close", (*) => g.Hide())
g.OnEvent("Escape", (*) => state.running ? Stop() : g.Hide())
OnExit((*) => SaveIni())

; Standard tray items are not "custom", so Insert before them is unreliable.
; Show and Stop sit at the bottom. Double-click the icon to show the window.
A_TrayMenu.Add()
A_TrayMenu.Add("Show", (*) => g.Show())
A_TrayMenu.Add("Stop", (*) => Stop())
A_TrayMenu.Default := "Show"
A_IconTip := "Page scroller"

ApplySpeed()
ShowWindow()

$F6:: Toggle("wheel", 1)
$+F6:: Toggle("wheel", -1)
$F7:: Toggle("page", 1)
$+F7:: Toggle("page", -1)
$F8:: Toggle("click", 1)

#HotIf state.running
Esc:: Stop()
~LButton:: UserClicked()
~RButton:: UserClicked()
#HotIf

Toggle(mode, dir) {
    if (state.running && state.mode = mode && state.dir = dir)
        Stop()
    else
        Start(mode, dir)
}

Start(mode, dir) {
    MouseGetPos(&ax, &ay, &win)
    if (win = g.Hwnd) {
        ShowHint("Point the mouse at the page, then try again.")
        return
    }
    state.running := true
    state.mode := mode
    state.dir := dir
    state.anchorX := ax
    state.anchorY := ay
    SetTimer(Tick, Delay())
    Tick()
    RefreshStatus()
    ShowHint(StatusText())
    A_IconTip := StatusText()
}

Stop() {
    wasRunning := state.running
    state.running := false
    SetTimer(Tick, 0)
    RefreshStatus()
    A_IconTip := "Page scroller"
    if wasRunning
        ShowHint("Stopped")
}

UserClicked() {
    ; Synthetic clicks sent at default SendLevel 0 are ignored by mouse-hook hotkeys.
    if state.running
        Stop()
}

Tick() {
    if (!state.running || state.inTick)
        return
    state.inTick := true
    try {
        MouseGetPos(&x, &y)
        limit := state.mode = "click" ? 25 : 90
        if (stopOnMove.Value && (Abs(x - state.anchorX) > limit || Abs(y - state.anchorY) > limit)) {
            Stop()
            ShowHint("Stopped because the mouse moved.")
            return
        }
        if (state.mode = "wheel") {
            key := state.dir > 0 ? "WheelDown" : "WheelUp"
            Send("{" key " " Notches() "}")
        } else if (state.mode = "page") {
            Send(state.dir > 0 ? "{PgDn}" : "{PgUp}")
        } else {
            Click()
        }
    } finally {
        state.inTick := false
    }
}

Speed() {
    n := Round(speedSlider.Value)
    if (n < 1)
        return 1
    if (n > 10)
        return 10
    return n
}

; Milliseconds between actions. Speed 1 matches the v1.0 wheel / Page Down loop.
Delay() {
    speed := Speed()
    if (state.mode = "page")
        return 460 - (speed - 1) * 40
    if (state.mode = "click")
        return 520 - (speed - 1) * 40
    return 170 - (speed - 1) * 16
}

Notches() {
    speed := Speed()
    if (speed >= 9)
        return 3
    if (speed >= 7)
        return 2
    return 1
}

ApplySpeed() {
    names := ["old pace", "old pace", "steady", "steady", "quicker", "quicker", "fast", "fast", "max", "max"]
    speedLabel.Text := Speed() " · " names[Speed()]
    if state.running {
        SetTimer(Tick, Delay())
        RefreshStatus()
    }
}

StatusText() {
    if !state.running
        return "Idle"
    every := "every " Delay() " ms"
    if (state.mode = "wheel") {
        way := state.dir > 0 ? "Wheel down" : "Wheel up"
        n := Notches()
        extra := n > 1 ? " · " n " notches" : ""
        return way " · " every extra
    }
    if (state.mode = "page")
        return (state.dir > 0 ? "Page Down" : "Page Up") " · " every
    return "Clicking under the pointer · " every
}

RefreshStatus() {
    status.Text := StatusText()
    g.Title := state.running ? "Page scroller — on" : "Page scroller"
}

ShowHint(text) {
    ToolTip(text, 24, 24)
    SetTimer(RemoveHint, -1400)
}

RemoveHint() {
    ToolTip()
}

SaveIni() {
    IniWrite(Speed(), iniFile, "main", "speed")
    IniWrite(stopOnMove.Value ? "1" : "0", iniFile, "main", "stopOnMove")
    IniWrite(onTop.Value ? "1" : "0", iniFile, "main", "onTop")
    try {
        WinGetPos(&x, &y, &w, &h, g.Hwnd)
        if (x > -10000 && y > -10000) {
            IniWrite(x, iniFile, "main", "x")
            IniWrite(y, iniFile, "main", "y")
        }
    }
}

ShowWindow() {
    x := IniRead(iniFile, "main", "x", "")
    y := IniRead(iniFile, "main", "y", "")
    if (x != "" && y != "")
        g.Show("x" x " y" y)
    else
        g.Show()
}
