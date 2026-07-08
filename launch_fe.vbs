' launch_fe.vbs - 前端 Next.js dev server 启 (VBS 包装)
' 直接调 next 二进制,绕过 npm.cmd
Set ws = CreateObject("WScript.Shell")
ws.CurrentDirectory = "C:\Users\qoqu\.qclaw\workspace-agent-b5582694\zidu-animation-studio-v5\frontend"
cmd = "powershell -NoProfile -ExecutionPolicy Bypass -Command ""Set-Location 'C:\Users\qoqu\.qclaw\workspace-agent-b5582694\zidu-animation-studio-v5\frontend'; & '.\node_modules\.bin\next.cmd' dev 2>&1 | Tee-Object -FilePath 'C:\Users\qoqu\.qclaw\workspace-agent-b5582694\zidu-animation-studio-v5\frontend\dev.log'"""
ws.Run cmd, 0, False
