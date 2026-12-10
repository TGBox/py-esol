@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0\.."

rem ---------------------------------------------------------------------------
rem  download-exe.cmd - downloads the latest py-esol.exe built by GitHub
rem  Actions into dist\.
rem
rem  The EXE is built on every successful push to main. Requires GitHub CLI
rem  ("gh"), authenticated once via:  gh auth login
rem ---------------------------------------------------------------------------

set "WORKFLOW=ci.yml"
set "BRANCH=main"
set "ARTIFACT=py-esol-exe"
set "TARGET=dist"

echo.
echo ==========================================================
echo   py-esol - Download Latest EXE from GitHub Actions
echo ==========================================================
echo.

where gh >nul 2>&1
if errorlevel 1 (
    echo ERROR: GitHub CLI "gh" was not found.
    echo.
    echo   Install:       winget install --id GitHub.cli
    echo   Authenticate:  gh auth login
    echo.
    echo Alternatively download the EXE in your browser:
    echo   Repo -^> Actions -^> latest CI run on main -^> Artifacts -^> py-esol-exe
    echo.
    pause
    exit /b 1
)

gh auth status >nul 2>&1
if errorlevel 1 (
    echo ERROR: "gh" is not authenticated.
    echo.
    echo   Please run once:  gh auth login
    echo.
    pause
    exit /b 1
)

echo Searching for latest successful CI run on branch "%BRANCH%" ...
set "RUN_ID="
for /f "usebackq delims=" %%i in (`gh run list --workflow %WORKFLOW% --branch %BRANCH% --status success --limit 1 --json databaseId --jq ".[0].databaseId"`) do set "RUN_ID=%%i"

if not defined RUN_ID (
    echo.
    echo ERROR: No successful CI run found.
    echo.
    echo Possible causes:
    echo   - Nothing has been pushed to %BRANCH% yet.
    echo   - The latest run failed ^(no EXE is published when checks are red^).
    echo   - The workflow filename is not %WORKFLOW%.
    echo.
    pause
    exit /b 1
)

echo Found run: %RUN_ID%
echo.

if not exist "%TARGET%" mkdir "%TARGET%"
if exist "%TARGET%\py-esol.exe" (
    echo Replacing existing %TARGET%\py-esol.exe.
    del /q "%TARGET%\py-esol.exe"
    if exist "%TARGET%\py-esol.exe" (
        echo.
        echo ERROR: Could not remove %TARGET%\py-esol.exe.
        echo Is py-esol.exe still running? Close it and try again.
        echo.
        pause
        exit /b 1
    )
)

echo Downloading artifact "%ARTIFACT%" ...
gh run download %RUN_ID% --name %ARTIFACT% --dir "%TARGET%"
if errorlevel 1 (
    echo.
    echo ERROR: Download failed.
    echo.
    echo Artifacts expire after 90 days. Push a commit or trigger the workflow manually:
    echo   gh workflow run %WORKFLOW% --ref %BRANCH%
    echo.
    pause
    exit /b 1
)

if not exist "%TARGET%\py-esol.exe" (
    echo.
    echo ERROR: Download completed, but py-esol.exe was not found.
    echo Contents of %TARGET%:
    dir /b "%TARGET%"
    echo.
    pause
    exit /b 1
)

echo.
echo ==========================================================
echo   Ready:  %CD%\%TARGET%\py-esol.exe
echo ==========================================================
echo.
echo You can distribute this file standalone -- no Python or IDE needed.
echo.
echo Note: On first launch, Windows SmartScreen warns on unsigned executables.
echo Click "More info" -^> "Run anyway" until code signing is enabled.
echo.
pause
