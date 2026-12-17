@echo off
call "%~dp0python.bat"
chcp 65001 >nul
cd /d "%~dp0.."
set "RAIZ=%CD%\"
call otros\leer_ajustes.bat || goto fin
echo Corre las consultas del framework sin GraphDB (con rdflib) sobre los datos reales y sobre
echo datos\%INSTANCIAS%, para ver que den resultados parecidos. Con 1M tarda varios minutos.
echo.
%PY% generador\revision\probar_consultas.py framework datos\ontologia\CURIOCITY.ttl datos\reales
%PY% generador\revision\probar_consultas.py framework datos\ontologia\CURIOCITY.ttl datos\%INSTANCIAS%
:fin
pause
