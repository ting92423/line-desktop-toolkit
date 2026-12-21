@echo off
chcp 65001 >nul
echo.
echo === LINE Desktop Toolkit: first-time setup / 第一次設定 ===
echo Open LINE for PC and log in, stay on the chat screen, then press any key.
echo 先開好電腦版 LINE、登入，停在聊天畫面，再按任意鍵繼續。
pause >nul
where python >nul 2>nul
if errorlevel 1 (
  echo Python not found. Install Python 3.11+ from https://www.python.org/downloads/ and tick "Add python.exe to PATH", then run this again.
  echo 找不到 Python。請先到 https://www.python.org/downloads/ 安裝 Python 3.11 以上，安裝時勾選「Add python.exe to PATH」，裝好再雙擊一次。
  pause
  exit /b 1
)
cd /d "%~dp0engine"
python watcher.py --find-key
echo.
echo status=ok means done. / 看到 status=ok 就是成功。
echo line_not_running: LINE is not open. / LINE 沒開。
echo passphrase_missing: restart LINE, log in, and run this again. / 把 LINE 關掉重開、登入後再雙擊一次。
pause
