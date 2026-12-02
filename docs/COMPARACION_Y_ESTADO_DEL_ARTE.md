# Comparación y estado del arte

Este documento resume qué generadores de datos RDF existen, en qué se diferencia el nuestro y cómo se comparó con un generador genérico publicado (GAIA).

## 1. Por qué hacen falta datos sintéticos

Para medir cómo se comporta GraphDB con cargas pequeña, mediana y grande hacen falta datos de distintos tamaños. Los datos reales de los tres museos tienen 486 piezas y unos 22 000 triples, que es poco para ver el efecto de los índices o de la caché. Copiar los mismos datos varias veces no sirve, porque las consultas encontrarían duplicados exactos y los índices se comportarían distinto que con datos variados.

Un generador útil para este trabajo tiene que cumplir tres cosas:

1. Producir el tamaño que se pida.
2. Respetar la ontología (CIDOC-CRM y las extensiones del proyecto).
3. Parecerse a los datos reales, para que las consultas del monitoreo encuentren resultados y las mediciones digan algo sobre el uso real.

## 2. Generadores existentes

| Generador | Ontología | Cómo genera | Limitación para este trabajo |
|---|---|---|---|
| LUBM (Guo, Pan y Heflin, 2005) | Su propia ontología de universidades (univ-bench) | Universidades con departamentos, profesores, estudiantes y cursos, en cantidades y rangos definidos por el benchmark | Solo sirve para su ontología |
| BSBM (Bizer y Schultz, 2009) | Su propio esquema de comercio electrónico | Productos, ofertas y reseñas, escalables a cualquier tamaño | Solo sirve para su esquema |
| SP²Bench (Schmidt et al., 2009) | Bibliografía al estilo DBLP | Imita distribuciones medidas en DBLP real (autores por artículo, citas, años) | Solo sirve para bibliografía |
| WatDiv (Aluç et al., 2014) | Su propio esquema (usuarios, productos, sitios) | Datos y consultas muy variados, pensados para estresar almacenes RDF | Esquema propio. Lo usamos en la prueba de escala, no como datos del museo |
| GAIA (Raynaud, Amir y Haque, 2016) | Cualquier ontología OWL | Lee la ontología, da valores al azar a las propiedades de datos y enlaza cada propiedad de objeto con probabilidad fija de 0.4 | No mira datos reales: valores inventados y relaciones elegidas por igual entre todas las permitidas |

Los cuatro primeros son benchmarks completos (datos y consultas), pero cada uno está atado a su propio esquema. GAIA es el único de la lista que acepta cualquier ontología, que es lo que pidió la profesora para el proyecto. SP²Bench es el antecedente más cercano a nuestra idea: no reparte los datos al azar, sino imitando distribuciones medidas en datos reales.

### GAIA en detalle

GAIA fue desarrollado en el laboratorio LIRIS de Lyon, dentro del proyecto CEDAR, y está publicado como un `.jar` de Java con interfaz gráfica. El usuario carga la ontología y dice cuántas instancias quiere de cada clase. El programa:

1. Extrae clases, propiedades de datos y de objeto, dominios, rangos y la jerarquía de clases y propiedades.
2. Para cada instancia, da un valor al azar a cada propiedad de datos de su clase o de sus superclases, según el tipo (texto, entero, decimal).
3. Para cada propiedad de objeto, sortea un número entre 0 y 1. Si sale 0.4 o menos, crea una instancia nueva de la clase del rango y la enlaza, mientras queden instancias por crear de esa clase.

Los autores eligieron el 0.4 probando valores entre 10 % y 100 %. También reconocen que GAIA no respeta restricciones como `someValuesFrom` ni hace razonamiento.

Lo que hacen los scripts de Sharon (analizador y mapeador de la ontología, más pesos por clase) corresponde a los pasos 1 y 2 de GAIA. Nuestro generador parte del mismo análisis de la ontología, pero reemplaza el paso 3.

## 3. Qué cambia en nuestro generador

En vez de decidir las relaciones con una probabilidad fija, las aprende de los datos reales:

| Aspecto | GAIA | Nuestro generador |
|---|---|---|
| Qué propiedades lleva cada clase | Todas las que permite la ontología, incluidas las heredadas (88 para una pieza) | Las que se usan en los datos reales (10 por pieza) |
| Probabilidad de cada relación | 0.4 para todas | La observada: 100 % título, 100 % material, 5.4 % digitalización... |
| Objetos compartidos | Siempre crea uno nuevo | Distingue lo que se comparte (un material, una sala) de lo que es propio de cada pieza (su producción, su identificador) |
| Valores | Al azar según el tipo | Tomados de los datos reales; los números varían ±15 % y los códigos se hacen únicos |
| Qué necesita | Solo la ontología | La ontología y algunas instancias de ejemplo |
| Se puede editar | Cantidad por clase | Cantidad por clase y probabilidad de cada relación, en `perfil.json` |

El costo de este enfoque es que necesita datos de ejemplo. Para una clase sin ninguna instancia real (eventos, sitios, comida), no puede generar nada. Ahí un enfoque como el de GAIA sería el complemento natural.

## 4. Cómo se comparó

No se usó el programa original de GAIA. Se reimplementó el algoritmo publicado en el artículo (`generador\comparacion\linea_base_gaia.py`), con estas decisiones:

- Las mismas 19 clases que aparecen en los datos reales, con la misma cantidad relativa de instancias. Esto favorece a GAIA, que en la práctica no sabría qué clases usar.
- Valores al azar por tipo y probabilidad de enlace de 0.4, como en el artículo.
- Enlaces solo hacia instancias de las clases generadas (o sus subclases) que todavía tengan cupo.

Se compararon tres conjuntos de datos con la misma ontología:

1. **Reales:** los cinco archivos de los museos (21 768 triples).
2. **Nuestro generador:** 100 000 triples.
3. **Línea base estilo GAIA:** 100 000 triples.

Se midieron dos cosas sin GraphDB (con rdflib): la estructura de los datos y los resultados de las consultas del framework. Además, los datos de nuestro generador se pasaron por la nueva revisión de calidad del framework, que se calcula en GraphDB.

## 5. Resultados

### Estructura

| Medida | Reales | Nuestro generador | Línea base GAIA |
|---|---|---|---|
| Triples | 21 768 | 99 929 | 100 036 |
| Clases usadas | 19 | 19 | 19 |
| Propiedades distintas | 37 | 37 | 152 |
| Uso de propiedades: heredado / directo / fuera de dominio | 67 % / 30 % / 2 % | 67 % / 31 % / 2 % | 95 % / 5 % / 0 % |
| Errores de tipo | ninguno | ninguno | 119 propiedades de objeto con un literal |
| Rango incumplido | 10 % | 10 % | 0 % |
| Piezas | 486 | 2 253 | 1 563 |
| Piezas con título (`rdfs:label`) | 100 % | 100 % | 0 % |
| Piezas con material | 100 % | 100 % | 0.5 % |
| Piezas con sala | 100 % | 100 % | 0.6 % |
| Piezas con producción | 100 % | 100 % | 2.7 % |
| Propiedades distintas por pieza | 10.0 | 10.0 | 7.9 |
| Ejemplo de texto | "Cuenco con engobe rojo…" | "Cerámica Sicán Vasija escultórica…" | "n45lREeBQEPX" |

### Consultas del framework

| Consulta | Qué busca | Reales | Nuestro | GAIA |
|---|---|---|---|---|
| A1 | Los 10 autores con más piezas | 10 | 10 | 0 |
| A3 | Ficha completa de cada pieza | 997 | 4 668 | 0 |
| B2 | Contar piezas | 486 | 2 253 | 1 563 |
| M2 | Piezas por material | 104 | 106 | 0 |
| M3 | Pieza y sala | 511 | 2 295 | 0 |
| P08 | Predicados de las piezas | 5 362 | 24 852 | 12 351 |
| P09 | Piezas por rango de altura | 154 | 733 | 0 |
| Q1 a Q6 | Búsquedas de texto ("moneda", "cerámica"...) | 113 en total | 545 en total | 0 |

### Revisión de calidad en el framework (nuestro generador, 100 000 triples)

| Indicador | Resultado |
|---|---|
| Clases y propiedades | Las mismas 19 clases y 37 propiedades que los reales |
| Enlaces a objetos sin tipo | 0 |
| Cobertura de propiedades en las piezas | Diferencia máxima de 0.2 puntos |
| Clases con la misma proporción por pieza (±15 %) | 11 de 15 |
| Consultas que dan resultados | 19 de 19 |
| Consultas proporcionales a las piezas | 12 de 19 |

Las cuatro clases fuera de proporción son las de periodos y tiempo (`E4_Period`, `SP10_Declarative_Time-Span`, `time:Interval`, `time:Instant`): hay entre 18 % y 24 % menos por pieza que en los reales. Por eso las consultas que dependen de periodos (A2 y P10) crecen algo menos que las piezas. Las demás consultas no proporcionales tienen una causa conocida: cuentan materiales compartidos (M2), tienen uno o dos resultados en los reales (Q3, Q4, Q6) o no dependen de los datos (P11 cuenta etiquetas de la ontología).

### Carga en GraphDB

Los 100 000 triples de nuestro generador se cargan en unos 6 segundos con el ruleset `rdfsplus-optimized`, y GraphDB deduce unos 330 000 triples más.

La carga de la línea base estilo GAIA con el mismo ruleset no terminó en más de 15 minutos y se detuvo a mano. La causa más probable es la inferencia: la línea base tiene 2 270 enlaces al azar sobre propiedades transitivas de CIDOC-CRM y 304 sobre propiedades simétricas, y al razonar GraphDB tiene que calcular todas las cadenas que forman esos enlaces. En los datos reales y en los nuestros, las propiedades transitivas aparecen solo donde se usan de verdad (110 enlaces de `P89_falls_within`).

## 6. Lectura

- La línea base estilo GAIA cumple la ontología mejor que los datos reales: no tiene rangos incumplidos, porque cada enlace se elige entre los permitidos. Pero no sirve para medir el uso real. Las piezas no tienen título, casi ninguna tiene material, sala ni producción, los textos son cadenas al azar, y casi todas las consultas del monitoreo devuelven 0. Medir el tiempo de una consulta que no encuentra nada dice poco sobre cómo se comportaría GraphDB en el museo.
- Nuestro generador reproduce la estructura de los datos reales: las mismas clases y propiedades, la misma cobertura en las piezas y consultas que crecen con el tamaño. También reproduce los defectos de los datos reales. El 2 % de usos fuera de dominio y el 10 % de rangos incumplidos vienen de nombres mal escritos en las instancias originales (por ejemplo `P50_has_current_owner` en vez de `P52`, o propiedades en el espacio de nombres `curiocity.org` en lugar del de la ontología). Si se corrigen en los datos reales o en el perfil, desaparecen también de los generados.
- Elegir relaciones al azar entre todas las permitidas puede volver inmanejable el razonamiento, como pasó con la carga de la línea base. Es otro motivo para aprender las relaciones de los datos reales cuando se van a medir tiempos con inferencia.

## 7. Limitaciones del generador

- Cada valor se sortea por separado: una pieza generada puede tener el título de un retrato, una nota sobre un bolso y material de arcilla. La estructura es correcta, pero el contenido de una misma pieza no es coherente.
- Genera entre 18 % y 24 % menos periodos por pieza que los reales.
- Sin instancias de ejemplo no puede generar una clase.
- Copia los errores de nombres de los datos reales.

## Referencias

- Aluç, G., Hartig, O., Özsu, M. T. y Daudjee, K. (2014). Diversified stress testing of RDF data management systems. En *The Semantic Web – ISWC 2014*, LNCS 8796, pp. 197–212. Springer.
- Bizer, C. y Schultz, A. (2009). The Berlin SPARQL Benchmark. *International Journal on Semantic Web and Information Systems*, 5(2), 1–24.
- Guo, Y., Pan, Z. y Heflin, J. (2005). LUBM: A benchmark for OWL knowledge base systems. *Journal of Web Semantics*, 3(2–3), 158–182.
- Raynaud, T., Amir, S. y Haque, R. (2016). A generic and high-performance RDF instance generator. *International Journal of Web Engineering and Technology*, 11(2), 133–152. https://doi.org/10.1504/IJWET.2016.077342
- Schmidt, M., Hornung, T., Lausen, G. y Pinkel, C. (2009). SP²Bench: A SPARQL performance benchmark. En *Proceedings of the 25th International Conference on Data Engineering (ICDE)*, pp. 222–233. IEEE.
- Software GAIA: https://cedar.projet.liris.cnrs.fr/cedar-software/gaia/index.html
