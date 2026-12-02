@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "RAIZ=%~dp0"
call otros\leer_ajustes.bat || goto error
if /i not "%DATOS%"=="reales" if not exist "datos\sinteticos\%TRIPLES%\*.ttl" (
    call otros\generar.bat %TRIPLES% || goto error
)
echo.
echo Prueba rapida con datos\%INSTANCIAS%  (pocas repeticiones, sin opciones del formulario ni rulesets)
echo No cerrar esta ventana.
echo.
powershell -ExecutionPolicy Bypass -Command "& '%~dp0framework\ejecutar.ps1' -rapido -fases 'preparar,caliente,cache,frio,limpiar,excel' -instancias '%INSTANCIAS%' -etiqueta '%ETIQUETA%' *>&1 | Tee-Object -FilePath '%~dp0resultados\log_ultima_corrida.txt'"
echo.
echo Terminado. Para ver el Excel: ABRIR_ULTIMO_EXCEL.bat
pause
exit /b 0

:error
echo.
echo Hubo un error. Revisar AJUSTES.txt y que Python este instalado.
pause
exit /b 1
