@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "HERE=%~dp0"
echo Building My Doh Dictionary (native tkinter, M3 rounded)...

python -m PyInstaller --noconfirm --clean --onefile --noconsole ^
  --uac-admin ^
  --runtime-tmpdir data ^
  --icon "%HERE%icon.ico" ^
  --add-data "%HERE%langs;langs" ^
  --add-data "%HERE%icon.ico;." ^
  --add-data "%HERE%icon.png;." ^
  --exclude-module PIL ^
  --exclude-module hashlib ^
  --exclude-module _hashlib ^
  --exclude-module importlib.metadata ^
  --exclude-module email ^
  --exclude-module urllib ^
  --name "MyDohDictionary" main.py

echo.
if exist "dist\MyDohDictionary.exe" (
  echo Build OK. Copying to MDD folder...
  copy /Y "dist\MyDohDictionary.exe" "..\" >nul
  echo Done: MDD\MyDohDictionary.exe
) else (
  echo Build FAILED.
)
pause
