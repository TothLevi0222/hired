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

rem Telepitett Python, ha van megfelelo; kulonben az uv sajatja (lasd start_hired.bat).
set UV_PYTHON_PREFERENCE=only-system
uv python find --system >nul 2>nul
if errorlevel 1 set UV_PYTHON_PREFERENCE=managed

uv run python -m hired.keycheck %*
echo.
pause
