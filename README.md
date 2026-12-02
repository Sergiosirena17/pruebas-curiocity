# Pruebas CURIOCITY

Generador de datos de prueba y framework de monitoreo de GraphDB para la ontología CURIOCITY (CIDOC-CRM, museos de Arequipa).

- El **generador** aprende de los datos reales cómo es cada clase (qué propiedades tiene, con qué probabilidad, a qué apunta) y escribe archivos `.ttl` del tamaño que se pida con esa misma estructura.
- El **framework** carga los `.ttl` en GraphDB, mide carga, consultas, índices, caché y búsqueda de texto con 30 repeticiones, revisa si los datos se parecen a los reales y deja los resultados en un Excel con estadística.

## Uso rápido

1. Instalar GraphDB 10.8 y Python 3.10 o superior, y luego `pip install rdflib numpy scipy pandas matplotlib openpyxl`.
2. Poner la ruta de GraphDB en `framework\config.json`.
3. Elegir los datos en `AJUSTES.txt` (`DATOS=reales` o `DATOS=sinteticos` con `TRIPLES=1000000`).
4. Doble clic en `2_PROBAR_RAPIDO.bat`, y al terminar en `ABRIR_ULTIMO_EXCEL.bat`.

| Archivo | Qué hace |
|---|---|
| `1_GENERAR_DATOS.bat` | Genera los datos sintéticos |
| `2_PROBAR_RAPIDO.bat` | Prueba corta del framework |
| `3_PROBAR_COMPLETO.bat` | Prueba completa, la que vale para el informe |
| `ABRIR_ULTIMO_EXCEL.bat` | Abre el Excel de la última corrida |

## Documentos

- [Guía de uso](docs/GUIA_DE_USO.md): instalación, dónde van los datos, qué ejecutar y cómo leer los resultados.
- [Comparación y estado del arte](docs/COMPARACION_Y_ESTADO_DEL_ARTE.md): otros generadores de datos RDF y comparación del nuestro con una línea base al estilo GAIA.

## Carpetas

```
AJUSTES.txt          qué datos usar y de qué tamaño
datos\               ontología, datos reales y los generados
generador\           aprender_perfil.py, generar_ttl.py, perfil editable y revisión de datos
framework\           ejecutar.ps1, config.json, analizar_excel.py y las consultas SPARQL
otros\               continuar una corrida, prueba de escala, revisar datos, reaprender el perfil
resultados\          una carpeta por corrida
docs\                guía y comparación
```

Los datos generados y los resultados no se suben al repositorio: se crean al ejecutar.
