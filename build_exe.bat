@echo off
echo ============================================
echo   Build: chorus scoring system
echo ============================================
echo.

echo [1] Checking dependencies...
python -c "import flask" >nul 2>&1
if errorlevel 1 (
    echo     Installing flask...
    pip install flask pillow
)

echo [2] Cleaning old build files...
if exist "build" rmdir /s /q "build"
if exist "dist"  rmdir /s /q "dist"

echo [3] Running PyInstaller...
pyinstaller chorus_scoring.spec
if errorlevel 1 (
    echo.
    echo [FAILED] Build failed. Check errors above.
    pause
    exit /b 1
)

echo.
echo [DONE] Build complete!
echo   Output: dist\chorus_scoring\
echo.
pause
