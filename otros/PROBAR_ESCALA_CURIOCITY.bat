@echo off
chcp 65001 >nul
cd /d "%~dp0.."
set "RAIZ=%CD%\"
echo Prueba de escala con datos generados de CURIOCITY (2, 5, 10, 20 y 50 millones) y la configuracion base de GraphDB.
echo Genera los datos que falten. Tarda varias horas. No cerrar esta ventana.
powershell -ExecutionPolicy Bypass -Command "& '%RAIZ%framework\ejecutar.ps1' -config '%RAIZ%framework\config_escala_curiocity.json' -etiqueta 'escala_curiocity' *>&1 | Tee-Object -FilePath '%RAIZ%resultados\log_escala_curiocity.txt'"
pause
