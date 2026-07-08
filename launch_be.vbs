' launch_be.vbs - 后端 zidu-server 启 (VBS 包装, 防止 PowerShell exec session 关闭被连带杀)
Set ws = CreateObject("WScript.Shell")
ws.CurrentDirectory = "C:\Users\qoqu\.qclaw\workspace-agent-b5582694\zidu-animation-studio-v5\backend\cmd\server"
' BypassExecutionPolicy + 重定向输出到日志
cmd = "powershell -NoProfile -ExecutionPolicy Bypass -Command ""$env:ZIDU_HTTP_ADDR=':8082'; & '.\zidu-server.exe' 2>&1 | Tee-Object -FilePath 'C:\Users\qoqu\.qclaw\workspace-agent-b5582694\zidu-animation-studio-v5\backend\cmd\server\server.log'"""
ws.Run cmd, 0, False
