@echo off
call "%~dp0python.bat"
chcp 65001 >nul
cd /d "%~dp0.."
echo Vuelve a aprender generador\perfil\perfil.json desde datos\reales.
echo Los cambios hechos a mano en perfil.json se reemplazan (se guarda una copia en perfil_anterior.json).
echo Cerrar esta ventana para cancelar, o
pause
if exist "generador\perfil\perfil.json" copy /y "generador\perfil\perfil.json" "generador\perfil\perfil_anterior.json" >nul
%PY% generador\aprender_perfil.py --datos datos\reales --mapa generador\mapa_sharon\generation_map.json --salida generador\perfil || goto error
%PY% generador\resumen_perfil.py generador\perfil\perfil.json generador\relaciones.csv datos\ontologia\CURIOCITY.ttl || goto error
echo.
echo Listo. Para usar el perfil nuevo, borrar la carpeta datos\sinteticos\<tamano> y volver a generar.
pause
exit /b 0

:error
echo Hubo un error.
pause
exit /b 1
