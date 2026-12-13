; Stealth Inactivity System Lock - Keyboard Edition (v1.1.2, AutoHotkey v1)
; Runs silently in the background (#NoTrayIcon) and automatically arms after
; 60 seconds of system inactivity (skipping if Windows is already locked), or
; on demand via hotkeys:
;   RAlt & F9  - Arm mouse-movement guard immediately (leave monitor on)
;   RAlt & F10 - Power off monitor and arm mouse-movement guard immediately
;   RAlt & Esc - Prompt for passphrase to exit the programme
; Once armed, nudging the mouse beyond a 75px desk-bump deadzone opens a 10s
; password prompt (placeholder: "1234"); wrong input or timeout locks Windows.

#NoEnv  ; Recommended for performance and compatibility with future AutoHotkey releases.
; #Warn  ; Enable warnings to assist with detecting common errors.
SendMode Input  ; Recommended for new scripts due to its superior speed and reliability.
SetWorkingDir %A_ScriptDir%  ; Ensures a consistent starting directory.

; Notes
; - Immediate activation hotkeys may not always trigger when certain applications have focus, as those applications may intercept the keys.
; - Ideally rewrite the programme to run indefinitely without Reload; attempts using labels/goto either broke immediate lock hotkeys or broke automatic idle locking.

#Persistent ; Keep running continuously across timer cycles
#SingleInstance force ; Allow only one running instance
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
        GoTo Loop ; Keep polling while cursor stays within deadzone
    }
    Else
    {
        InputBox, password, Password, , HIDE, 200, 100, , , , 10,  ; Masked 10-second password dialogue
        ;Input, password, T10 L4 C V, , 1234 ; Alternative: capture blind passphrase silently within T# seconds to abort lock
        If (password = "1234") ; Matching passphrase cancels lock and resets monitoring
        {
            Reload ; Restart cycle so protection continues running indefinitely
            ExitApp
        }
        Else ; Wrong passphrase or timeout locks the workstation
        {
            DllCall("LockWorkStation")
            Reload ; Restart cycle so protection continues running after unlock
            ExitApp
        }
    }
}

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
If (password = "1234") ; Valid passphrase permits clean exit
{
    ExitApp
}
Else
{
    DllCall("LockWorkStation") ; Wrong passphrase locks the workstation
    Reload ; Restart monitoring cycle
    ExitApp
}

; Run, %comspec% /c powercfg /change /monitor-timeout-ac 0  ; Optional: disable Windows monitor sleep timeout while running (in minutes; 0 disables completely)
