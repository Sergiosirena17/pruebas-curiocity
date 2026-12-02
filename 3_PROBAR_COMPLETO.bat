@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "RAIZ=%~dp0"
call otros\leer_ajustes.bat || goto error
if /i not "%DATOS%"=="reales" if not exist "datos\sinteticos\%TRIPLES%\*.ttl" (
    call otros\generar.bat %TRIPLES% || goto error
)
echo.
echo Prueba completa con datos\%INSTANCIAS%  (30 repeticiones, todas las fases). Tarda horas.
echo No cerrar esta ventana. Si se corta: otros\CONTINUAR_CORRIDA_CORTADA.bat
echo.
powershell -ExecutionPolicy Bypass -Command "& '%~dp0framework\ejecutar.ps1' -instancias '%INSTANCIAS%' -etiqueta '%ETIQUETA%' *>&1 | Tee-Object -FilePath '%~dp0resultados\log_ultima_corrida.txt'"
echo.
echo Terminado. Para ver el Excel: ABRIR_ULTIMO_EXCEL.bat
pause
exit /b 0

:error
echo.
echo Hubo un error. Revisar AJUSTES.txt y que Python este instalado.
pause
exit /b 1
