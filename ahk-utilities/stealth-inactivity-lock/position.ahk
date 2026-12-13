; Companion HUD module for Stealth Inactivity System Lock (Mouse Edition, AutoHotkey v1)
; Displays a floating red cursor-coordinate percentage overlay next to the mouse pointer.
; Expected to be compiled as position.exe in the same directory as stealth-lock-mouse.ahk.

#SingleInstance ; Allow only a single running instance
#NoTrayIcon ; Hide tray icon

CoordMode, Mouse, Screen ; Use full-screen coordinates
SysGet, Mon1, Monitor, 1 ; Retrieve primary monitor bounds
Gui, -Caption +ToolWindow +AlwaysOnTop +LastFound ; Create borderless floating HUD for cursor coordinates
Gui, Margin, 1, 1 ; Set compact GUI margins
Gui, Font, cRed ; Set font colour
Gui, Add, Text, vVar, x:00000  y:00000 ; Set initial placeholder text
Gui, Show, , moving_GUI ; Display the coordinate HUD
SetTimer, watch_cursor, 1 ; Refresh HUD continuously

watch_cursor:
MouseGetPos, nX, nY ; Read current cursor coordinates
1pctX := (Mon1Right / 100)
1pctY := (Mon1Bottom / 100)
nXP := ((nX + 1pctX * 2.5) / Mon1Right * 10 * 2)
nYP := ((nY + 1pctY * 2.5) / Mon1Bottom * 10 * 2)
nXP2 := Floor(nXP)
nXP3 := nXP2 * 10 / 2
nXP4 := Round(nXP3, 0)
nYP2 := Floor(nYP)
nYP3 := nYP2 * 10 / 2
nYP4 := Round(nYP3, 0)
If (StrLen(nXP4) = 1)
    nXP4 = 00%nXP4%
If (StrLen(nXP4) = 2)
    nXP4 = 0%nXP4%
If (StrLen(nYP4) = 1)
    nYP4 = 00%nYP4%
If (StrLen(nYP4) = 2)
    nYP4 = 0%nYP4%
GuiControl,, Var, x:%nXP4%`%    y:%nYP4%`% ; Display zero-padded cursor coordinates as percentages
RegExReplace(nXP4, "\d", "", count)
xOffset := (count * 5)
If (nXP4 = 100 && nYP4 = 100) ; Bottom-right corner: shift HUD up and left
{
    WinMove, moving_GUI, , nX - 55 - xOffset, nY - 20
    Return
}
If (nXP4 = 0 && nYP4 = 100) ; Bottom-left corner: shift HUD up and right
{
    WinMove, moving_GUI, , nX + 5 - xOffset, nY - 20
    Return
}
IfEqual, nXP4, 0 ; Left screen edge: shift HUD right
{
    WinMove, moving_GUI, , nX + 5 - xOffset, nY + 20
    Return
}
IfGreaterOrEqual, nXP4, 100 ; Right screen edge: shift HUD left
{
    WinMove, moving_GUI, , nX - 55 - xOffset, nY + 20
    Return
}
IfGreaterOrEqual, nYP4, 100 ; Bottom screen edge: shift HUD up
{
    WinMove, moving_GUI, , nX - 22 - xOffset, nY - 20
    Return
}
Else ; Default offset below cursor
{
    WinMove, moving_GUI, , nX - 14 - xOffset, nY + 20
    Return
}

Esc & F1::ExitApp
