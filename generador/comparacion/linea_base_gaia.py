"""Línea base al estilo GAIA (Raynaud, Amir y Haque, 2016): genera instancias solo a partir de la ontología.

Reimplementación del algoritmo publicado (Algoritmo 5 del artículo), no el programa original:
  - el usuario da cuántas instancias quiere de cada clase (aquí: las de los datos reales, escaladas);
  - cada instancia recibe un valor al azar en cada propiedad de datos de su clase o superclases;
  - cada propiedad de objeto se enlaza con probabilidad 0.4 a una instancia nueva de su rango,
    mientras queden instancias por crear de esa clase.

Uso: python linea_base_gaia.py --ontologia CURIOCITY.ttl --datos <carpeta reales> --triples 100000 --salida <carpeta>
"""
import argparse
import random
import string
from collections import Counter, defaultdict
from pathlib import Path

from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

P_ENLACE = 0.4
BASE = "http://curiocity.org/gaia/"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ontologia", required=True)
    ap.add_argument("--datos", required=True)
    ap.add_argument("--triples", type=int, default=100000)
    ap.add_argument("--salida", required=True)
    ap.add_argument("--semilla", type=int, default=2026)
    a = ap.parse_args()
    rnd = random.Random(a.semilla)

    onto = Graph().parse(a.ontologia, format="turtle")
    sup = defaultdict(set)
    for s, o in onto.subject_objects(RDFS.subClassOf):
        if isinstance(s, URIRef) and isinstance(o, URIRef):
            sup[s].add(o)

    def ancestros(c):
        vistos, pila = {c}, [c]
        while pila:
            for p in sup.get(pila.pop(), ()):
                if p not in vistos:
                    vistos.add(p)
                    pila.append(p)
        return vistos

    superprop = defaultdict(set)
    for s, o in onto.subject_objects(RDFS.subPropertyOf):
        if isinstance(s, URIRef) and isinstance(o, URIRef):
            superprop[s].add(o)

    def dominios(p):
        d = {x for x in onto.objects(p, RDFS.domain) if isinstance(x, URIRef)}
        for q in superprop.get(p, ()):
            if not d:
                d = {x for x in onto.objects(q, RDFS.domain) if isinstance(x, URIRef)}
        return d

    objp = {p: ({x for x in onto.objects(p, RDFS.range) if isinstance(x, URIRef)}, dominios(p))
            for p in set(onto.subjects(RDF.type, OWL.ObjectProperty)) if isinstance(p, URIRef)}
    datp = {p: (next((x for x in onto.objects(p, RDFS.range) if isinstance(x, URIRef)), XSD.string), dominios(p))
            for p in set(onto.subjects(RDF.type, OWL.DatatypeProperty)) if isinstance(p, URIRef)}

    reales = Graph()
    for f in sorted(Path(a.datos).glob("*.ttl")):
        reales.parse(str(f), format="turtle")
    cuenta = Counter(o for o in reales.objects(None, RDF.type) if o != OWL.NamedIndividual)
    clases = [c for c in cuenta if isinstance(c, URIRef)]
    subclases = defaultdict(list)
    for c in clases:
        for x in ancestros(c):
            subclases[x].append(c)
    props_obj = {c: [p for p, (_, d) in objp.items() if d & ancestros(c)] for c in clases}
    props_dat = {c: [(p, r) for p, (r, d) in datp.items() if d & ancestros(c)] for c in clases}

    def valor(tipo):
        if tipo in (XSD.integer, XSD.int, XSD.long, XSD.nonNegativeInteger, XSD.positiveInteger):
            return f'"{rnd.randint(0, 100000)}"^^<{tipo}>'
        if tipo in (XSD.decimal, XSD.double, XSD.float):
            return f'"{rnd.uniform(0, 1000):.2f}"^^<{tipo}>'
        if tipo == XSD.gYear:
            return f'"{rnd.randint(1000, 2020)}"^^<{XSD.gYear}>'
        if tipo == XSD.boolean:
            return f'"{rnd.choice(["true", "false"])}"^^<{XSD.boolean}>'
        return '"' + "".join(rnd.choices(string.ascii_letters + string.digits, k=12)) + '"'

    def generar(escala):
        restante = {c: max(1, round(cuenta[c] * escala)) for c in clases}
        lineas, contador = [], Counter()

        def crear(c, prof):
            restante[c] -= 1
            contador[c] += 1
            n = f"<{BASE}{str(c).rsplit('/', 1)[-1].rsplit('#', 1)[-1]}_instance_{contador[c]}>"
            lineas.append(f"{n} <{RDF.type}> <{c}> .")
            for p, tipo in props_dat[c]:
                lineas.append(f"{n} <{p}> {valor(tipo)} .")
            for p in props_obj[c]:
                if rnd.random() > P_ENLACE or prof > 40:
                    continue
                candidatos = [x for r in objp[p][0] for x in subclases.get(r, []) if restante[x] > 0]
                if candidatos:
                    hijo = crear(rnd.choice(candidatos), prof + 1)
                    lineas.append(f"{n} <{p}> {hijo} .")
            return n

        for c in sorted(clases, key=str):
            while restante[c] > 0:
                crear(c, 0)
        return lineas

    prueba = generar(1.0)
    escala = a.triples / max(1, len(prueba))
    lineas = generar(escala)
    salida = Path(a.salida)
    salida.mkdir(parents=True, exist_ok=True)
    (salida / "linea_base_gaia.ttl").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    con_props = sum(1 for c in clases if props_obj[c])
    print(f"{len(clases)} clases, {len(objp)} propiedades de objeto, {len(datp)} de datos; {con_props} clases con alguna propiedad de objeto")
    print(f"escrito {salida / 'linea_base_gaia.ttl'}: {len(lineas):,} triples")


if __name__ == "__main__":
    main()
