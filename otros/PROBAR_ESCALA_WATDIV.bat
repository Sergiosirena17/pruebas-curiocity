@echo off
chcp 65001 >nul
cd /d "%~dp0.."
set "RAIZ=%CD%\"
echo Prueba de escala con WatDiv (1M a 100M triples) + datos reales. Tarda 3-4 horas.
echo No cerrar esta ventana.
powershell -ExecutionPolicy Bypass -Command "& '%RAIZ%framework\ejecutar.ps1' -fases 'preparar,escala,limpiar,excel' -instancias 'reales' -etiqueta 'escala' *>&1 | Tee-Object -FilePath '%RAIZ%resultados\log_escala.txt'"
pause
