@echo off
rem Budowanie przenosnego pliku KreskoFix.exe (wymaga Pythona 3.10+)
cd /d "%~dp0"
python -m pip install -r requirements-dev.txt || goto :err
python -m pytest -q || goto :err
python -m PyInstaller --noconfirm --onefile --windowed --name KreskoFix ^
  --collect-binaries zxingcpp --collect-data sv_ttk --version-file "%~dp0version_info.txt" ^
  --exclude-module matplotlib --exclude-module scipy --exclude-module pandas --exclude-module pytest ^
  --distpath dist --workpath build --specpath build kreskofix.py || goto :err
copy /y LICENSE dist\LICENSE.txt >nul
copy /y docs\LICENCJE_ZEWNETRZNE.md dist\ >nul
echo.
echo Gotowe: dist\KreskoFix.exe
pause
exit /b 0
:err
echo BLAD budowania.
pause
exit /b 1
