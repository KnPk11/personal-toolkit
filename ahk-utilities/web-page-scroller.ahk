; Web Page Scroller (v1.0 — AutoHotkey v2)
; Simple browser-agnostic auto-scroller for long feeds and web pages.
;   F6  - Continuously send Mouse Wheel Down (150ms interval)
;   F7  - Continuously send Page Down (400ms interval)
;   Esc - Stop scrolling

scrolling := false

; Press F6 to start scrolling
F6:: {
    global scrolling
    scrolling := true
    while scrolling {
        Send "{WheelDown}"
        Sleep 150    ; adjust speed
    }
}

; Press F7 to start scrolling
F7:: {
    global scrolling
    scrolling := true
    while scrolling {
        Send "{PgDn}"
        Sleep 400
    }
}

; Press Esc to stop scrolling
Esc:: {
    global scrolling
    scrolling := false
}
