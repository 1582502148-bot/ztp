@echo off
chcp 65001 >nul
echo 将以管理员权限停止所有 ZTP 相关 python 进程
echo 包括顽固的空命令行残留进程
echo.

powershell -NoProfile -Command "Start-Process powershell -ArgumentList '-NoProfile -ExecutionPolicy Bypass -Command \"Write-Host \"查找并结束 ZTP 相关 python 进程...\"; $targets = Get-CimInstance Win32_Process | Where-Object { $_.Name -match \"^python\" -and ($_.CommandLine -match \"ztp_integrated_tool\\.py|http_server\\.py|ZTP2\\\\tftp_root\" -or $_.ProcessId -eq 9524 -or [string]::IsNullOrEmpty($_.CommandLine)) }; if (-not $targets) { Write-Host \"未找到相关进程\" } else { foreach ($t in $targets) { try { Stop-Process -Id $t.ProcessId -Force -ErrorAction Stop; Write-Host (\"已结束 PID \" + $t.ProcessId + \" \" + $t.Name) } catch { Write-Host (\"无法结束 PID \" + $t.ProcessId + \": \" + $_.Exception.Message) } } }; Write-Host \"完成\"; Read-Host \"按回车关闭\"\"' -Verb RunAs"
