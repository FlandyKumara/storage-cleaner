@echo off
rem Double-click to build StorageCleaner.exe into this folder (and the installer in dist if Inno Setup is installed).
rem For a public release use release.bat instead: GitHub builds the files and puts them on the Releases page.
cd /d "%~dp0"
for /f %%v in ('python -c "import version; print(version.__version__)"') do set VERSION=%%v
echo Building Storage Cleaner %VERSION%
python -m pip install --quiet pywebview pyinstaller || goto :fail
python -m PyInstaller --noconfirm --clean --onefile --windowed --name StorageCleaner --add-data "ui.html;." main.py || goto :fail
copy /y dist\StorageCleaner.exe StorageCleaner.exe >nul || goto :fail
set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
if exist "%ISCC%" (
    "%ISCC%" /DAppVersion=%VERSION% installer.iss || goto :fail
) else (
    echo Inno Setup 6 not found - skipped the installer. Get it from https://jrsoftware.org/isdl.php
)
echo.
echo Done. StorageCleaner.exe is in this folder. The installer, if built, is in dist.
pause
exit /b 0
:fail
echo Build failed.
pause
exit /b 1
