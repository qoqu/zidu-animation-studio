Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "C:\Users\qoqu\.qclaw\workspace-agent-b5582694\zidu-animation-studio-v5\frontend"
WshShell.Run "cmd /c node_modules\.bin\next.cmd dev > dev.out 2> dev.err", 0, False
