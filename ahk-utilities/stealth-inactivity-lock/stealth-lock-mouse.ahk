; Stealth Inactivity System Lock - Mouse Edition (v1.0.1, AutoHotkey v1)
; Runs silently in the background (#NoTrayIcon) and automatically arms after
; 60 seconds of system inactivity (skipping if Windows is already locked), or
; on demand via hotkeys:
;   RAlt & F9  - Arm mouse-movement guard immediately (leave monitor on)
;   RAlt & F10 - Power off monitor and arm mouse-movement guard immediately
;   RAlt & Esc - Prompt for passphrase to exit the programme (placeholder: "1234")
; Once armed, nudging the mouse beyond a 75px desk-bump deadzone starts a 10s
; lock countdown, waits 5s silently, then launches position.exe (compiled from
; position.ahk) and requires holding the cursor on the target screen percentage
; coordinates (placeholder: X=025%, Y=025%) for 2 seconds to flash green and abort.

#NoEnv  ; Recommended for performance and compatibility with future AutoHotkey releases.
; #Warn  ; Enable warnings to assist with detecting common errors.
SendMode Input  ; Recommended for new scripts due to its superior speed and reliability.
SetWorkingDir %A_ScriptDir%  ; Ensures a consistent starting directory.

; Notes
; - Immediate activation hotkeys may not always trigger when certain applications have focus, as those applications may intercept the keys.
; - Ideally rewrite the programme to run indefinitely without Reload; attempts using labels/goto either broke immediate lock hotkeys or broke automatic idle locking.

#Persistent ; Keep running continuously across timer cycles
#SingleInstance ; Allow only one running instance
#NoTrayIcon ; Hide tray icon

OnExit, exit_program ; Require passphrase verification before exiting

start: ; Phase 1 - wait until system inactivity criteria are met
idle_time = 60000 ; Inactivity threshold (ms) before entering Phase 2
SetTimer, locker, 200
Sleep, 1000
locker: ; Check that Windows is not already locked
{
    If DllCall("User32\OpenInputDesktop", "int", 0*0, "int", 0*0, "int", 0x0001L*1) ; Verify desktop is unlocked (note: Ctrl+Alt+Del screen also registers as locked)
    {
        IfGreater, A_TimeIdle, %idle_time% ; Arm once system idle time exceeds threshold (note: A_TimeIdlePhysical behaved inconsistently with Input)
        {
            SetTimer, locker, off ; Stop idle check timer and proceed to Phase 2
            GoTo start2
        }
        Else
        {
            SetTimer, locker, off ; Below idle threshold - restart polling cycle
            GoTo start
        }
    }
    Else
    {
        SetTimer, locker, off ; Workstation already locked - restart polling cycle
        GoTo start
    }
}

start2: ; Phase 2 - monitor cursor coordinates against initial resting position
MouseGetPos, X1, Y1 ; Record initial cursor coordinates once idle threshold is exceeded
{
    Loop:
    Sleep, 250
    MouseGetPos, X2, Y2 ; Re-check current cursor coordinates
    If (X2 > X1 - 75 && X2 < X1 + 75 && Y2 > Y1 - 75 && Y2 < Y1 + 75) ; Allow minor 75px deviations (e.g. accidental desk bump)
    {
        Goto Loop ; Keep polling while cursor stays within deadzone
    }
    Else ; Cursor moved beyond deadzone - enter Phase 3
    {
        SetTimer, lock, 10000 ; Schedule workstation lock in 10 seconds
        Sleep, 5000
        Try ; Guard in case the compiled coordinate HUD helper is absent
        {
            Run "%A_ScriptDir%\position.exe" ; Launch floating cursor-coordinate percentage HUD
        }
        GoTo security ; Check whether cursor matches target disarm coordinates
    }
}

; Target cursor screen percentage coordinates (step of 5) required to cancel lock
security:
XReq := 025 ; Target X percentage
YReq := 025 ; Target Y percentage

CoordMode, Mouse, Screen ; Use full-screen coordinates
SysGet, Mon1, Monitor, 1 ; Retrieve primary monitor bounds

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
If (nXP4 = XReq && nYP4 = YReq) ; First coordinate check matches target percentages
{
    GoTo reading2 ; Proceed to hold-duration verification
}
Else
{
    GoTo security ; Keep polling coordinates until target is reached or lock timer fires
}

reading2: ; Final hold verification stage
Sleep, 2000 ; Require holding on target for 2 seconds (prevents sweeping across the whole screen to disarm accidentally)
MouseGetPos, mX, mY ; Re-read cursor coordinates after hold delay
1pctX := (Mon1Right / 100)
1pctY := (Mon1Bottom / 100)
mXP := ((mX + 1pctX * 2.5) / Mon1Right * 10 * 2)
mYP := ((mY + 1pctY * 2.5) / Mon1Bottom * 10 * 2)
mXP2 := Floor(mXP)
mXP3 := mXP2 * 10 / 2
mXP4 := Round(mXP3, 0)
mYP2 := Floor(mYP)
mYP3 := mYP2 * 10 / 2
mYP4 := Round(mYP3, 0)
RegExReplace(mXP4, "\d", "", count)
xOffset := (count * 5)
If (mXP4 = XReq && mYP4 = YReq) ; Cursor remained on target coordinates after hold delay
{
    SetTimer, lock, off ; Cancel pending workstation lock timer
    Process, Close, position.exe ; Close red HUD helper before showing green confirmation HUD
    Sleep, 100
    Gui, -Caption +ToolWindow +AlwaysOnTop +LastFound ; Create green confirmation HUD
    Gui, Margin, 1, 1
    Gui, Font, cGreen
    Gui, Add, Text, vDar, x:%XReq%`%    y:%YReq%`%
    Gui, Show, , moving_GUI
    If (mXP4 = 100 && mYP4 = 100) ; Bottom-right corner: shift HUD up and left
    {
        WinMove, moving_GUI, , mX - 55 - xOffset, mY - 20
    }
    If (mXP4 = 0 && mYP4 = 100) ; Bottom-left corner: shift HUD up and right
    {
        WinMove, moving_GUI, , mX + 5 - xOffset, mY - 20
    }
    IfEqual, mXP4, 0 ; Left screen edge: shift HUD right
    {
        WinMove, moving_GUI, , mX + 5 - xOffset, mY + 20
    }
    IfGreaterOrEqual, mXP4, 100 ; Right screen edge: shift HUD left
    {
        WinMove, moving_GUI, , mX - 55 - xOffset, mY + 20
    }
    IfGreaterOrEqual, mYP4, 100 ; Bottom screen edge: shift HUD up
    {
        WinMove, moving_GUI, , mX - 22 - xOffset, mY - 20
    }
    Else ; Default offset below cursor
    {
        WinMove, moving_GUI, , mX - 14 - xOffset, mY + 20
    }
    Sleep, 1000
    Gui Destroy
    Reload
    ExitApp
}
Else
{
    GoTo security ; Moved off target before 2s elapsed - resume polling
}

lock: ; Workstation lock routine
SetTimer, lock, off
Gui Destroy
Process, Close, position.exe
DllCall("LockWorkStation")
Reload ; Restart cycle so protection continues running after unlock
ExitApp

; Immediate activation hotkeys (may be intercepted by certain focused full-screen applications)
RAlt & F9::start_monitoring_immediately() ; Arm mouse-movement check immediately without waiting for idle timeout (screen stays on)

start_monitoring_immediately()
{
    SetTimer, locker, off ; Stop idle timer and jump straight to Phase 2
    GoSub, start2
}

RAlt & F10::start_monitoring_immediately2() ; Arm immediately and power off the monitor

start_monitoring_immediately2()
{
    Sleep, 1000 ; Brief delay so releasing the hotkey chord does not immediately wake the display
    SendMessage, 0x112, 0xF170, 2,, Program Manager ; Power off monitor (WM_SYSCOMMAND / SC_MONITORPOWER)
    SetTimer, locker, off ; Stop idle timer and jump straight to Phase 2
    GoSub, start2
}

RAlt & Esc::Function_kill() ; Trigger password-protected exit

Function_kill()
{
    ExitApp ; Jumps to OnExit handler (exit_program) for passphrase check
}

exit_program: ; Exit handler (note: process can still be terminated via Task Manager, or via right-click Exit twice if #NoTrayIcon is disabled)
InputBox, password, Password, , HIDE, 200, 100, , , , 5,  ; Masked 5-second password prompt
;Input, password, T5 L4 C V, , 1234 ; Alternative blind passphrase capture
If (password = "1234") ; Valid passphrase closes companion HUD and exits cleanly
{
    Process, Close, position.exe
    ExitApp
}
Else
{
    DllCall("LockWorkStation") ; Wrong passphrase locks the workstation
    Reload ; Restart monitoring cycle
    ExitApp
}

; Run, %comspec% /c powercfg /change /monitor-timeout-ac 0  ; Optional: disable Windows monitor sleep timeout while running (in minutes; 0 disables completely)
