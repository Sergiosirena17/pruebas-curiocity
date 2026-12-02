"""Compara la estructura de datos reales y generados (clases, propiedades, dominios, piezas).
Uso: python validar_sintetico.py <ontologia.ttl> <etiqueta>=<archivo1.ttl>[,<archivo2.ttl>...] ...
"""
import sys
from collections import Counter, defaultdict
from rdflib import Graph, URIRef, Literal, RDF, RDFS, OWL

sys.stdout.reconfigure(encoding="utf-8")
ECRM = "http://erlangen-crm.org/170309/"
onto = Graph().parse(sys.argv[1], format="turtle")

parents = defaultdict(set)
for s, o in onto.subject_objects(RDFS.subClassOf):
    if isinstance(s, URIRef) and isinstance(o, URIRef):
        parents[s].add(o)
def anc(c, memo={}):
    if c in memo: return memo[c]
    seen, st = set(), [c]
    while st:
        x = st.pop()
        for p in parents.get(x, ()):
            if p not in seen: seen.add(p); st.append(p)
    memo[c] = seen; return seen
objp = set(onto.subjects(RDF.type, OWL.ObjectProperty))
datp = set(onto.subjects(RDF.type, OWL.DatatypeProperty))
dom = defaultdict(set); rng = defaultdict(set)
for p, d in onto.subject_objects(RDFS.domain):
    if isinstance(d, URIRef): dom[p].add(d)
for p, r in onto.subject_objects(RDFS.range):
    if isinstance(r, URIRef): rng[p].add(r)
def q(u):
    s = str(u)
    for pre, ns in (("ecrm:", ECRM), ("cit:", "http://giulianodelagala.github.io/CURIOCITY/"),
                    ("rdfs:", str(RDFS)), ("rdf:", str(RDF)), ("owl:", str(OWL))):
        if s.startswith(ns): return pre + s[len(ns):]
    return s

for arg in sys.argv[2:]:
    etiqueta, archivos = arg.split("=", 1)
    g = Graph()
    for f in archivos.split(","):
        g.parse(f, format="turtle")
    print("\n" + "=" * 70 + "\n" + etiqueta + "\n" + "=" * 70)
    tipos = defaultdict(set)
    for s, c in g.subject_objects(RDF.type):
        tipos[s].add(c)
    clases = Counter(c for ts in tipos.values() for c in ts if c != OWL.NamedIndividual)
    print(f"triples {len(g)} | sujetos tipados {len(tipos)} | clases usadas {len(clases)}")
    print("top clases:", ", ".join(f"{q(c)} {n}" for c, n in clases.most_common(12)))
    multi = sum(1 for ts in tipos.values() if len([t for t in ts if t != OWL.NamedIndividual]) > 1)
    print(f"sujetos con mas de un rdf:type: {multi}")
    red = sum(1 for ts in tipos.values() for t in ts if any(t in anc(o) for o in ts if o != t))
    print(f"rdf:type redundantes (superclase de otro tipo afirmado): {red}")

    preds = Counter(p for p in g.predicates())
    print("top propiedades:", ", ".join(f"{q(p)} {n}" for p, n in preds.most_common(14)))
    print(f"propiedades distintas: {len(preds)}")

    uso = Counter(); mal_tipo = Counter(); sin_tipo_obj = 0; rango_mal = 0; rango_tot = 0
    for s, p, o in g:
        if p == RDF.type: continue
        if p in objp and isinstance(o, Literal): mal_tipo["objeto con literal"] += 1
        if p in datp and not isinstance(o, Literal): mal_tipo["datatype con IRI"] += 1
        if p in objp and isinstance(o, URIRef):
            if o not in tipos: sin_tipo_obj += 1
            elif rng.get(p):
                rango_tot += 1
                ot = set(tipos[o]) | {a for t in tipos[o] for a in anc(t)}
                if not rng[p] <= ot: rango_mal += 1
        if not dom.get(p) or s not in tipos: continue
        st = tipos[s]
        if dom[p] & st: uso["directo"] += 1
        elif dom[p] <= {a for t in st for a in anc(t)}: uso["heredado"] += 1
        else: uso["fuera de dominio"] += 1
    tot = sum(uso.values()) or 1
    print("uso de propiedades con dominio:", ", ".join(f"{k} {v} ({v/tot:.0%})" for k, v in uso.items()))
    print("errores de tipo:", dict(mal_tipo) or "ninguno",
          f"| objetos sin rdf:type: {sin_tipo_obj} | rango incumplido: {rango_mal}/{rango_tot}")

    lits = [o for o in g.objects() if isinstance(o, Literal)]
    langs = Counter(l.language for l in lits)
    print(f"literales {len(lits)} | distintos {len(set(map(str, lits)))} | idiomas {dict(langs.most_common(4))}")
    print("ejemplos de literales:", [str(l)[:40] for l in list(dict.fromkeys(lits))[:6]])

    E22 = URIRef(ECRM + "E22_Man-Made_Object")
    piezas = [s for s, ts in tipos.items() if E22 in ts]
    def con(p): return sum(1 for s in piezas if (s, URIRef(p), None) in g)
    prod = sum(1 for s in piezas if (None, URIRef(ECRM + "P108_has_produced"), s) in g)
    print(f"piezas E22 {len(piezas)} | con rdfs:label {con(str(RDFS.label))} | P3_has_note {con(ECRM+'P3_has_note')}"
          f" | P45 material {con(ECRM+'P45_consists_of')} | P55 sala {con(ECRM+'P55_has_current_location')}"
          f" | producida (P108) {prod}")
    grado = Counter(len(set(g.predicates(s))) for s in piezas)
    if piezas:
        print("propiedades distintas por pieza (media):", round(sum(k * v for k, v in grado.items()) / len(piezas), 1))
