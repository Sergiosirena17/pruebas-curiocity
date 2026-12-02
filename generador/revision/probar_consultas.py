"""Ejecuta las consultas SPARQL del framework (las que no necesitan GraphDB) sobre un conjunto de TTL.
Uso: python probar_consultas.py <carpeta ejecutable del framework> <ontologia.ttl> <carpeta de datos>
"""
import json
import re
import sys
import time
from pathlib import Path
from rdflib import Graph

sys.stdout.reconfigure(encoding="utf-8")
eje, onto, datos = map(Path, sys.argv[1:4])
cfg = json.loads((eje / "config.json").read_text(encoding="utf-8-sig"))
vars_ = {**cfg["texto"], **cfg["umbrales"]}
g = Graph().parse(str(onto), format="turtle")
for f in sorted(datos.glob("*.ttl")):
    g.parse(str(f), format="turtle")
pieza = next(iter(g.query("SELECT ?p WHERE { ?p a <http://erlangen-crm.org/170309/E22_Man-Made_Object> } LIMIT 1")))[0]
vars_["PIEZA"] = f"<{pieza}>"
print(f"{datos}: {len(g)} triples")
archivos = sorted((eje / "consultas" / "complejidad").glob("*.rq")) + \
    sorted((eje / "consultas" / "texto").glob("*_filter.rq")) + \
    [eje / "consultas" / "opciones" / f"{n}.rq" for n in
     ("P01_explicitas", "P07_grafo_municipal", "P08_predicados_piezas", "P09_rango_decimal", "P10_rango_anio")]
for f in archivos:
    q = f.read_text(encoding="utf-8")
    for k, v in vars_.items():
        q = q.replace("{{" + k + "}}", str(v))
    if re.search(r"\{\{\w+\}\}", q) or "GRAPH" in q:
        print(f"  {f.stem:28s} (necesita GraphDB, se omite)")
        continue
    t = time.time()
    filas = list(g.query(q))
    valor = filas[0][0] if len(filas) == 1 and len(filas[0]) == 1 else ""
    print(f"  {f.stem:28s} filas {len(filas):6d} {str(valor)[:12]:12s} {1000 * (time.time() - t):8.0f} ms")
