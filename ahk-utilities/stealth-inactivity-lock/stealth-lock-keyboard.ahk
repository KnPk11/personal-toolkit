; Stealth Inactivity System Lock - Keyboard Edition (v1.0, AutoHotkey v1)
; Arms via backtick (`), powers off the monitor, and ignores minor 50px desk bumps.
; Once the cursor moves beyond the 50px deadzone, the user has 10 seconds to type
; a blind passphrase (placeholder: "1234") before Windows locks the workstation.

#NoEnv  ; Recommended for performance and compatibility with future AutoHotkey releases.
; #Warn  ; Enable warnings to assist with detecting common errors.
SendMode Input  ; Recommended for new scripts due to its superior speed and reliability.
SetWorkingDir %A_ScriptDir%  ; Ensures a consistent starting directory.

; TODO
; - Find stronger protection when compiling the script
; - Allow initiating the guard either via hotkey or automatically after an idle timeout

#Persistent
;#NoTrayIcon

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
        If (X2 > X1 - 50 && X2 < X1 + 50 && Y2 > Y1 - 50 && Y2 < Y1 + 50) ; Compare current coordinates against initial position (50px tolerance)
        {
            Goto loop ; Keep polling while cursor remains within deadzone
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
