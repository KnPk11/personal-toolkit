; Stealth Inactivity System Lock (v1.0 - Initial Prototype, AutoHotkey v1)
; Arms via backtick (`), powers off the monitor, and waits for mouse movement.
; Once the cursor moves, the user has 10 seconds to type a blind passphrase
; (placeholder: "1234") before Windows locks the workstation.

#NoEnv  ; Recommended for performance and compatibility with future AutoHotkey releases.
; #Warn  ; Enable warnings to assist with detecting common errors.
SendMode Input  ; Recommended for new scripts due to its superior speed and reliability.
SetWorkingDir %A_ScriptDir%  ; Ensures a consistent starting directory.

; TODO
; - Ignore minor mouse deviations so small bumps (e.g. knocking the desk corner) do not trigger a lock
; - Add option to cancel lock by holding the cursor in a target screen region (percentage-based for different resolutions)
; - Find stronger protection when compiling the script
; - Hide the system tray icon
; - Display cursor coordinates briefly during the unlock window

`::function_guard()

function_guard()
{
    start:
    Sleep, 1000
    SendMessage, 0x112, 0xF170, 2,, Program Manager  ; 0x112 = WM_SYSCOMMAND, 0xF170 = SC_MONITORPOWER (turn off monitor)
    ;Sleep, 4000
    IfGreater, A_TimeIdlePhysical, 10000 ; Activate monitoring once physical idle time exceeds 10 seconds
    {
        loop:
        MouseGetPos, X1, Y1 ; Record initial cursor coordinates
        Sleep, 250
        MouseGetPos, X2, Y2
        If (X1 == X2 && Y1 == Y2) ; Compare current coordinates against initial position
        {
            Goto loop ; Keep polling while cursor remains stationary
        }
        Else
        {
            ;InputBox, password, , , hide ; Optional visible password prompt
            Input, password, T10 L4 C, , 1234 ; Capture blind input for up to 10s (4 chars max) to abort lock
            If (password = "1234") ; Matching passphrase disarms the guard
            {
                Return
            }
            Else ; Wrong passphrase or timeout locks the workstation
            {
                DllCall("LockWorkStation")
            }
        }
    }
    Else Goto start ; Re-check until idle threshold is reached so initial launch does not interfere with the user
}
