@echo off
rem Univerzalis API-kulcs (pl. a tanartol) beallitasa es kiprobalasa.
rem Bekeri a kulcsot (gepeles kozben nem latszik), kitalalja a szolgaltatot es a modellt,
rem elesben kiprobalja, es ha mukodik, beirja a .env-be (a regit .env.bak-kent megtartja).
rem
rem Hasznalat:
rem   kulcs_beallitas.bat                      alap
rem   kulcs_beallitas.bat --teljes             + teljes probafutas a demoadatokkal (ajanlott)
rem   kulcs_beallitas.bat --cim https://.../v1 ha a tanar adott cimet (base URL) is
rem   kulcs_beallitas.bat --modell gpt-4o      ha a tanar megmondta, melyik modell
title HIRED - kulcs beallitasa
cd /d "%~dp0"
chcp 65001 >nul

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

uv run python -m hired.keycheck %*
echo.
pause
