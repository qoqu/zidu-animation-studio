Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "C:\Users\qoqu\.qclaw\workspace-agent-b5582694\zidu-animation-studio-v5\backend\cmd\server"
WshShell.Run "cmd /c set ZIDU_HTTP_ADDR=:8082&& set DASHSCOPE_API_KEY=sk-fallback&& zidu-server.exe > server.out 2> server.err", 0, False
