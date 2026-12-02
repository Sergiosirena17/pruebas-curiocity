@echo off
chcp 65001 >nul
cd /d "%~dp0.."
set "RAIZ=%CD%\"
call otros\leer_ajustes.bat || goto error
echo Continua la ultima corrida de resultados\ con datos\%INSTANCIAS%. No cerrar esta ventana.
echo (AJUSTES.txt tiene que tener los mismos datos que cuando empezo la corrida)
powershell -ExecutionPolicy Bypass -Command "& '%RAIZ%framework\ejecutar.ps1' -fases 'preparar,escala,opciones,caliente,cache,frio,rulesets,limpiar,excel' -continuar -corrida ultima -instancias '%INSTANCIAS%' *>&1 | Tee-Object -FilePath '%RAIZ%resultados\log_continuar.txt'"
pause
exit /b 0

:error
pause
exit /b 1
