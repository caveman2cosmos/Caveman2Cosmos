@echo off
setlocal EnableDelayedExpansion

echo Starting Caveman2Cosmos ...
echo.

set "SCRIPT_DIR=%~dp0"
set "MOD_DIR=%SCRIPT_DIR:~0,-1%"
for %%F in ("%MOD_DIR%") do set "MOD_FOLDER_NAME=%%~nF"

set "PROBLEM_FOUND=0"

if /I not "%MOD_FOLDER_NAME%"=="Caveman2Cosmos" (
    set "PROBLEM_FOUND=1"
    echo *** PROBLEM: wrong folder name ***
    echo.
    echo This mod's folder is currently named "%MOD_FOLDER_NAME%".
    echo Beyond the Sword requires it to be named EXACTLY "Caveman2Cosmos" to load correctly.
    echo ^(This commonly happens if you downloaded a ZIP straight from GitHub - it names
    echo  the extracted folder something like "Caveman2Cosmos-master" instead.^)
    echo.
    echo FIX: rename this folder to "Caveman2Cosmos" ^(exactly, no extra text^).
    echo.
)

if not exist "%SCRIPT_DIR%..\..\Civ4BeyondSword.exe" (
    set "PROBLEM_FOUND=1"
    echo *** PROBLEM: wrong location ***
    echo.
    echo This folder is currently at:
    echo   %MOD_DIR%
    echo.
    echo Civ4BeyondSword.exe could not be found two folders up from here, which means
    echo this isn't inside your game's Mods folder. A very common mistake is extracting
    echo the mod into "My Documents" or some other unrelated folder instead.
    echo.
    echo FIX: move this entire folder into your Beyond the Sword install's Mods folder,
    echo so the path looks like:
    echo   ...\Sid Meier's Civilization IV Beyond the Sword\Beyond the Sword\Mods\Caveman2Cosmos
    echo.
)

if "%PROBLEM_FOUND%"=="1" (
    echo Fix the issue^(s^) above, then run this script again to start the game.
    pause
    exit /B 1
)

PUSHD "%SCRIPT_DIR%..\.."
start "" "Civ4BeyondSword.exe" "mod= mods\Caveman2Cosmos"
POPD

exit /B 0
