@echo off
rem HIRED indito: elinditja a szervert, es megnyitja a feluletet a bongeszoben.
rem Az ablakot hagyd nyitva, amig hasznalod; bezarasa leallitja a szervert.
title HIRED
cd /d "%~dp0"

rem Asztali "HIRED" ikon: ha meg nincs (vagy elavult helyre mutat), letrehozzuk. Hiba eseten csendben kihagyja.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0asztali_ikon.ps1" -Quiet


rem OmniRoute (AI-gateway): csak akkor kell, ha a .env-ben be van allitva (OMNIROUTE_BASE_URL).
rem A gep ujrainditasa utan nem fut, ezert ha nem figyel a portja, kulon (kis meretu) ablakban
rem elinditjuk, es megvarjuk, amig kesz. Azt az ablakot hagyd nyitva, az maga a gateway.
if not exist ".env" goto omniroute_done
rem Ha masik mod van kivalasztva (pl. a tanari univerzalis kulcs: HIRED_API_KEY), nem kell az OmniRoute.
findstr /r /c:"^HIRED_LLM=omniroute" ".env" >nul 2>nul
if not errorlevel 1 goto omniroute_needed
findstr /r /c:"^HIRED_LLM=api" /c:"^HIRED_LLM=claude" /c:"^HIRED_LLM=mock" /c:"^HIRED_API_KEY=..*" ".env" >nul 2>nul
if not errorlevel 1 goto omniroute_done
:omniroute_needed
findstr /r /c:"^OMNIROUTE_BASE_URL=..*" ".env" >nul 2>nul
if errorlevel 1 goto omniroute_done
call :port_open 20128
if not errorlevel 1 goto omniroute_done
where omniroute >nul 2>nul
if errorlevel 1 (
    echo.
    echo FIGYELEM: a .env az OmniRoute-ot hasznalna, de az "omniroute" parancs nincs telepitve.
    echo Telepites: npm install -g omniroute   ^(utana: omniroute serve, es allitsd be a szolgaltatokat^)
    echo Vagy torold az OMNIROUTE_ sorokat a .env-bol: ekkor a HIRED mock modban indul.
    echo.
    pause
    goto omniroute_done
)
echo OmniRoute (AI-gateway) inditasa kulon ablakban...
start "OmniRoute" /min /d "%USERPROFILE%" cmd /k omniroute serve --no-open
powershell -NoProfile -Command "for ($i = 0; $i -lt 90; $i++) { try { (New-Object Net.Sockets.TcpClient).Connect('127.0.0.1', 20128); exit 0 } catch { Start-Sleep -Seconds 1 } }; exit 1"
if errorlevel 1 (
    echo FIGYELEM: az OmniRoute 90 masodperc alatt sem indult el. Nezd meg az "OmniRoute" ablakot.
) else (
    echo OmniRoute fut.
)
:omniroute_done

rem Ha a szerver mar fut, csak a bongeszot nyitjuk meg. (Ha a port-ellenorzes barmiert
rem elbukik, ugy vesszuk, hogy nem fut - korabban ilyenkor tevesen "mar fut"-ot hitt, es kilepett.)
call :port_open 8000
if not errorlevel 1 (
    echo A HIRED mar fut, csak a feluletet nyitom meg.
    echo Ha kozben valtozott a .env ^(pl. uj kulcs^), zard be a "HIRED" ablakot, es inditsd ujra ezt a fajlt.
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0open_hired.ps1"
    timeout /t 8 >nul
    exit /b
)

where uv >nul 2>nul
if errorlevel 1 (
    echo Az "uv" nincs telepitve vagy nincs a PATH-ban. Telepites: https://docs.astral.sh/uv/
    pause
    exit /b 1
)

rem Python valasztasa:
rem - Ha mar van mukodo .venv, nem nyulunk hozza (korabban az indito torolte a csapattars
rem   "uv sync"-kel letrehozott .venv-jet, mert az nem a gepre telepitett Pythonnal keszult).
rem - Uj .venv-hez a gepre telepitett, alairt Pythont hasznaljuk, mert a Windows intelligens
rem   alkalmazasvezerlese letilthatja az uv sajatjat. Kivetel a Microsoft Store-os Python
rem   (WindowsApps): azt nem lehet a .venv-be masolni (os error 6000), ezert ott, es ha nincs
rem   telepitett Python, az uv sajat Pythonja jon.
set UV_LINK_MODE=copy
if exist ".venv\Scripts\python.exe" goto python_done
set "SYSPY="
set UV_PYTHON_PREFERENCE=only-system
for /f "delims=" %%p in ('uv python find --system 2^>nul') do set "SYSPY=%%p"
if not defined SYSPY goto python_managed
echo "%SYSPY%" | findstr /i "WindowsApps" >nul
if errorlevel 1 goto python_done
:python_managed
echo Nincs hasznalhato, telepitett Python - az uv sajat Pythonjat hasznalom.
set UV_PYTHON_PREFERENCE=managed
:python_done

rem A hatterben megvarjuk, amig a szerver valaszol, es akkor nyitjuk meg a feluletet
rem kulon alkalmazasablakban (cimsor nelkul), lasd open_hired.ps1.
start "" /min powershell -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "%~dp0open_hired.ps1" -WaitForServer

echo HIRED indul... A felulet: http://hired.localhost:8000
echo Leallitas: zard be ezt az ablakot, vagy nyomj Ctrl+C-t.
echo.
uv run python -m uvicorn hired.server:app --port 8000

echo.
echo A szerver leallt.
pause
exit /b

rem Figyel-e valami a megadott porton? 0 = igen; minden mas (hiba is) = nem.
:port_open
powershell -NoProfile -Command "try { (New-Object Net.Sockets.TcpClient).Connect('127.0.0.1', %1); exit 0 } catch { exit 1 }" >nul 2>nul
exit /b %errorlevel%
