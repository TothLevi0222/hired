@echo off
rem Asztali "HIRED" ikon letrehozasa erre a mappara (a start_hired.bat elso inditaskor magatol is megcsinalja).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0asztali_ikon.ps1"
pause
