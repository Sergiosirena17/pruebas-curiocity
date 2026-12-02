"""Aprende, a partir de TTL de instancias de cualquier ontología, el perfil que usa generar_ttl.py.

No tiene nada fijo de una ontología concreta: todo sale de los datos.

Uso:
  python aprender_perfil.py --datos <carpeta con .ttl> --salida perfil
  python aprender_perfil.py --datos <carpeta> --mapa generation_map.json --salida perfil
"""
import argparse
import json
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import OWL, RDF, XSD

MAX_VALORES = 5000
NUMERICOS = {str(x) for x in (XSD.decimal, XSD.double, XSD.float, XSD.integer, XSD.int,
                              XSD.long, XSD.short, XSD.nonNegativeInteger, XSD.positiveInteger)}


class Nombres:
    """Abrevia URIs con los prefijos de los datos (ecrm:E22_...) y las vuelve a expandir."""

    def __init__(self, grafos):
        self.prefijos = {}
        for g in grafos:
            for p, ns in g.namespaces():
                if p and str(ns) not in self.prefijos.values() and p not in self.prefijos:
                    self.prefijos[p] = str(ns)
        self.orden = sorted(self.prefijos.items(), key=lambda x: -len(x[1]))

    def corto(self, uri):
        u = str(uri)
        for p, ns in self.orden:
            if u.startswith(ns):
                local = u[len(ns):]
                if local and all(c.isalnum() or c in "_-." for c in local):
                    return f"{p}:{local}"
        return f"<{u}>"


def localname(uri):
    u = str(uri)
    for sep in ("#", "/"):
        if sep in u:
            u = u.rsplit(sep, 1)[1] or u
    return u


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--datos", required=True, help="Carpeta con los .ttl de instancias")
    ap.add_argument("--salida", required=True, help="Carpeta donde se escriben perfil.json y valores.json")
    ap.add_argument("--mapa", help="generation_map.json (opcional) para marcar lo que permite la ontología")
    a = ap.parse_args()

    archivos = sorted(Path(a.datos).glob("*.ttl"))
    if not archivos:
        sys.exit("No hay .ttl en " + a.datos)
    grafos, g = {}, Graph()
    for f in archivos:
        grafos[f.name] = Graph().parse(str(f), format="turtle")
        g += grafos[f.name]
    nom = Nombres(grafos.values())
    print(f"{len(archivos)} archivos, {len(g)} triples")

    tipos = defaultdict(set)
    archivo = {}
    for nombre, gf in grafos.items():
        for s, o in gf.subject_objects(RDF.type):
            if isinstance(s, URIRef):
                if o != OWL.NamedIndividual:
                    tipos[s].add(o)
                archivo.setdefault(s, nombre)
    frec_clase = Counter(c for ts in tipos.values() for c in ts)
    clase = {s: min(ts, key=lambda c: (frec_clase[c], str(c))) for s, ts in tipos.items() if ts}
    entidades = set(clase)

    enlaces = [(s, p, o) for s, p, o in g
               if p != RDF.type and s in entidades and isinstance(o, URIRef) and o in entidades and s != o]
    referentes = defaultdict(lambda: defaultdict(set))
    for s, p, o in enlaces:
        referentes[o][clase[s]].add(s)
    compartido = {o for o, por in referentes.items() if any(len(v) >= 2 for v in por.values())}
    vecinos = defaultdict(set)
    for s, p, o in enlaces:
        if o not in compartido:
            vecinos[s].add(o)
            vecinos[o].add(s)
    ntriples = Counter(s for s, _, _ in g)

    padre, unidad, raices = {}, {}, []
    for n in sorted(entidades, key=str):
        if n in unidad:
            continue
        comp, cola = {n}, deque([n])
        while cola:
            x = cola.popleft()
            for y in vecinos[x]:
                if y not in comp:
                    comp.add(y)
                    cola.append(y)
        raiz = max(comp, key=lambda x: (x in compartido, ntriples[x], str(x)))
        raices.append(raiz)
        unidad[raiz], padre[raiz] = raiz, None
        cola = deque([raiz])
        while cola:
            x = cola.popleft()
            for y in sorted(vecinos[x], key=str):
                if y not in unidad:
                    unidad[y], padre[y] = raiz, x
                    cola.append(y)
    fuente = {n: archivo[unidad[n]] for n in entidades}
    extra = defaultdict(Counter)
    for s in entidades:
        for o in set(g.objects(s, RDF.type)):
            if o != clase[s]:
                extra[(fuente[s], clase[s])][o] += 1

    creacion = {}
    for s, p, o in sorted(enlaces, key=lambda t: (str(t[1]), str(t[0]), str(t[2]))):
        if padre.get(o) == s and o not in creacion:
            creacion[o] = ("out", p)
    for s, p, o in sorted(enlaces, key=lambda t: (str(t[1]), str(t[0]), str(t[2]))):
        if padre.get(s) == o and s not in creacion:
            creacion[s] = ("in", p)

    instancias = defaultdict(list)
    for n in entidades:
        instancias[(fuente[n], clase[n])].append(n)
    uso = defaultdict(lambda: defaultdict(list))
    modos = defaultdict(lambda: defaultdict(Counter))
    valores = defaultdict(Counter)
    reuso = defaultdict(Counter)
    arch_clase = defaultdict(Counter)
    literal_clave = set()

    for (F, C), nodos in instancias.items():
        for n in nodos:
            arch_clase[(F, C)][archivo[n]] += 1
            cuenta = Counter()
            for p, o in g.predicate_objects(n):
                if p == RDF.type:
                    continue
                k = nom.corto(p)
                cuenta[k] += 1
                ck = (F, C, k)
                if isinstance(o, Literal):
                    literal_clave.add(ck)
                    modos[ck]["literal"]["-"] += 1
                    valores[f"{F}|{nom.corto(C)}|{k}"][o.n3()] += 1
                elif o in entidades and o != n:
                    if padre.get(o) == n and creacion.get(o) == ("out", p):
                        m = "nuevo"
                    elif padre.get(n) == o:
                        m = "al_padre"
                    elif o not in compartido and unidad.get(o) == unidad[n]:
                        m = "en_unidad"
                    else:
                        m = "reutilizar"
                        reuso[f"{F}|{nom.corto(C)}|{k}"][(o.n3(), nom.corto(clase[o]))] += 1
                    modos[ck][m][nom.corto(clase[o])] += 1
                else:
                    modos[ck]["reutilizar"]["(sin tipo)"] += 1
                    reuso[f"{F}|{nom.corto(C)}|{k}"][(o.n3(), "(sin tipo)")] += 1
            for h in vecinos[n]:
                if padre.get(h) == n and creacion.get(h, ("",))[0] == "in":
                    k = "^" + nom.corto(creacion[h][1])
                    cuenta[k] += 1
                    modos[(F, C, k)]["nuevo"][nom.corto(clase[h])] += 1
            for k, v in cuenta.items():
                uso[(F, C)][k].append(v)

    permitido = None
    if a.mapa:
        mapa = json.loads(Path(a.mapa).read_text(encoding="utf-8"))
        uri_prop = {}
        for sec in ("object_property_dependencies", "datatype_property_dependencies"):
            for q, info in mapa.get(sec, {}).items():
                uri_prop[q] = info.get("uri", q)
        permitido = {}
        for q, info in mapa.get("class_dependencies", {}).items():
            props = set()
            for x in info.get("applicable_object_properties", []) + info.get("applicable_datatype_properties", []):
                if isinstance(x, dict):
                    props.add(x.get("property_uri") or uri_prop.get(x.get("property"), x.get("property")))
                else:
                    props.add(uri_prop.get(x, x))
            permitido[info.get("uri", q)] = props

    def expandir(k):
        k = k.lstrip("^")
        if k.startswith("<"):
            return k[1:-1]
        p, l = k.split(":", 1)
        return nom.prefijos.get(p, p + ":") + l

    total_real = Counter()
    for s, p, o in g:
        if s in fuente:
            total_real[fuente[s]] += 1
    raices_por = defaultdict(Counter)
    for r in raices:
        raices_por[fuente[r]][nom.corto(clase[r])] += 1

    perfil = {
        "descripcion": "Perfil aprendido de los datos. Se puede editar a mano: 'peso' de cada clase "
                       "raíz, 'prob' y 'cantidad' de cada propiedad, y los 'modos'.",
        "objetivo_triples": 1000000,
        "incluir_reales": True,
        "variacion_numeros": 0.15,
        "profundidad_max": 6,
        "prefijos": nom.prefijos,
        "fuentes": {},
    }
    for F in sorted(grafos):
        base = Counter()
        for n in entidades:
            if fuente[n] == F:
                u = str(n)
                base[u[:u.rfind("/", 0, len(u) - 1) + 1] if "/" in u else u] += 1
        clases = {}
        for (F2, C), nodos in sorted(instancias.items(), key=lambda x: str(x[0][1])):
            if F2 != F:
                continue
            cq = nom.corto(C)
            props = {}
            for k, cants in sorted(uso[(F, C)].items(), key=lambda x: (-len(x[1]), x[0])):
                ck = (F, C, k)
                total = sum(sum(c.values()) for c in modos[ck].values())
                spec = {"prob": round(len(cants) / len(nodos), 4),
                        "cantidad": round(sum(cants) / len(cants), 3)}
                if ck in literal_clave and len(modos[ck]) == 1:
                    vals = valores[f"{F}|{cq}|{k}"]
                    spec["tipo"] = "literal"
                    spec["distintos"] = len(vals)
                else:
                    spec["tipo"] = "relacion"
                    spec["modos"] = {
                        m: {"prob": round(sum(d.values()) / total, 4),
                            "destinos": {c: round(v / sum(d.values()), 4) for c, v in d.most_common()}}
                        for m, d in sorted(modos[ck].items(), key=lambda x: -sum(x[1].values()))
                        if m != "literal"}
                if permitido is not None and not k.startswith("^"):
                    u = expandir(k)
                    spec["en_ontologia"] = (u in permitido.get(str(C), set())
                                            or u.startswith(("http://www.w3.org/2000/01/rdf-schema#",
                                                             "http://www.w3.org/2002/07/owl#")))
                props[k] = spec
            clases[cq] = {
                "peso": raices_por[F].get(cq, 0),
                "instancias_observadas": len(nodos),
                "archivo": arch_clase[(F, C)].most_common(1)[0][0],
                "tipos_extra": {nom.corto(t): round(v / len(nodos), 4)
                                for t, v in extra[(F, C)].items() if v / len(nodos) >= 0.01},
                "propiedades": props,
            }
        if clases:
            perfil["fuentes"][F] = {
                "proporcion": round(total_real[F] / max(1, sum(total_real.values())), 4),
                "base_uri": base.most_common(1)[0][0] if base else "http://example.org/",
                "clases": clases,
            }

    salida = Path(a.salida)
    salida.mkdir(parents=True, exist_ok=True)
    (salida / "perfil.json").write_text(json.dumps(perfil, ensure_ascii=False, indent=2), encoding="utf-8")
    vals_out = {"literales": {k: [[v, n] for v, n in c.most_common(MAX_VALORES)] for k, c in valores.items()},
                "reutilizar": {k: [[v, cl, n] for (v, cl), n in c.most_common(MAX_VALORES)] for k, c in reuso.items()}}
    (salida / "valores.json").write_text(json.dumps(vals_out, ensure_ascii=False), encoding="utf-8")

    print(f"entidades {len(entidades)}, compartidas {len(compartido)}, unidades {len(raices)}")
    for F, info in perfil["fuentes"].items():
        r = {c: v["peso"] for c, v in info["clases"].items() if v["peso"]}
        print(f"  {F}: {len(info['clases'])} clases; raíces {r}")
    print(f"escrito {salida / 'perfil.json'} y {salida / 'valores.json'}")


if __name__ == "__main__":
    main()
