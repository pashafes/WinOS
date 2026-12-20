
@echo off
setlocal EnableExtensions

set "PYTHON_VERSION=3.13"
set "INSTALLER=%TEMP%\python-installer.exe"
set "PYTHON_DIR=%LocalAppData%\Programs\Python\Python313"

echo ========================================
echo       Python Installation Script
echo ========================================
echo.

:: Check whether Python is already available
where python >nul 2>&1
if %errorlevel% equ 0 (
    python --version
    echo Python already found.
    goto :ADD_PATH
)

:: Check common installation directory
if exist "%PYTHON_DIR%\python.exe" (
    echo Existing Python installation found.
    goto :ADD_PATH
)

echo Python not found. Downloading Python %PYTHON_VERSION%...
echo.

:: Download official Python installer
curl -L -o "%INSTALLER%" "https://www.python.org/ftp/python/3.13.11/python-3.13.11-amd64.exe"

if not exist "%INSTALLER%" (
    echo ERROR: Download failed.
    pause
    exit /b 1
)

echo Installing Python...
echo.

:: Install silently for current user
"%INSTALLER%" /quiet InstallAllUsers=0 PrependPath=0 Include_pip=1 Include_launcher=1

if errorlevel 1 (
    echo ERROR: Python installation failed.
    pause
    exit /b 1
)

del "%INSTALLER%" >nul 2>&1

:ADD_PATH
echo.
echo Configuring PATH...

:: Add Python directories to user PATH
powershell -NoProfile -ExecutionPolicy Bypass -Command "$dirs=@('%PYTHON_DIR%','%PYTHON_DIR%\Scripts'); $p=[Environment]::GetEnvironmentVariable('Path','User'); foreach($d in $dirs){if(($p -split ';') -notcontains $d){$p=($p.TrimEnd(';')+';'+$d).TrimStart(';')}}; [Environment]::SetEnvironmentVariable('Path',$p,'User')"

if errorlevel 1 (
    echo ERROR: Could not configure PATH.
    pause
    exit /b 1
)

:: Update PATH for this script session
set "PATH=%PYTHON_DIR%;%PYTHON_DIR%\Scripts;%PATH%"

echo.
echo ========================================
echo Installation completed!
echo ========================================
echo.

python --version
pip --version

echo.
echo Restart your terminal to apply PATH changes.
pause
