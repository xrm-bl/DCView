@echo off
rem Build DCView.exe (and remote_client.exe) with PyInstaller as a folder distribution.
rem Result: dist\DCView\  -> copy this whole folder to the target PC.
rem Start DCView with dist\DCView\DCView.exe.  The exe needs the _internal folder
rem next to it: do not copy DCView.exe alone (a shortcut to it is fine).
cd /d %~dp0
py -m pip install -r requirements.txt pyinstaller || goto :error

rem Intermediate files go to %TEMP%, so no half-built DCView.exe is left in this folder.
set WORK=%TEMP%\dcview_build
if exist "%WORK%" rmdir /s /q "%WORK%"
rem Remove the intermediate folders of older versions of this script.
if exist build rmdir /s /q build
if exist DCView.spec del /q DCView.spec
if exist remote_client.spec del /q remote_client.spec

rem tkinter (about 900 Tcl/Tk files) is not used by DCView; some library merely refers to it.
set EXCL=--exclude-module pkg_resources --exclude-module setuptools --exclude-module tkinter --exclude-module _tkinter
set COMMON=--noconfirm --clean --workpath "%WORK%\work" --specpath "%WORK%" %EXCL%
py -m PyInstaller %COMMON% --windowed --name DCView ^
    --collect-data pyqtgraph --exclude-module pyqtgraph.examples ^
    --hidden-import tifffile main.py || goto :error
py -m PyInstaller %COMMON% --console --name remote_client ^
    --distpath "%WORK%\client" remote_client.py || goto :error
copy /y "%WORK%\client\remote_client\remote_client.exe" dist\DCView\ >nul
xcopy /y /e /i /d "%WORK%\client\remote_client\_internal" dist\DCView\_internal >nul
py -m PyInstaller %COMMON% --console --name remote_his_series ^
    --distpath "%WORK%\client" remote_his_series.py || goto :error
copy /y "%WORK%\client\remote_his_series\remote_his_series.exe" dist\DCView\ >nul
xcopy /y /e /i /d "%WORK%\client\remote_his_series\_internal" dist\DCView\_internal >nul
copy /y LICENSE dist\DCView\ >nul
copy /y README.md dist\DCView\ >nul
copy /y README.en.md dist\DCView\ >nul
xcopy /y /e /i manual dist\DCView\manual >nul
rem Files DCView does not use: Qt's own translations (DCView has its own) and pyqtgraph's colour-map tables.
if exist dist\DCView\_internal\PyQt6\Qt6\translations rmdir /s /q dist\DCView\_internal\PyQt6\Qt6\translations
if exist dist\DCView\_internal\pyqtgraph\colors\maps rmdir /s /q dist\DCView\_internal\pyqtgraph\colors\maps
rem One zip file is much quicker to copy to another PC than the many small files
rem (also the file to attach to a GitHub release): dist\DCView-<version>-win64.zip
for /f %%v in ('py -c "import dcview; print(dcview.__version__)"') do set VER=%%v
set ZIP=dist\DCView-%VER%-win64.zip
if exist "%ZIP%" del /q "%ZIP%"
powershell -NoProfile -Command "Compress-Archive -Path 'dist\DCView' -DestinationPath '%ZIP%'" || echo (zip not made)
rmdir /s /q "%WORK%"
echo.
echo Done: start dist\DCView\DCView.exe   (%ZIP%: the same folder as one file for copying / release)
echo (Keep the _internal folder next to DCView.exe. Use a shortcut, not a copy of the exe.)
goto :eof
:error
echo Build failed.
pause
