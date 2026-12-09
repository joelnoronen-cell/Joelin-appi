@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\pythonw.exe" goto run

echo ============================================================
echo  Shakkinuoli: ensimmäinen käynnistys.
echo  Asennetaan tarvittavat kirjastot, tämä kestää 1-3 minuuttia.
echo ============================================================
echo.

set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if defined PY goto checkver
where python >nul 2>nul
if not errorlevel 1 set "PY=python"
if defined PY goto checkver
goto nopython

:checkver
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
if errorlevel 1 goto nopython

%PY% -m venv .venv
if errorlevel 1 goto venvfail
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto pipfail
echo.
echo Asennus valmis. Käynnistetään ohjelma...

:run
start "" ".venv\Scripts\pythonw.exe" "%~dp0main.py" %*
exit /b 0

:nopython
echo.
echo Python 3.11 tai uudempi puuttuu.
echo Asenna se osoitteesta https://www.python.org/downloads/
echo ja valitse asennuksessa kohta "Add python.exe to PATH".
echo Käynnistä sitten tämä tiedosto uudelleen.
echo.
pause
exit /b 1

:venvfail
echo.
echo Virtuaaliympäristön luonti epäonnistui. Katso virheilmoitus yltä.
pause
exit /b 1

:pipfail
echo.
echo Kirjastojen asennus epäonnistui. Tarkista nettiyhteys ja yritä uudelleen.
echo Poista tarvittaessa kansio .venv ja käynnistä tämä tiedosto uudelleen.
rmdir /s /q ".venv" >nul 2>nul
pause
exit /b 1
