@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Sanal ortam olusturuluyor...
  py -3.13 -m venv .venv || python -m venv .venv
  if errorlevel 1 goto :err
)
echo [2/3] Bagimliliklar kuruluyor...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r requirements.txt --quiet
if errorlevel 1 goto :err
echo [3/3] Kurulum tamam. Kullanim:
echo   "%~dp0evren.bat" doctor
echo   "%~dp0evren.bat" candidates
echo   "%~dp0evren.bat" build-image --pilot 1000
echo   "%~dp0web.bat"
exit /b 0
:err
echo Kurulum basarisiz. Python 3.10+ ve internet baglantisi gerekli.
exit /b 1
