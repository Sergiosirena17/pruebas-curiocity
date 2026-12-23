# Guía de uso

Esta guía explica cómo instalar el proyecto, dónde poner los datos, qué ejecutar y cómo leer los resultados. Está pensada para alguien que lo abre por primera vez desde GitHub.

El proyecto tiene dos partes:

- **Generador.** Fabrica datos de prueba (archivos `.ttl`) del tamaño que se pida, con la misma estructura que los datos reales de los museos.
- **Framework de monitoreo.** Carga una colección de `.ttl` en GraphDB, mide carga, consultas, índices, caché y búsqueda de texto, revisa la calidad de los datos y deja todo en un Excel con estadística.

## 1. Requisitos

| Programa | Versión probada | Para qué |
|---|---|---|
| Windows | 10 u 11 | Los `.bat` y `ejecutar.ps1` usan PowerShell y `curl.exe`, que vienen con Windows |
| GraphDB | 10.8 (edición Free) | La base de datos que se mide |
| Python | 3.10 o superior (probado con 3.14) | Generador y análisis estadístico |
| Git | cualquiera | Solo para descargar con `git clone` (opcional) |

GraphDB trae su propio Java. Se descarga de la página de Ontotext; hay que registrarse para recibir la edición Free.

Las librerías de Python se instalan con:

```
pip install rdflib numpy scipy pandas matplotlib openpyxl
```

Si falta alguna de las del análisis, `ejecutar.ps1` la instala sola la primera vez.

## 2. Descargar

Con Git:

```
git clone https://github.com/Sergiosirena17/pruebas-curiocity.git
```

Sin Git: en la página del repositorio, botón **Code**, luego **Download ZIP**, y descomprimir.

Conviene dejar la carpeta en una ruta corta y sin espacios, por ejemplo `C:\pruebas-curiocity`.

## 3. Configurar GraphDB

Abrir `framework\config.json` y cambiar las tres primeras líneas según dónde esté instalado GraphDB:

```json
"graphdb": {
  "bin": "C:\\graphdb\\graphdb-10.8.10\\bin",
  "home": "C:\\graphdb\\home-indexacion",
  "url": "http://localhost:7200",
```

- `bin`: la carpeta `bin` de GraphDB, donde está `graphdb.cmd`.
- `home`: carpeta donde GraphDB guarda sus repositorios. Puede ser cualquiera; si no existe, GraphDB la crea. Conviene usar una distinta de la que se usa para trabajar, porque el framework crea y borra repositorios.
- Las barras van dobles (`\\`).

No hace falta prender GraphDB antes: si está apagado, el framework lo prende.

## 4. Dónde van los datos

```
datos\
├─ ontologia\     la ontología (un .ttl)
├─ reales\        los .ttl de instancias reales
├─ sinteticos\    los generados (se crean solos; no están en GitHub)
└─ linea_base_gaia\  datos de comparación (se crean con el script de la sección 12; no están en GitHub)
```

- **Ontología:** en `datos\ontologia\`. Ya viene `CURIOCITY.ttl`.
- **Datos reales:** en `datos\reales\`. Puede haber cualquier cantidad de `.ttl`. Cada archivo se carga en su propio grafo con nombre, `urn:curiocity:<nombre del archivo>`, así que el nombre importa: `museo_municipal.ttl` queda en `urn:curiocity:museo_municipal`.
- **Otros datos:** cualquier carpeta dentro de `datos\` con `.ttl` sirve. Se elige en `AJUSTES.txt` (sección 5).

Para que las consultas del framework devuelvan resultados, los datos tienen que usar el mismo vocabulario que los actuales: piezas `E22_Man-Made_Object` con `rdfs:label`, `P3_has_note`, `P45_consists_of`, `P55_has_current_location`, producción con `P108_has_produced` y `P14_carried_out_by`, y periodos con `P4_has_time-span`. Las palabras que se buscan en las consultas de texto están en `framework\config.json`, sección `texto`; si los datos son otros, hay que cambiarlas.

## 5. AJUSTES.txt

Es el único archivo que se cambia para el uso normal:

```
DATOS=sinteticos
TRIPLES=1000000
```

| `DATOS` | Qué carga el framework |
|---|---|
| `reales` | `datos\reales` |
| `sinteticos` | `datos\sinteticos\<TRIPLES>`; si no existe, la genera primero |
| el nombre de otra carpeta | esa carpeta dentro de `datos`, por ejemplo `linea_base_gaia\100000` |

`TRIPLES` es el tamaño de los datos generados, sin puntos ni comas: `50000`, `250000`, `1000000`, `2000000`.

## 6. Qué ejecutar

Todo se ejecuta con doble clic. La ventana negra no se debe cerrar mientras corre.

| Archivo | Qué hace | Tiempo aproximado |
|---|---|---|
| `1_GENERAR_DATOS.bat` | Genera los datos sintéticos del tamaño de `TRIPLES` | segundos (1 M en unos 15 s) |
| `2_PROBAR_RAPIDO.bat` | Prueba corta del framework: pocas repeticiones, sin las opciones del formulario ni los rulesets. Sirve para ver que todo funciona | unos 15 min con los reales, 20 a 30 min con 1 M |
| `3_PROBAR_COMPLETO.bat` | Prueba completa: 30 repeticiones y todas las fases. Es la que vale para el informe | 1 h 20 min con los reales; varias horas con 1 M (mejor de noche) |
| `ABRIR_ULTIMO_EXCEL.bat` | Abre el Excel de la última corrida | - |

En `otros\`:

| Archivo | Qué hace |
|---|---|
| `CONTINUAR_CORRIDA_CORTADA.bat` | Retoma la última corrida si se cortó (apagón, reinicio). `AJUSTES.txt` tiene que estar igual que cuando empezó |
| `PROBAR_ESCALA_CURIOCITY.bat` | Prueba de escala con datos generados de CURIOCITY (2 a 50 millones) y la configuración base de GraphDB. Varias horas. Ver sección 9 |
| `PROBAR_ESCALA_WATDIV.bat` | Prueba de escala con WatDiv, de 1 a 100 millones de triples (3 a 4 horas). Ver sección 9 |
| `REVISAR_DATOS_GENERADOS.bat` | Corre las consultas sin GraphDB sobre los reales y sobre los generados |
| `VOLVER_A_APRENDER_PERFIL.bat` | Vuelve a aprender el perfil desde `datos\reales`. Reemplaza los cambios hechos a mano en `perfil.json` (guarda una copia) |

Mientras corre una prueba no conviene usar GraphDB para otra cosa ni dejar abiertos programas pesados (juegos, navegadores con muchas pestañas), porque cambian los tiempos. La fase de frío apaga y prende GraphDB muchas veces.

### Orden recomendado la primera vez

1. `DATOS=reales` y `2_PROBAR_RAPIDO.bat`. Si termina y abre el Excel, la instalación está bien.
2. `DATOS=sinteticos`, `TRIPLES=100000` y `2_PROBAR_RAPIDO.bat`. Revisar la hoja `Calidad_datos`.
3. Las corridas completas para el informe, una por carga: por ejemplo los reales, 250 000 y 1 000 000.

## 7. Qué resultados esperar

Cada corrida deja una carpeta en `resultados\` con la fecha, el modo y los datos usados, por ejemplo `2026-12-02_1040_rapido_sint_1M`. Dentro:

| Archivo o carpeta | Contenido |
|---|---|
| `Monitoreo_<corrida>.xlsx` | El Excel principal, con lo fundamental |
| `Monitoreo_<corrida>_detalle.xlsx` | Toda la estadística y cada medición, para quien quiera revisar a fondo |
| `graficos\` | Los gráficos de cajas en PNG |
| `crudo\` | Cada medición en CSV |
| `calidad\` | Resultados de las consultas de calidad, de la carga y de los reales |
| `consultas\` | Las consultas tal como se ejecutaron |
| `espacio.csv` | Disco de cada repositorio, total y por estructura (tripletas, contexto, lista de predicados, literales, Lucene...) |
| `log_ultima_corrida.txt` (en `resultados\`) | Todo lo que salió en la ventana |

En la ventana se ve el avance por fases (`== preparar`, `== caliente`...). Las líneas con `!` en amarillo son avisos; la corrida sigue.

## 8. Cómo leer el Excel principal

La primera hoja, **Resumen**, tiene los datos de la corrida, una tabla de resultados clave y los enlaces a las demás hojas. Para el informe suele bastar con el Resumen y las hojas de los temas que interesen.

### Calidad_datos

Compara la carga de la corrida con los datos reales, dividiendo todo por el número de piezas para que cargas de distinto tamaño se puedan comparar. Arriba hay una frase con el veredicto.

| Indicador | Qué debería salir con datos bien generados |
|---|---|
| Clases usadas / propiedades usadas | Las mismas que en los reales |
| Propiedades distintas por pieza | Casi el mismo número |
| Enlaces a objetos sin tipo | 0 (si no, hay enlaces a cosas que no existen) |
| Cobertura de propiedades en las piezas | Diferencia de pocos puntos |
| Clases y propiedades con la misma proporción | La gran mayoría, dentro de ±15 % |
| Consultas que dan resultados | Todas las que dan resultados con los reales |
| Consultas proporcionales | La mayoría; ver la nota de abajo |

La tabla de consultas compara el resultado de cada consulta con el que da sobre los datos reales. "Razón por pieza" cerca de 1 quiere decir que crece igual que las piezas. Algunas no deben crecer así y no es un error:

- Las que cuentan cosas compartidas (materiales, autores) crecen menos, porque se reutilizan.
- Las que tienen `LIMIT` dan siempre lo mismo.
- Las que tienen uno o dos resultados en los reales varían mucho por azar.
- P11 cuenta etiquetas en inglés de la ontología, que no dependen de los datos.

Si la corrida usa los datos reales, la hoja lo dice y todo coincide consigo mismo.

### Índices

Cada repositorio tiene un índice apagado y se compara contra la referencia en la consulta que ese índice debería afectar.

- **Razón sin/con:** 1 = el índice no cambia nada; 2 = sin el índice la consulta tarda el doble.
- **IC95:** el intervalo de esa razón. Si incluye el 1, el efecto no está claro.
- **p (Holm):** valor p corregido por hacer muchas pruebas. **Significativo = Sí** cuando es menor que 0.05.
- **Efecto:** tamaño del efecto (despreciable, pequeño, mediano, grande). Una diferencia puede ser significativa y aun así pequeña.

### Texto

Compara las tres formas de buscar texto: `FILTER CONTAINS` (recorre todos los textos), el conector Lucene y el índice FTS de GraphDB, en caliente y en frío. La razón Lucene/FILTER menor que 1 quiere decir que Lucene es más rápido.

### Frio_vs_caliente y Cache_paginas

- **Frío:** GraphDB reiniciado antes de cada medición. La razón frío/caliente dice cuánto cuesta la primera consulta después de prender.
- **Caché reducida:** GraphDB con 1 MB de caché de páginas. Muestra qué consultas dependen de la memoria.

### Complejidad

Tiempo de las consultas de complejidad baja (B), media (M) y alta (A), con media, desviación estándar, mediana e intervalo de confianza. Kruskal-Wallis dice si los tres niveles son distintos entre sí.

### Opciones y Rulesets

- **Opciones:** un repositorio por cada opción del formulario de GraphDB, con la carga, el disco y la escritura en veces la referencia (`× ref.`). También muestra si cambian las respuestas de algunas consultas (`Resp.`), por ejemplo al cambiar el ruleset.
- **Rulesets:** cuánto tarda la carga completa con cada ruleset de inferencia y cuántas sentencias deduce.

### Gráficos, Dataset y Metodología

Los gráficos de cajas de los tiempos, la descripción de la carga (archivos, MB, triples, piezas) y cómo se obtuvo cada número.

### Espacio

Cuánto ocupa cada repositorio en disco y cuánto agrega cada índice (la diferencia con el mismo repositorio sin ese índice). Se mide después de reiniciar el repositorio, cuando GraphDB ya escribió todo en disco; recién cargado, el disco aparece hasta tres veces más chico.

### El Excel de detalle

Tiene la normalidad de cada grupo (Shapiro-Wilk), las estadísticas descriptivas completas, todas las pruebas de hipótesis, la estabilidad de la corrida, las comparaciones por pares y cada medición cruda. Se usa para revisar o para responder preguntas puntuales. La primera hoja tiene el índice.

## 8b. Análisis entre cargas (para el artículo)

Junta todas las corridas completas de `resultados\` y compara cada estrategia con su línea base, consulta por consulta, como en los estudios de diseño físico con TPC-H:

```
py framework\analisis_paper.py
```

También corre solo al final de la prueba de escala (fase `comparar`). Deja `resultados\analisis_paper\` con:

| Archivo | Contenido |
|---|---|
| `Analisis_paper.xlsx` | Por consulta: media, DE, DE relativa, diferencia %, Wilcoxon pareado por corrida y p ajustado (Holm). Conteo de consultas que mejoran, no cambian o empeoran; tendencia entre cargas (desde qué carga conviene cada índice o si estorba); espacio; correlaciones; normalidad y atípicos; y las figuras |
| `figuras\` | Las figuras en PNG (300 ppp) y PDF |
| `figuras_en\` | Las mismas figuras con los textos en inglés, para el paper |
| `datos\mediciones.csv` | Una fila por consulta y corrida |
| `pares.csv` | Línea base y estrategia lado a lado, por iteración |
| `analisis_paper.ipynb` | El mismo análisis como notebook para Colab: subir los CSV de `datos\` y ejecutar todo |

## 9. Pruebas de escala (opcional)

### Con datos de CURIOCITY

Doble clic en `otros\PROBAR_ESCALA_CURIOCITY.bat`. Genera los datos que falten (2, 5, 10, 20 y 50 millones de triples, unos 14 GB en `datos\sinteticos`) y los carga con la configuración base de GraphDB, sin cambiar la memoria. Hasta 10 millones prueba todas las variantes de índices; después, solo la referencia, hasta que la carga falle o pase de 3 horas. La consulta A2 se mide 3 veces por tamaño y no en las rondas, porque tarda demasiado. Los tamaños y repeticiones están en `framework\config_escala_curiocity.json`.

### Con WatDiv

Mide hasta dónde soporta GraphDB, cargando de 1 a 100 millones de triples de WatDiv, un benchmark de estrés para almacenes RDF. No viene en GitHub porque ocupa unos 15 GB.

1. Descargar `watdiv.100M.tar.bz2` (unos 630 MB) desde la página de WatDiv de la Universidad de Waterloo (dsg.uwaterloo.ca/watdiv).
2. Partirlo en piezas de unos 250 000 triples:

   ```
   python framework\preparar_datos_grandes.py watdiv.100M.tar.bz2 datos\watdiv
   ```

3. Doble clic en `otros\PROBAR_ESCALA_WATDIV.bat`. GraphDB corre con 12 GB de memoria durante esta prueba (`escala.heap` en `config.json`); con menos memoria, bajar ese valor y `escala.tamanos_millones`.

## 10. El generador

### Cómo funciona

1. `generador\aprender_perfil.py` lee los datos reales y anota, para cada clase, qué propiedades tiene cada instancia, con qué probabilidad, a qué clase apunta cada relación y si el objeto se crea nuevo o se reutiliza. Lo guarda en `generador\perfil\perfil.json`. Los textos y valores reales quedan en `valores.json`.
2. `generador\generar_ttl.py` lee el perfil y escribe los `.ttl` del tamaño pedido, con los mismos nombres de archivo que los reales.

`1_GENERAR_DATOS.bat` hace las dos cosas. El paso 1 solo se ejecuta si todavía no hay perfil, para no borrar cambios hechos a mano.

### Cambiar el perfil a mano

`perfil.json` se puede editar con cualquier editor:

- `peso` de una clase: cuántas unidades empiezan en esa clase (más piezas, menos materiales sueltos...).
- `prob` de una propiedad: qué parte de las instancias la tiene.
- `modos`: si el objeto se crea nuevo o se reutiliza, y a qué clase apunta.
- `proporcion` de un archivo: qué parte de los triples va a ese archivo.

Después de editarlo hay que borrar la carpeta `datos\sinteticos\<tamaño>` y volver a generar.

`generador\relaciones.xlsx` muestra lo mismo en una tabla. La columna `en_ontologia` dice si la ontología permite cada relación para esa clase, y `que_pasa` explica los casos marcados con NO.

### Comandos sin los .bat

Desde la carpeta principal:

```
python generador\aprender_perfil.py --datos datos\reales --mapa generador\mapa_sharon\generation_map.json --salida generador\perfil
python generador\generar_ttl.py --perfil generador\perfil --datos datos\reales --triples 1000000 --salida datos\sinteticos\1000000
```

## 11. Revisar datos sin GraphDB

Estos dos scripts usan rdflib y no necesitan GraphDB. Se ejecutan desde la carpeta principal.

Estructura (clases, propiedades, errores de tipo, cobertura de las piezas). Los archivos de cada grupo van separados por comas:

```
python generador\revision\validar_sintetico.py datos\ontologia\CURIOCITY.ttl REALES=datos\reales\digital.ttl,datos\reales\museo_municipal.ttl,datos\reales\museo_recoleta.ttl,datos\reales\museo_santa_catalina.ttl,datos\reales\periodos.ttl SINT=datos\sinteticos\100000\museo_municipal.ttl,datos\sinteticos\100000\museo_recoleta.ttl
```

Consultas del framework (las que no necesitan grafos con nombre):

```
python generador\revision\probar_consultas.py framework datos\ontologia\CURIOCITY.ttl datos\reales
python generador\revision\probar_consultas.py framework datos\ontologia\CURIOCITY.ttl datos\sinteticos\100000
```

Con más de 250 000 triples tardan varios minutos y usan mucha memoria. Para revisar basta con 100 000.

## 12. Comparar con la línea base estilo GAIA

`generador\comparacion\linea_base_gaia.py` genera datos solo a partir de la ontología, como lo hace GAIA (ver `docs\COMPARACION_Y_ESTADO_DEL_ARTE.md`):

```
python generador\comparacion\linea_base_gaia.py --ontologia datos\ontologia\CURIOCITY.ttl --datos datos\reales --triples 100000 --salida datos\linea_base_gaia\100000
```

Después se pueden pasar por los dos scripts de la sección 11. Cargarlos en GraphDB con inferencia no es recomendable: ver el documento de comparación.

## 13. Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| `No encuentro GraphDB en ...` | La ruta `bin` de `framework\config.json` está mal |
| GraphDB no prende en 4 minutos | Otro GraphDB ya usa el puerto 7200, o falta memoria. Cerrar el otro o reiniciar |
| `Falta Python 3` | Instalar Python y marcar "Add python.exe to PATH" |
| `Python was not found` al usar `python` | Windows desvió el comando a la tienda. Usar `py` en su lugar; los .bat y el framework ya lo hacen solos |
| `ModuleNotFoundError: No module named 'rdflib'` | `pip install rdflib` |
| `IndexError` al correr un script de Python | Faltan los argumentos; ver los comandos de esta guía |
| Todas las consultas dan 0 | Los datos no usan el vocabulario de la sección 4, o las palabras de búsqueda de `config.json` no existen en ellos |
| El Excel no se abre con `ABRIR_ULTIMO_EXCEL.bat` | La última corrida se cortó antes de la fase Excel. Usar `otros\CONTINUAR_CORRIDA_CORTADA.bat` |
| Quedaron repositorios `auto_*` en GraphDB | Una corrida se cortó antes de la fase limpiar. Se pueden borrar desde el Workbench; la próxima corrida también los reemplaza |
