@echo off
set "PY="
where py >nul 2>nul && set "PY=py"
if not defined PY set "PY=python"
exit /b 0
