@echo off
echo === MeetScribe Build ===
echo.

echo [1/2] Installing PyInstaller...
python -m pip install pyinstaller
if %errorlevel% neq 0 (
    echo FAILED: Could not install PyInstaller
    pause
    exit /b 1
)

echo.
echo [2/2] Building MeetScribe...
python -m PyInstaller meetscribe.spec --noconfirm
if %errorlevel% neq 0 (
    echo FAILED: PyInstaller build failed
    pause
    exit /b 1
)

echo.
echo === Build complete ===
echo Output: dist\MeetScribe\MeetScribe.exe
pause
