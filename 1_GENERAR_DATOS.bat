@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "RAIZ=%~dp0"
call otros\leer_ajustes.bat || goto error
if /i "%DATOS%"=="reales" (
    echo AJUSTES.txt dice DATOS=reales: no hay nada que generar.
    echo Para generar, poner DATOS=sinteticos y el tamano en TRIPLES.
    pause
    exit /b 0
)
call otros\generar.bat %TRIPLES% || goto error
echo.
echo Listo: datos\sinteticos\%TRIPLES%
pause
exit /b 0

:error
echo.
echo Hubo un error. Revisar que Python y rdflib esten instalados: pip install rdflib
pause
exit /b 1
