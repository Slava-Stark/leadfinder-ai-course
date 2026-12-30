@echo off
setlocal
chcp 65001 >nul
title LeadFinder AI
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Не найден Python в .venv. Проверьте установку проекта.
  goto failed
)
if not exist "dist\index.html" (
  echo Собираю интерфейс...
  call pnpm.cmd run build
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -X utf8 launch.py
if errorlevel 1 goto failed
popd
exit /b 0
:failed
popd
echo Не удалось открыть LeadFinder. Подробности выше.
pause
exit /b 1
