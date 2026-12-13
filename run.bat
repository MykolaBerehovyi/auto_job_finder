@echo off
setlocal
chcp 65001 >nul
title Work.ua - Auto Apply
pushd "%~dp0"
if errorlevel 1 exit /b 1

if not exist ".venv\Scripts\python.exe" goto missing_python
".venv\Scripts\python.exe" -X utf8 -u launcher.py %*
set "workua_exit_code=%errorlevel%"
if not "%workua_exit_code%"=="0" goto show_error
if not "%~1"=="" pause
goto finish

:missing_python
echo Не найден .venv\Scripts\python.exe. Выполните установку по README.md.
set "workua_exit_code=1"
goto show_error

:show_error
echo Ошибка запуска, код: %workua_exit_code%
pause

:finish
popd
exit /b %workua_exit_code%
