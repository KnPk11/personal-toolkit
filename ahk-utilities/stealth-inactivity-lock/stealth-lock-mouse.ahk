; Stealth Inactivity System Lock - Mouse Edition (v0.8 Beta, AutoHotkey v1)
; Arms via backtick (`) and ignores minor 50px desk bumps.
; Extracts the floating red percentage HUD into an external helper module
; (position.ahk, compiled alongside this script as position.exe) so the HUD
; continues tracking smoothly during the 2-second target hold verification
; (placeholder target: X=25%, Y=25%) within a 9-second lock countdown.

#NoEnv  ; Recommended for performance and compatibility with future AutoHotkey releases.
; #Warn  ; Enable warnings to assist with detecting common errors.
SendMode Input  ; Recommended for new scripts due to its superior speed and reliability.
SetWorkingDir %A_ScriptDir%  ; Ensures a consistent starting directory.

; TODO
; - Find stronger protection when compiling the script
; - Allow initiating the programme either via hotkey or automatically after an idle timeout
; - Prevent automatic Windows lock/sleep while the script is active

#Persistent
#SingleInstance
;#NoTrayIcon

OnExit, close_position

`::
wait:
IfGreater, A_TimeIdlePhysical, 1000 ; Activate once physical idle time exceeds threshold
{
    SetTimer, systemwait, 100
}
Else
{
    Sleep, 200
    Goto wait ; Re-check until idle threshold is reached so initial launch does not interfere with the user
}

systemwait:
{
    ;SendMessage, 0x112, 0xF170, 2,, Program Manager  ; 0x112 = WM_SYSCOMMAND, 0xF170 = SC_MONITORPOWER (turn off monitor)
    MouseGetPos, X1, Y1 ; Record initial cursor coordinates
    Loop
    {
        start2:
        {
            MouseGetPos, X2, Y2
            If (X2 > X1 - 50 && X2 < X1 + 50 && Y2 > Y1 - 50 && Y2 < Y1 + 50) ; Compare current coordinates against initial position (50px tolerance)
            {
                Goto start2 ; Keep polling while cursor remains within deadzone
            }
            Else
            {
                SetTimer, systemwait, off
                SetTimer, lock, 9000
                Run "%A_ScriptDir%\position.exe"
                Goto security
            }
        }
    }
}

security:
XReq := 25 ; Target X screen percentage (step of 5)
YReq := 25 ; Target Y screen percentage (step of 5)
CoordMode, Mouse, Screen
SysGet, Mon1, Monitor, 1
MouseGetPos, nX, nY
nXP := (nX / Mon1Right * 10 * 2)
nYP := (nY / Mon1Bottom * 10 * 2)
nXP2 := Floor(nXP)
nXP3 := nXP2 * 10 / 2
nXP4 := Round(nXP3, 0)
nYP2 := Floor(nYP)
nYP3 := nYP2 * 10 / 2
nYP4 := Round(nYP3, 0)
If (nXP4 = XReq && nYP4 = YReq)
{
    Goto reading2
}
Else
{
    Goto security
}

reading2:
Sleep, 2000
SetTimer, lock, off
MouseGetPos, xX, yY
xXP := (xX / Mon1Right * 10 * 2)
yYP := (yY / Mon1Bottom * 10 * 2)
xXP2 := Floor(xXP)
xXP3 := xXP2 * 10 / 2
xXP4 := Round(xXP3, 0)
yYP2 := Floor(yYP)
yYP3 := yYP2 * 10 / 2
yYP4 := Round(yYP3, 0)
RegExReplace(nXP4, "\d", "", count)
xOffset := (count * 5)
If (xXP4 = XReq && yYP4 = YReq)
{
    Process, Close, position.exe
    Sleep, 100
    Gui, -Caption +ToolWindow +AlwaysOnTop +LastFound
    Gui, Margin, 1, 1
    Gui, Font, cGreen
    Gui, Add, Text, vDar, x:%XReq%`%   y:%YReq%`%
    Gui, Show, , movinggui2
    If (xXP4 >= 95 && yYP4 >= 95)
    {
        WinMove, movinggui, , xX - 55 - xOffset, yY - 20
    }
    IfLess, xXP4, 5
    {
        WinMove, movinggui, , xX + 5 - xOffset, yY + 20
    }
    IfGreaterOrEqual, xXP4, 95
    {
        WinMove, movinggui, , xX - 55 - xOffset, yY + 20
    }
    IfGreaterOrEqual, yYP4, 95
    {
        WinMove, movinggui, , xX - 22 - xOffset, yY - 20
    }
    IfLess, yYP4, 5
    {
        WinMove, movinggui, , xX - 14 - xOffset, yY + 20
    }
    Else
    {
        WinMove, movinggui, , xX - 14 - xOffset, yY + 20
    }
    Sleep, 1000
    Gui Destroy
    Reload
    ExitApp
}
Else
{
    Goto security
}

lock:
Process, Close, position.exe
DllCall("LockWorkStation")
Reload
ExitApp

close_position:
{
    Process, Close, position.exe
    ExitApp
}
