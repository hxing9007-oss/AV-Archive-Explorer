@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0"
if errorlevel 1 exit /b 1
set "APP_EXE=dist\AV-app-8.59.36\映藏.exe"
if not exist "%APP_EXE%" (
    echo [ERROR] Desktop application is missing: %APP_EXE%
    echo Rebuild with build_exe.bat.
    pause
    popd
    exit /b 1
)
start "" /wait "%APP_EXE%"
set "APP_RESULT=%ERRORLEVEL%"
popd
exit /b %APP_RESULT%
