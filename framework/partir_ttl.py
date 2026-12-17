import sys
from pathlib import Path


def partir(origen, destino, lineas):
    origen, destino = Path(origen), Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    k, n, abierto, sal = 0, 0, False, None
    with origen.open("rb") as f:
        for linea in f:
            if sal is None:
                k += 1
                sal = (destino / f"{origen.stem}.{k:04d}.ttl").open("wb")
                n = 0
            sal.write(linea)
            n += 1
            if linea.count(b'"""') % 2:
                abierto = not abierto
            if n >= lineas and not abierto and linea.rstrip().endswith(b" ."):
                sal.close()
                sal = None
    if sal:
        sal.close()
    return k


if __name__ == "__main__":
    print(partir(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 1000000))
