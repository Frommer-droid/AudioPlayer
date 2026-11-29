@echo off
setlocal
set "QT_MEDIA_BACKEND=windows"
if not exist "%~dp0AudioPlayer.exe" goto source
start "" /d "%~dp0." "%~dp0AudioPlayer.exe" %*
exit /b %errorlevel%
:source
"%~dp0AudioPlayer-run.cmd" %*
