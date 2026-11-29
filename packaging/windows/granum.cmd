@echo off
setlocal
set "PYTHONNOUSERSITE=1"
set "GRANUM_BUNDLED=1"
set "PYTHONHOME="
set "PYTHONPATH="
"%~dp0resources\python\python.exe" -X utf8 -m granum %*
exit /b %errorlevel%
