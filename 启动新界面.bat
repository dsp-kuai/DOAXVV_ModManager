@echo off
chcp 65001 >nul
title DOAXVV Mod Manager - 源码版（新界面）
cd /d "%~dp0"

rem 用带控制台的 python 启动，若报错可直接看到，不会静默失败
set "PY=python"
where python >nul 2>nul || set "PY=py -3"

echo 正在启动 DOAXVV Mod Manager（新界面）...
echo 解释器: %PY%
echo.
%PY% main.pyw

echo.
echo 程序已退出。若窗口闪退，请把上面的报错信息发给助手。
pause
