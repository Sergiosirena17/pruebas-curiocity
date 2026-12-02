@echo off
set "DATOS="
set "TRIPLES="
for /f "usebackq eol=# tokens=1,2 delims== " %%a in ("%RAIZ%AJUSTES.txt") do set "%%a=%%b"
if /i "%DATOS%"=="reales" (
    set "INSTANCIAS=reales"
    set "ETIQUETA=reales"
    exit /b 0
)
if /i not "%DATOS%"=="sinteticos" (
    set "INSTANCIAS=%DATOS%"
    set "ETIQUETA=%DATOS:\=_%"
    exit /b 0
)
if "%TRIPLES%"=="" (
    echo Falta TRIPLES en AJUSTES.txt
    exit /b 1
)
set "INSTANCIAS=sinteticos\%TRIPLES%"
set /a "_M=%TRIPLES% %% 1000000", "_K=%TRIPLES% %% 1000", "_NM=%TRIPLES% / 1000000", "_NK=%TRIPLES% / 1000"
if "%_M%"=="0" (set "ETIQUETA=sint_%_NM%M") else if "%_K%"=="0" (set "ETIQUETA=sint_%_NK%k") else (set "ETIQUETA=sint_%TRIPLES%")
exit /b 0
