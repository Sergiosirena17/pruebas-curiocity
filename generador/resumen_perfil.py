"""Convierte perfil.json en una tabla para revisar las relaciones (relaciones.csv y relaciones.xlsx).

Una fila por clase, propiedad y modo: con qué probabilidad la lleva cada instancia, a qué clase
apunta, si se crea nueva o se reutiliza, y si la ontología la permite para esa clase.
Si se le pasa la ontología, la columna 'que_pasa' explica cada NO (nombre mal escrito,
otro namespace...).

Uso: python resumen_perfil.py perfil/perfil.json relaciones.csv [ontologia.ttl]
"""
import csv
import difflib
import json
import sys
from pathlib import Path

perfil = json.load(open(sys.argv[1], encoding="utf-8"))
salida = Path(sys.argv[2])
prefijos = perfil["prefijos"]

en_onto, uris_onto, dominio = {}, set(), {}
if len(sys.argv) > 3:
    from rdflib import Graph
    from rdflib.namespace import RDFS
    onto = Graph().parse(sys.argv[3], format="turtle")
    pref_onto = {str(ns): p for p, ns in onto.namespaces() if p}
    uris_onto = {str(s) for s in onto.subjects()}
    for p, d in onto.subject_objects(RDFS.domain):
        dominio.setdefault(str(p), []).append(onto.namespace_manager.normalizeUri(d))
    for s in set(onto.subjects()):
        u = str(s)
        for sep in ("#", "/"):
            if sep in u:
                ns, local = u.rsplit(sep, 1)[0] + sep, u.rsplit(sep, 1)[1]
                if local:
                    en_onto.setdefault(local, f"{pref_onto.get(ns, ns)}:{local}" if ns in pref_onto else f"<{u}>")
                break


def local(q):
    q = q.lstrip("^").strip("<>")
    return q.split(":", 1)[1] if ":" in q and not q.startswith("http") else q.rsplit("/", 1)[-1].rsplit("#", 1)[-1]


def que_pasa(k, ont):
    if ont == "sí":
        return "bien: la ontología la permite para esta clase"
    if ont == "":
        return "relación entrante: se revisa en la fila de la clase que apunta"
    if not en_onto:
        return "la ontología no la tiene para esta clase"
    u = k.lstrip("^")
    u = u[1:-1] if u.startswith("<") else prefijos.get(u.split(":", 1)[0], "") + u.split(":", 1)[1]
    if u in uris_onto:
        d = ", ".join(dominio.get(u, [])) or "sin dominio"
        return f"existe en la ontología, pero su dominio es otra clase ({d})"
    nombre = local(k)
    if nombre in en_onto:
        return f"el nombre existe, pero en otro namespace: en la ontología es {en_onto[nombre]}"
    parecido = difflib.get_close_matches(nombre, list(en_onto), n=1, cutoff=0.8)
    if parecido:
        return f"no existe con ese nombre; lo más parecido en la ontología: {en_onto[parecido[0]]}"
    return "no está en la ontología (ni parecida)"


columnas = ["archivo", "clase", "instancias", "peso_raiz", "propiedad", "direccion", "prob_%",
            "cantidad_media", "tipo", "modo", "modo_%", "destino", "destino_%", "en_ontologia", "que_pasa"]
filas = []
for F, info in perfil["fuentes"].items():
    for C, c in info["clases"].items():
        for k, s in c["propiedades"].items():
            base = [F, C, c["instancias_observadas"], c["peso"], k.lstrip("^"),
                    "entrante" if k.startswith("^") else "saliente",
                    round(100 * s["prob"], 1), s["cantidad"], s["tipo"]]
            ont = {True: "sí", False: "NO"}.get(s.get("en_ontologia"), "")
            if s["tipo"] == "literal":
                filas.append(base + ["valor", 100, f"({s.get('distintos', '')} valores distintos)", "", ont, que_pasa(k, ont)])
                continue
            for m, d in s["modos"].items():
                for dest, pd in d["destinos"].items():
                    filas.append(base + [m, round(100 * d["prob"], 1), dest, round(100 * pd, 1), ont, que_pasa(k, ont)])

with open(salida, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(columnas)
    w.writerows(filas)
print("escrito", salida)

try:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
except ImportError:
    sys.exit(0)
wb = Workbook()
ws = wb.active
ws.title = "relaciones"
ws.append(columnas)
for fila in filas:
    ws.append(fila)
for celda in ws[1]:
    celda.font = Font(bold=True)
ws.freeze_panes = "A2"
ws.auto_filter.ref = ws.dimensions
rojo = PatternFill("solid", fgColor="F8D7D3")
for fila in ws.iter_rows(min_row=2):
    if fila[13].value == "NO":
        for celda in fila:
            celda.fill = rojo
for i, ancho in enumerate([22, 34, 10, 9, 38, 9, 8, 9, 9, 11, 8, 40, 9, 11, 70], start=1):
    ws.column_dimensions[ws.cell(1, i).column_letter].width = ancho
xlsx = salida.with_suffix(".xlsx")
wb.save(xlsx)
print("escrito", xlsx)
