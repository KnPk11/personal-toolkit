; Stealth Inactivity System Lock - Mouse Edition (v0.7 Beta, AutoHotkey v1)
; Arms via backtick (`) and ignores minor 50px desk bumps.
; Once the cursor moves beyond the 50px deadzone, a floating red percentage HUD
; follows the cursor for 7 seconds: holding the cursor on the target screen
; percentage coordinates (placeholder: X=25%, Y=25%) for 1 second flashes green
; and disarms the lock; otherwise Windows locks the workstation.

#SingleInstance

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
            ;or if (X2 > X1 - 11 && Y2 < Y1 + 11) ; quadrant 3
            ;or if (X2 < X1 + 11 && Y2 < Y1 + 11) ; quadrant 4
            ;or if (X2 < X1 + 11 && Y2 > Y1 - 11) ; quadrant 1
            ;or if (X2 > X1 - 11 && Y2 > Y1 - 11) ; quadrant 2
            {
                Goto start2 ; Keep polling while cursor remains within deadzone
            }
            Else
            {
                SetTimer, systemwait, off
                Goto security
            }
        }
    }
}

security:
XReq := 25 ; Target X screen percentage (step of 5)
YReq := 25 ; Target Y screen percentage (step of 5)

n = 1
CoordMode, Mouse, Screen
SysGet, Mon1, Monitor, 1
; MsgBox, Left: %Mon1Left% -- Top: %Mon1Top% -- Right: %Mon1Right% -- Bottom %Mon1Bottom%.
Gui, -Caption +ToolWindow +AlwaysOnTop +LastFound
Gui, Margin, 1, 1
Gui, Font, cRed
Gui, Add, Text, vVar, x:0000   y:0000
Gui, Show, , movinggui
MouseClick
;SetTimer, reading, 200
SetTimer, lock, 7000
SetTimer, watchcursor, 1

WatchCursor:
MouseGetPos, nX, nY
nXP := (nX / Mon1Right * 10 * 2)
nYP := (nY / Mon1Bottom * 10 * 2)
nXP2 := Floor(nXP)
nXP3 := nXP2 * 10 / 2
nXP4 := Round(nXP3, 0)
nYP2 := Floor(nYP)
nYP3 := nYP2 * 10 / 2
nYP4 := Round(nYP3, 0)
GuiControl,, Var, x:%nXP4%`%   y:%nYP4%`%
RegExReplace(nXP4, "\d", "", count)
xOffset := (count * 5)
If (nXP4 = XReq && nYP4 = YReq)
{
    Goto reading
}
If (nXP4 >= 95 && nYP4 >= 95)
{
    WinMove, movinggui, , nX - 55 - xOffset, nY - 20
    Goto watchcursor
}
IfLess, nXP4, 5
{
    WinMove, movinggui, , nX + 5 - xOffset, nY + 20
    Goto watchcursor
}
IfGreaterOrEqual, nXP4, 95
{
    WinMove, movinggui, , nX - 55 - xOffset, nY + 20
    Goto watchcursor
}
IfGreaterOrEqual, nYP4, 95
{
    WinMove, movinggui, , nX - 22 - xOffset, nY - 20
    Goto watchcursor
}
IfLess, nYP4, 5
{
    WinMove, movinggui, , nX - 14 - xOffset, nY + 20
    Goto watchcursor
}
Else
{
    WinMove, movinggui, , nX - 14 - xOffset, nY + 20
    Goto watchcursor
}

reading:
Sleep, 1000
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
If (xXP4 = XReq && yYP4 = YReq)
{
    SetTimer, watchcursor, off
    Gui Destroy
    CoordMode, Mouse, Screen
    SysGet, Mon1, Monitor, 1
    Gui, -Caption +ToolWindow +AlwaysOnTop +LastFound
    Gui, Margin, 1, 1
    Gui, Font, cGreen
    Gui, Add, Text, vDar, %XReq%`%   %YReq%`%
    Gui, Show, , movinggui2
    SetTimer, watchcursor, off
    WinMove, movinggui, , nX - 10 - xOffset, nY - 15
    Sleep, 1000
    Gui Destroy
    Reload
    ExitApp
}
Else
{
    Goto WatchCursor
}

lock:
DllCall("LockWorkStation")
Reload
ExitApp
