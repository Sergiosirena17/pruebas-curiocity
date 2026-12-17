@echo off
call "%~dp0python.bat"
if not exist "generador\perfil\perfil.json" (
    echo === Aprendiendo el perfil de los datos reales ===
    %PY% generador\aprender_perfil.py --datos datos\reales --mapa generador\mapa_sharon\generation_map.json --salida generador\perfil || exit /b 1
    %PY% generador\resumen_perfil.py generador\perfil\perfil.json generador\relaciones.csv datos\ontologia\CURIOCITY.ttl || exit /b 1
)
echo === Generando %1 triples en datos\sinteticos\%1 ===
%PY% generador\generar_ttl.py --perfil generador\perfil --datos datos\reales --triples %1 --salida datos\sinteticos\%1 || exit /b 1
exit /b 0
