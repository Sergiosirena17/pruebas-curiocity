@echo off
cd /d "%~dp0"
set "U="
for /f "delims=" %%d in ('dir /b /ad /o-d resultados 2^>nul') do if not defined U set "U=%%d"
if not defined U (
    echo Todavia no hay corridas en resultados\
    pause
    exit /b 0
)
set "X="
for %%f in ("resultados\%U%\Monitoreo_*.xlsx") do echo %%~nf| findstr /e /i "_detalle" >nul || set "X=%%f"
if not defined X (
    echo La corrida resultados\%U% todavia no tiene Excel ^(quizas sigue corriendo o se corto^).
    pause
    exit /b 0
)
start "" "%X%"
