"""Prepara un dataset grande (N-Triples) para la fase de escala.

Uso:
  python preparar_datos_grandes.py <entrada> <carpeta_salida> [--triples-por-parte 250000] [--partes N]

<entrada> puede ser .nt, .nt.gz, .nt.bz2 o un .tar.bz2 / .tar.gz que contenga un .nt (por ejemplo watdiv.100M.tar.bz2).

Cada triple va a una parte segun un hash de su sujeto: todas las triples de un mismo sujeto quedan en la misma parte
y cada parte tiene la misma mezcla de tipos que el dataset completo. Asi, cargar las partes 1..k da un corte
representativo de k/N del dataset, y los cortes son acumulativos (el de 2M contiene al de 1M).

Deja parte_0001.nt ... parte_NNNN.nt y manifiesto.json (triples y bytes de cada parte).
"""
import argparse
import bz2
import gzip
import json
import tarfile
import time
import zlib
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("entrada")
ap.add_argument("salida")
ap.add_argument("--triples-por-parte", type=int, default=250000)
ap.add_argument("--partes", type=int, default=0, help="cantidad de partes (por defecto se estima con el tamano del archivo)")
a = ap.parse_args()

entrada = Path(a.entrada)
salida = Path(a.salida)
salida.mkdir(parents=True, exist_ok=True)
BYTES_POR_TRIPLE = 145


def abrir():
    """devuelve (flujo de lineas en bytes, tamano descomprimido estimado o 0)"""
    n = entrada.name.lower()
    if n.endswith((".tar.bz2", ".tbz2", ".tar.gz", ".tgz")):
        t = tarfile.open(entrada, "r|bz2" if "bz2" in n else "r|gz")
        for m in t:
            if m.isfile() and m.name.lower().endswith((".nt", ".ntriples", ".txt")):
                return t.extractfile(m), m.size
        raise SystemExit("el archivo comprimido no contiene ningun .nt")
    if n.endswith(".bz2"):
        return bz2.open(entrada, "rb"), 0
    if n.endswith(".gz"):
        return gzip.open(entrada, "rb"), 0
    return open(entrada, "rb"), entrada.stat().st_size


flujo, tam = abrir()
if a.partes:
    partes = a.partes
elif tam:
    partes = max(1, round(tam / (a.triples_por_parte * BYTES_POR_TRIPLE)))
else:
    partes = 100
print(f"entrada: {entrada.name}  ({tam / 1e9:.2f} GB descomprimido)  ->  {partes} partes en {salida}")

archivos = [open(salida / f"parte_{i + 1:04d}.nt", "wb", buffering=1 << 20) for i in range(partes)]
cuenta = [0] * partes
t0 = time.time()
total = 0
for linea in flujo:
    s = linea.strip()
    if not s or s.startswith(b"#"):
        continue
    corte = len(s)
    for sep in (b"\t", b" "):
        j = s.find(sep)
        if 0 < j < corte:
            corte = j
    k = zlib.crc32(s[:corte]) % partes
    archivos[k].write(s + b"\n")
    cuenta[k] += 1
    total += 1
    if total % 5_000_000 == 0:
        print(f"   {total / 1e6:.0f} M triples  ({time.time() - t0:.0f} s)", flush=True)
for f in archivos:
    f.close()

man = {"fuente": entrada.name, "total_triples": total, "partes": []}
for i in range(partes):
    p = salida / f"parte_{i + 1:04d}.nt"
    man["partes"].append({"archivo": p.name, "triples": cuenta[i], "bytes": p.stat().st_size})
(salida / "manifiesto.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
print(f"listo: {total:,} triples en {partes} partes ({total / partes:,.0f} por parte) en {time.time() - t0:.0f} s")
