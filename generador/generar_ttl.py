"""Genera TTL sintéticos a partir del perfil que produce aprender_perfil.py.

Funciona con cualquier ontología: solo lee perfil.json y valores.json.

Uso:
  python generar_ttl.py --perfil perfil --salida salida/1M --triples 1000000 --datos <carpeta reales>
  (--datos solo hace falta si 'incluir_reales' es true: copia las triples reales en la salida)
"""
import argparse
import json
import random
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

from rdflib import Graph, Literal, URIRef
from rdflib.util import from_n3

NUMERICOS = {"decimal", "double", "float", "integer", "int", "long", "short",
             "nonNegativeInteger", "positiveInteger"}
CODIGO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-/]*\d[A-Za-z0-9_.\-/]*$")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--perfil", required=True, help="Carpeta con perfil.json y valores.json")
    ap.add_argument("--salida", required=True, help="Carpeta de salida")
    ap.add_argument("--triples", type=int, help="Triples totales (si no, usa 'objetivo_triples' del perfil)")
    ap.add_argument("--datos", help="Carpeta con los .ttl reales, para copiarlos en la salida")
    ap.add_argument("--semilla", type=int, default=2026)
    a = ap.parse_args()

    perfil = json.loads((Path(a.perfil) / "perfil.json").read_text(encoding="utf-8"))
    valores = json.loads((Path(a.perfil) / "valores.json").read_text(encoding="utf-8"))
    rnd = random.Random(a.semilla)
    objetivo = a.triples or perfil["objetivo_triples"]
    variacion = perfil.get("variacion_numeros", 0.15)
    prof_max = perfil.get("profundidad_max", 6)
    prefijos = perfil["prefijos"]
    fuentes = perfil["fuentes"]
    t0 = time.time()

    def uri(q):
        """'ecrm:E22_...' o '<http://...>' -> texto N-Triples '<http://...>'"""
        q = q.lstrip("^")
        if q.startswith("<"):
            return q
        p, l = q.split(":", 1)
        return f"<{prefijos[p]}{l}>"

    TIPO = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
    cache_uri = {}

    def U(q):
        if q not in cache_uri:
            cache_uri[q] = uri(q)
        return cache_uri[q]

    def elegir(dic):
        """dic: {opcion: peso}"""
        tot = sum(dic.values())
        if tot <= 0:
            return None
        x = rnd.random() * tot
        for k, v in dic.items():
            x -= v
            if x <= 0:
                return k
        return k

    def veces(c):
        n = int(c)
        return max(1, n + (1 if rnd.random() < c - n else 0))

    muestras = {}

    def muestra(tabla, clave, filtro=None):
        lst = valores[tabla].get(clave)
        if not lst:
            return None
        if filtro is not None:
            lst = [x for x in lst if x[1] == filtro] or lst
        key = (tabla, clave, filtro)
        if key not in muestras:
            acum, tot = [], 0
            for x in lst:
                tot += x[-1]
                acum.append(tot)
            muestras[key] = (lst, acum, tot)
        lst, acum, tot = muestras[key]
        import bisect
        return lst[bisect.bisect_left(acum, rnd.random() * tot)]

    salida = Path(a.salida)
    salida.mkdir(parents=True, exist_ok=True)
    nombres = sorted({c["archivo"] for f in fuentes.values() for c in f["clases"].values()} | set(fuentes))
    abiertos = {n: (salida / n).open("w", encoding="utf-8") for n in nombres}
    escritas = 0

    def escribir(arch, s, p, o):
        nonlocal escritas
        abiertos[arch].write(f"{s} {p} {o} .\n")
        escritas += 1

    if perfil.get("incluir_reales", True):
        if not a.datos:
            sys.exit("'incluir_reales' es true: indique --datos con la carpeta de los .ttl reales")
        for f in sorted(Path(a.datos).glob("*.ttl")):
            g = Graph().parse(str(f), format="turtle")
            if f.name not in abiertos:
                abiertos[f.name] = (salida / f.name).open("w", encoding="utf-8")
            for s, p, o in g:
                escribir(f.name, s.n3(), p.n3(), o.n3())
        print(f"reales copiadas: {escritas:,} triples")

    generados = defaultdict(list)
    contador = [0]

    def literal(n3, clave_valor, unidad_id):
        o = from_n3(n3)
        if not isinstance(o, Literal):
            return n3
        tipo = str(o.datatype).rsplit("#", 1)[-1] if o.datatype else None
        texto = str(o)
        if (tipo in NUMERICOS or (tipo is None and not o.language and re.fullmatch(r"-?\d+(\.\d+)?", texto)
                                  and "has_" in clave_valor)):
            try:
                v = float(texto) * rnd.uniform(1 - variacion, 1 + variacion)
                if tipo in {"integer", "int", "long", "short", "nonNegativeInteger", "positiveInteger"}:
                    return Literal(int(round(v)), datatype=o.datatype).n3()
                return Literal(f"{v:.1f}", lang=o.language, datatype=o.datatype).n3()
            except ValueError:
                return n3
        if (not o.language and tipo in (None, "string") and CODIGO.match(texto)
                and not texto.replace(".", "", 1).lstrip("-").isdigit()):
            return Literal(f"{texto}_g{unidad_id}", datatype=o.datatype).n3()
        return n3

    def reutilizar(F, C, k, destino):
        pool = generados.get((F, destino), [])
        obs = muestra("reutilizar", f"{F}|{C}|{k}", destino)
        n_obs = len(valores["reutilizar"].get(f"{F}|{C}|{k}", []))
        if pool and (obs is None or rnd.random() < len(pool) / (len(pool) + n_obs)):
            return rnd.choice(pool)
        return obs[0] if obs else None

    def nodo(F, C, padre, saltar, prof, u):
        info = fuentes[F]["clases"].get(C)
        contador[0] += 1
        n = f"<{fuentes[F]['base_uri']}g{u['id']}/{re.sub(r'[^A-Za-z0-9_-]', '_', C.split(':')[-1].strip('<>').rsplit('/', 1)[-1])}_{contador[0]}>"
        arch = info["archivo"] if info else F
        escribir(arch, n, TIPO, U(C))
        u["nodos"][C].append(n)
        if info is None:
            return n
        if prof == 0:
            generados[(F, C)].append(n)
        for t, pr in info.get("tipos_extra", {}).items():
            if rnd.random() < pr:
                escribir(arch, n, TIPO, U(t))
        for k, spec in info["propiedades"].items():
            if k == saltar or rnd.random() >= spec["prob"]:
                continue
            for _ in range(veces(spec["cantidad"])):
                if spec["tipo"] == "literal":
                    v = muestra("literales", f"{F}|{C}|{k}")
                    if v:
                        escribir(arch, n, U(k), literal(v[0], k, u["id"]))
                    continue
                modos = spec.get("modos", {})
                m = elegir({x: y["prob"] for x, y in modos.items()})
                if m is None:
                    continue
                destino = elegir(modos[m]["destinos"])
                inversa = k.startswith("^")
                if m == "nuevo" and prof >= prof_max:
                    m = "reutilizar"
                if m == "nuevo":
                    hijo = nodo(F, destino, n, k.lstrip("^") if inversa else None, prof + 1, u)
                    if inversa:
                        destino_info = fuentes[F]["clases"].get(destino)
                        escribir(destino_info["archivo"] if destino_info else arch, hijo, U(k), n)
                    else:
                        escribir(arch, n, U(k), hijo)
                elif m == "al_padre" and padre:
                    escribir(arch, n, U(k), padre)
                elif m == "en_unidad":
                    u["pendientes"].append((arch, n, k, destino, F, C))
                else:
                    o = reutilizar(F, C, k, destino)
                    if o:
                        escribir(arch, n, U(k), o)
        return n

    fuentes_peso = {F: f["proporcion"] for F, f in fuentes.items()
                    if any(c["peso"] > 0 for c in f["clases"].values())}
    raices = {F: {C: c["peso"] for C, c in f["clases"].items() if c["peso"] > 0} for F, f in fuentes.items()}
    unidades = 0
    while escritas < objetivo:
        F = elegir(fuentes_peso)
        C = elegir(raices[F])
        unidades += 1
        u = {"id": unidades, "nodos": defaultdict(list), "pendientes": []}
        nodo(F, C, None, None, 0, u)
        for arch, n, k, destino, F2, C2 in u["pendientes"]:
            cand = [x for x in u["nodos"].get(destino, []) if x != n]
            o = rnd.choice(cand) if cand else reutilizar(F2, C2, k, destino)
            if o:
                escribir(arch, n, U(k), o)
        if unidades % 20000 == 0:
            print(f"  {unidades:,} unidades, {escritas:,} triples, {time.time() - t0:.0f} s")
    for f in abiertos.values():
        f.close()
    print(f"listo: {escritas:,} triples, {unidades:,} unidades nuevas, {time.time() - t0:.0f} s")
    for n in nombres:
        print(f"  {n}: {(salida / n).stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
