import argparse
import ast
import json
import re
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.text import Text
from matplotlib.ticker import FixedLocator, FuncFormatter, LogLocator, MaxNLocator, NullLocator

warnings.filterwarnings("ignore")

ALFA = 0.05
AZULES = ["#84b9f3", "#6aabf1", "#519ced", "#338ced", "#257de0", "#2370cd", "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e"]
SERIE = ["#257de0", "#f47230", "#00b894"]
MEJORA, NEUTRO, EMPEORA = "#257de0", "#d9d9d9", "#ec4647"
TINTA, TINTA2, REJILLA = "#191919", "#666666", "#e8e8e8"
PERFILES = {"baja": "Baja", "media": "Media", "alta": "Alta", "dirigida": "Dirigida a un índice", "texto": "Texto", "opciones": "Opciones"}
METODOS = {"filter": "FILTER", "lucene": "Lucene", "fts": "FTS", "sparql": "SPARQL"}
ESTADOS = {"caliente": "Caliente", "cache_1mb": "Caché de 1 MB", "frio": "Frío"}
CORTOS = {"sin_context": "Contexto", "sin_predlist": "Lista de predicados", "sin_literal": "Literales", "sin_langcache": "Caché de idioma"}
PIEZAS_DISCO = {"tripletas_mb": "Tripletas (PSO, POS)", "contexto_mb": "Índice de contexto", "lista_predicados_mb": "Lista de predicados",
                "literales_mb": "Índice de literales y FTS", "fts_mb": "FTS", "conector_lucene_mb": "Conector Lucene",
                "diccionario_mb": "Diccionario de entidades", "historial_mb": "Historial", "otros_mb": "Otros"}


def etiqueta_num(n):
    n = float(n)
    if n >= 1e6:
        v = n / 1e6
        return f"{v:.0f} M" if abs(v - round(v)) < 0.05 else f"{v:.1f} M"
    return f"{n / 1e3:.0f} mil"


def leer_csv(p):
    p = Path(p)
    if not p.exists() or p.stat().st_size == 0:
        return pd.DataFrame()
    return pd.read_csv(p, encoding="utf-8-sig")


def tipo_repo(repo, pre):
    r = str(repo)
    for p in (pre + "esc_", pre):
        if r.startswith(p):
            return r[len(p):]
    return r


def recolectar_estudio(c, cfg):
    pre = cfg.get("prefijo_repos", "auto_")
    prep = leer_csv(c / "preparacion.csv")
    fila = prep[prep["repo"] == pre + "ref"]
    if fila.empty:
        return None
    fila = fila.iloc[0]
    usados = (c / "datos_usados.txt").read_text(encoding="utf-8-sig").strip() if (c / "datos_usados.txt").exists() else ""
    nombre = Path(usados).name
    etiqueta = etiqueta_num(int(nombre)) if nombre.isdigit() else f"Reales ({etiqueta_num(int(fila['explicitas_wb']))})"
    carga = {"carga": etiqueta, "explicitas": int(fila["explicitas_wb"]), "totales": int(fila["total_wb"]), "origen": "estudio",
             "corrida": c.name, "carga_min": round(float(fila["carga_ms"]) / 60000, 2), "disco_mb": np.nan}
    partes = []
    for n in ("caliente", "cache", "frio"):
        d = leer_csv(c / "crudo" / f"{n}.csv")
        if d.empty:
            continue
        d["repo_tipo"] = d["repo"].map(lambda r: tipo_repo(r, pre))
        partes.append(d)
    op = leer_csv(c / "crudo" / "opciones.csv")
    if not op.empty:
        op = op.rename(columns={"rep": "ronda"})
        op["estado"] = "opciones"
        op["repo_tipo"] = "op_" + op["id"].astype(str)
        op["metodo"] = "sparql"
        op["grupo"] = "opciones"
        partes.append(op)
    largo = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()
    rs = leer_csv(c / "crudo" / "rulesets.csv")
    esp = leer_csv(c / "espacio.csv")
    if not esp.empty:
        esp["repo_tipo"] = esp["repo"].map(lambda r: tipo_repo(r, pre))
        ref = esp[esp["repo_tipo"] == "ref"]
        if not ref.empty:
            carga["disco_mb"] = float(ref["disco_mb"].iloc[0])
    return [(carga, largo, rs, esp)]


def recolectar_escala(c, cfg):
    pre = cfg.get("prefijo_repos", "auto_")
    res = leer_csv(c / "escala_resumen.csv")
    if res.empty:
        return []
    cal = leer_csv(c / "crudo" / "escala_caliente.csv")
    fr = leer_csv(c / "crudo" / "escala_frio.csv")
    esp = leer_csv(c / "espacio.csv")
    salida = []
    for tm in sorted(res["tamano_m"].unique()):
        r = res[(res["tamano_m"] == tm) & (res["repo"] == pre + "esc_ref") & (res["estado"] == "completo")]
        if r.empty:
            continue
        r = r.iloc[0]
        carga = {"carga": etiqueta_num(float(tm) * 1e6), "explicitas": int(r["explicitas_wb"]), "totales": int(r["total_wb"]), "origen": "escala",
                 "corrida": c.name, "carga_min": float(r["carga_min"]), "disco_mb": float(r["disco_mb"]) if str(r["disco_mb"]) != "nan" else np.nan}
        partes = []
        for d, mapa in ((cal, {"escala": "caliente", "escala_pocas": "pocas"}), (fr, {"escala_frio": "frio"})):
            if d.empty:
                continue
            x = d[d["tamano_m"] == tm].copy()
            x["estado"] = x["estado"].map(mapa).fillna(x["estado"])
            x["repo_tipo"] = x["repo"].map(lambda v: tipo_repo(v, pre))
            partes.append(x)
        largo = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()
        e = esp[esp["tamano_m"] == tm].copy() if not esp.empty and "tamano_m" in esp else pd.DataFrame()
        if not e.empty:
            e["repo_tipo"] = e["repo"].map(lambda v: tipo_repo(v, pre))
        salida.append((carga, largo, pd.DataFrame(), e))
    return salida


def recolectar(corridas, destino):
    destino.mkdir(parents=True, exist_ok=True)
    cargas, largos, rss, esps, variantes = [], [], [], [], {}
    for c in corridas:
        c = Path(c)
        cfg = json.loads((c / "config_usada.json").read_text(encoding="utf-8-sig"))
        for v in cfg.get("variantes_estudio", []):
            variantes.setdefault(v["repo"], {"repo_tipo": v["repo"], "nombre": v["nombre"], "dirigidas": "|".join(v.get("dirigidas", []))})
        for v in cfg.get("variantes_opciones", []):
            variantes.setdefault("op_" + v["id"], {"repo_tipo": "op_" + v["id"], "nombre": v["nombre"], "dirigidas": ""})
        hay_escala = (c / "escala_resumen.csv").exists() and cfg.get("escala", {}).get("fuente") == "curiocity"
        lotes = recolectar_escala(c, cfg) if hay_escala else (recolectar_estudio(c, cfg) if (c / "crudo" / "caliente.csv").exists() else None)
        for carga, largo, rs, esp in lotes or []:
            if carga["carga"] in [x["carga"] for x in cargas]:
                continue
            cargas.append(carga)
            for d in (largo, rs, esp):
                if not d.empty:
                    d.insert(0, "carga", carga["carga"])
            largos.append(largo)
            rss.append(rs)
            esps.append(esp)
    cargas = pd.DataFrame(cargas).sort_values("explicitas").reset_index(drop=True)
    largo = pd.concat([x for x in largos if not x.empty], ignore_index=True)
    largo = largo.merge(cargas[["carga", "explicitas", "totales"]], on="carga", how="left")
    cols = ["carga", "explicitas", "totales", "estado", "repo_tipo", "variante", "consulta", "grupo", "metodo", "ronda", "ms", "paginas", "miss", "filas", "codigo"]
    largo = largo[[c for c in cols if c in largo.columns]].rename(columns={"grupo": "perfil"})
    rs = pd.concat([x for x in rss if not x.empty], ignore_index=True) if any(not x.empty for x in rss) else pd.DataFrame()
    esp = pd.concat([x for x in esps if not x.empty], ignore_index=True) if any(not x.empty for x in esps) else pd.DataFrame()
    cargas.to_csv(destino / "cargas.csv", index=False, encoding="utf-8")
    largo.to_csv(destino / "mediciones.csv", index=False, encoding="utf-8")
    pd.DataFrame(list(variantes.values())).to_csv(destino / "variantes.csv", index=False, encoding="utf-8")
    if not rs.empty:
        rs.to_csv(destino / "rulesets.csv", index=False, encoding="utf-8")
    if not esp.empty:
        esp.to_csv(destino / "espacio.csv", index=False, encoding="utf-8")
    return cargas


def leer_datos(d):
    d = Path(d)
    cargas = leer_csv(d / "cargas.csv")
    largo = leer_csv(d / "mediciones.csv")
    var = leer_csv(d / "variantes.csv")
    rs = leer_csv(d / "rulesets.csv")
    esp = leer_csv(d / "espacio.csv")
    orden = list(cargas.sort_values("explicitas")["carga"])
    for x in (largo, rs, esp):
        if not x.empty:
            x["carga"] = pd.Categorical(x["carga"], categories=orden, ordered=True)
    return cargas, largo, var, rs, esp, orden


def muestras(largo):
    ok = largo[largo["codigo"].astype(str) == "200"].sort_values("ronda")
    return {k: g["ms"].to_numpy(float) for k, g in ok.groupby(["carga", "estado", "repo_tipo", "consulta", "metodo"], observed=True)}


def especificaciones(largo, var, orden):
    nombres = dict(zip(var["repo_tipo"], var["nombre"]))
    claves = largo[["carga", "estado", "repo_tipo", "consulta", "metodo", "perfil"]].drop_duplicates()
    specs = []
    for carga in orden:
        k = claves[claves["carga"] == carga]
        cal = k[k["estado"] == "caliente"]
        for rt in sorted(cal["repo_tipo"].unique()):
            if not rt.startswith("sin_"):
                continue
            for _, r in cal[cal["repo_tipo"] == rt].iterrows():
                specs.append(dict(carga=carga, familia="Índices", comparacion=CORTOS.get(rt, nombres.get(rt, rt)), consulta=r["consulta"], metodo="sparql",
                                  perfil=r["perfil"], base=("caliente", rt, r["consulta"], "sparql"), estr=("caliente", "ref", r["consulta"], "sparql"),
                                  base_txt="sin el índice", estr_txt="con el índice"))
        for est, fam in (("caliente", "Búsqueda de texto"), ("frio", "Búsqueda de texto en frío")):
            t = k[(k["estado"] == est) & (k["repo_tipo"] == "texto") & (k["metodo"] == "filter")]
            for _, r in t.iterrows():
                for m in ("lucene", "fts"):
                    specs.append(dict(carga=carga, familia=fam, comparacion=METODOS[m], consulta=r["consulta"], metodo=m, perfil="texto",
                                      base=(est, "texto", r["consulta"], "filter"), estr=(est, "texto", r["consulta"], m),
                                      base_txt="FILTER", estr_txt=METODOS[m]))
        for _, r in k[k["estado"] == "cache_1mb"].iterrows():
            specs.append(dict(carga=carga, familia="Caché de páginas", comparacion="2 GB frente a 1 MB", consulta=r["consulta"], metodo=r["metodo"],
                              perfil=r["perfil"], base=("cache_1mb", r["repo_tipo"], r["consulta"], r["metodo"]),
                              estr=("caliente", r["repo_tipo"], r["consulta"], r["metodo"]), base_txt="caché de 1 MB", estr_txt="caché de 2 GB"))
        for _, r in k[k["estado"] == "frio"].iterrows():
            specs.append(dict(carga=carga, familia="Estado de la caché", comparacion="Caliente frente a frío", consulta=r["consulta"], metodo=r["metodo"],
                              perfil=r["perfil"], base=("frio", r["repo_tipo"], r["consulta"], r["metodo"]),
                              estr=("caliente", r["repo_tipo"], r["consulta"], r["metodo"]), base_txt="recién reiniciado", estr_txt="caché caliente"))
        op = k[k["estado"] == "opciones"]
        if not op.empty:
            refs = [rt for rt in op["repo_tipo"].unique() if "referencia" in str(nombres.get(rt, "")).lower()]
            if refs:
                for rt in sorted(op["repo_tipo"].unique()):
                    if rt == refs[0]:
                        continue
                    for _, r in op[op["repo_tipo"] == rt].iterrows():
                        specs.append(dict(carga=carga, familia="Opciones de configuración", comparacion=nombres.get(rt, rt), consulta=r["consulta"], metodo="sparql",
                                          perfil="opciones", base=("opciones", refs[0], r["consulta"], "sparql"), estr=("opciones", rt, r["consulta"], "sparql"),
                                          base_txt="referencia", estr_txt="opción"))
    return specs


def holm(p):
    p = np.asarray(p, float)
    out = np.full(len(p), np.nan)
    ok = ~np.isnan(p)
    idx = np.argsort(p[ok])
    m = ok.sum()
    vals = p[ok][idx] * (m - np.arange(m))
    vals = np.minimum(1, np.maximum.accumulate(vals))
    tmp = np.empty(m)
    tmp[idx] = vals
    out[ok] = tmp
    return out


def magnitud(d):
    d = abs(d)
    return "pequeña" if d < 10 else ("moderada" if d < 50 else "grande")


def comparar(specs, M):
    filas = []
    for s in specs:
        a, b = M.get((s["carga"],) + s["base"]), M.get((s["carga"],) + s["estr"])
        if a is None or b is None or len(a) < 3 or len(b) < 3:
            continue
        n = min(len(a), len(b))
        a2, b2 = a[:n], b[:n]
        ma, mb = a.mean(), b.mean()
        sa, sb = a.std(ddof=1), b.std(ddof=1)
        w, p = np.nan, 1.0
        if n >= 5 and np.any(a2 != b2):
            w, p = stats.wilcoxon(a2, b2)
        filas.append({"carga": s["carga"], "familia": s["familia"], "comparacion": s["comparacion"], "consulta": s["consulta"], "metodo": s["metodo"],
                      "perfil": PERFILES.get(s["perfil"], s["perfil"]), "linea_base": s["base_txt"], "estrategia": s["estr_txt"], "n": n,
                      "media_base_ms": ma, "de_base_ms": sa, "der_base": sa / ma if ma else np.nan,
                      "media_estr_ms": mb, "de_estr_ms": sb, "der_estr": sb / mb if mb else np.nan,
                      "mediana_base_ms": float(np.median(a)), "mediana_estr_ms": float(np.median(b)),
                      "diferencia_pct": (mb - ma) / ma * 100 if ma else np.nan, "razon": ma / mb if mb else np.nan,
                      "w": w, "p": p})
    df = pd.DataFrame(filas)
    if df.empty:
        return df
    df["p_holm"] = np.nan
    df["p_minimo"] = np.nan
    for _, g in df.groupby(["carga", "familia", "comparacion"], observed=True):
        df.loc[g.index, "p_holm"] = holm(g["p"].to_numpy())
        df.loc[g.index, "p_minimo"] = 2.0 / 2.0 ** g["n"].astype(float) * g["p"].notna().sum()
    df["resultado"] = np.where(df["p_holm"] <= ALFA, np.where(df["media_estr_ms"] < df["media_base_ms"], "Mejora", "Empeora"),
                               np.where(df["p_minimo"] > ALFA, "No concluyente", "Sin diferencia"))
    df["magnitud"] = df["diferencia_pct"].map(magnitud)
    return df


def conteo(comp, por=("carga", "familia", "comparacion")):
    if comp.empty:
        return pd.DataFrame()
    g = comp.groupby(list(por), observed=True)["resultado"].value_counts().unstack(fill_value=0)
    for c in ("Mejora", "Sin diferencia", "Empeora", "No concluyente"):
        if c not in g:
            g[c] = 0
    g = g[["Mejora", "Sin diferencia", "Empeora", "No concluyente"]]
    g.insert(0, "consultas", g.sum(axis=1))
    g["pct_mejora"] = (g["Mejora"] / g["consultas"] * 100).round(1)
    return g.reset_index()


def tendencia(comp, orden):
    t = comp[comp["familia"].isin(["Índices", "Búsqueda de texto"])]
    filas = []
    for (fam, compn, q), g in t.groupby(["familia", "comparacion", "consulta"], observed=True):
        g = g.set_index("carga").reindex([c for c in orden if c in set(g["carga"])])
        res = list(g["resultado"])
        cargas = list(g.index)
        desde = ""
        for i in range(len(res)):
            if all(r == "Mejora" for r in res[i:]):
                desde = cargas[i]
                break
        estorba = [c for c, r in zip(cargas, res) if r == "Empeora"]
        fila = {"familia": fam, "comparacion": compn, "consulta": q, "perfil": g["perfil"].iloc[0]}
        for c in cargas:
            fila[f"razon {c}"] = g.loc[c, "razon"]
        for c in cargas:
            fila[f"resultado {c}"] = g.loc[c, "resultado"]
        fila["conviene_desde"] = desde or "no se mantiene"
        fila["estorba_en"] = ", ".join(estorba)
        if len(g) >= 3:
            fila["spearman_razon_carga"] = stats.spearmanr(range(len(g)), g["razon"].to_numpy())[0]
        filas.append(fila)
    return pd.DataFrame(filas)


def normalidad(largo):
    ok = largo[largo["codigo"].astype(str) == "200"]
    filas = []
    for k, g in ok.groupby(["carga", "estado", "repo_tipo", "consulta", "metodo"], observed=True):
        x = g["ms"].to_numpy(float)
        if len(x) < 3 or np.ptp(x) == 0:
            continue
        p = stats.shapiro(x)[1]
        q1, q3 = np.percentile(x, [25, 75])
        iqr = q3 - q1
        fuera = int(((x < q1 - 1.5 * iqr) | (x > q3 + 1.5 * iqr)).sum())
        filas.append(dict(zip(["carga", "estado", "repo_tipo", "consulta", "metodo"], k), n=len(x), media_ms=x.mean(), de_ms=x.std(ddof=1),
                          der=x.std(ddof=1) / x.mean(), shapiro_p=p, normal="sí" if p > ALFA else "no", atipicos=fuera, pct_atipicos=fuera / len(x) * 100))
    return pd.DataFrame(filas)


def correlaciones(largo):
    ok = largo[(largo["codigo"].astype(str) == "200") & (largo["estado"] == "caliente")]
    cols = {"ms": "Tiempo (ms)", "paginas": "Páginas leídas", "miss": "Fallos de caché", "filas": "Filas devueltas", "explicitas": "Triples del repositorio"}
    x = ok[list(cols)].apply(pd.to_numeric, errors="coerce").dropna()
    r = x.corr(method="spearman").rename(index=cols, columns=cols)
    return r


def espacio_tabla(esp, orden):
    if esp.empty:
        return pd.DataFrame(), pd.DataFrame()
    e = esp.copy()
    filas = []
    for c in orden:
        g = e[e["carga"] == c].set_index("repo_tipo")
        if "ref" not in g.index:
            continue
        ref = g.loc["ref"]
        for rt, nombre in CORTOS.items():
            if rt in g.index:
                d = float(ref["disco_mb"]) - float(g.loc[rt, "disco_mb"])
                filas.append({"carga": c, "estructura": nombre, "mb": round(d, 2), "pct_del_repositorio": round(d / float(ref["disco_mb"]) * 100, 2)})
        if "texto" in g.index:
            t = g.loc["texto"]
            fts = float(t["literales_mb"]) + float(t.get("fts_mb", 0)) - float(ref["literales_mb"]) - float(ref.get("fts_mb", 0))
            for nombre, d in (("FTS integrado", fts), ("Conector Lucene", float(t["conector_lucene_mb"]))):
                filas.append({"carga": c, "estructura": nombre, "mb": round(d, 2), "pct_del_repositorio": round(d / float(ref["disco_mb"]) * 100, 2)})
    cols = ["carga", "repo_tipo", "variante", "explicitas_wb", "total_wb", "disco_mb"] + [k for k in PIEZAS_DISCO if k in e.columns]
    return e[[c for c in cols if c in e.columns]].sort_values(["carga", "repo_tipo"]), pd.DataFrame(filas)


def estilo():
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "axes.edgecolor": "#bdbdbd", "axes.linewidth": 0.6,
                         "axes.labelcolor": TINTA, "axes.titlesize": 9, "axes.titleweight": "bold", "axes.titlecolor": TINTA,
                         "xtick.color": TINTA2, "ytick.color": TINTA2, "xtick.major.size": 0, "ytick.major.size": 0,
                         "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": REJILLA, "grid.linewidth": 0.6,
                         "axes.axisbelow": True, "legend.frameon": False, "legend.fontsize": 7.5, "savefig.dpi": 300, "savefig.bbox": "tight",
                         "pdf.fonttype": 42, "figure.facecolor": "white"})


FIGURAS = []


INGLES = {"Complejidad baja": "Low complexity", "Complejidad media": "Medium complexity", "Complejidad alta": "High complexity",
          "Carga (triples explícitos)": "Load (explicit triples)", "Tiempo de respuesta (ms)": "Response time (ms)",
          "Veces más rápido con el índice": "Speed-up with the index", "Mediana del tiempo (ms)": "Median time (ms)", "Consultas": "Queries",
          "Medida aparte (3 ejecuciones)": "Measured separately (3 runs)", "No terminó en 10 min": "Did not finish in 10 min",
          "Con el índice es más rápido": "Faster with the index", "Con el índice es más lento": "Slower with the index",
          "Sin diferencia significativa": "No significant difference", "Diferencia significativa": "Significant difference",
          "Zona donde el índice estorba": "Index makes the query slower", "Mejora significativa": "Significant improvement",
          "Empeora significativa": "Significant slowdown", "Sin diferencia": "No difference",
          "No concluyente (pocas repeticiones)": "Inconclusive (too few runs)", "Caliente frente a frío": "Warm vs cold",
          "2 GB frente a 1 MB": "2 GB vs 1 MB", "Caché de páginas: ": "Page cache: ", "Caché de 1 MB": "1 MB page cache",
          "Caliente": "Warm", "Frío": "Cold", "(caliente)": "(warm)", "(frío)": "(cold)", "Carga: ": "Load: ", "Índice: ": "Index: ",
          "Caché de idioma": "Language tag cache", "Lista de predicados": "Predicate list", "Literales": "Literals", "Contexto": "Context",
          "Tripletas (PSO, POS)": "Triples (PSO, POS)", "Índice de contexto": "Context index", "Índice de literales": "Literal index",
          "Diccionario de entidades": "Entity dictionary", "Historial y otros": "History and other", "FTS integrado": "FTS",
          "Conector Lucene": "Lucene connector", "MB en disco": "MB on disk", "Composición del repositorio de referencia": "Reference repository on disk",
          "MB adicionales": "Additional MB", "Costo en disco de cada estructura": "Disk cost of each structure",
          "Correlación de Spearman": "Spearman correlation", "Tiempo de carga (s)": "Load time (s)", "Tiempo de carga": "Load time",
          "Velocidad de carga": "Load throughput", "Espacio en disco": "Disk usage", "Triples por segundo": "Triples per second", "Minutos": "Minutes",
          "Tiempo (ms)": "Time (ms)", "Páginas leídas": "Pages read", "Fallos de caché": "Cache misses", "Filas devueltas": "Rows returned",
          "Triples del repositorio": "Repository triples", "Reales": "Real"}
PATRON_INGLES = re.compile("|".join(re.escape(k) for k in sorted(INGLES, key=len, reverse=True)))


def traducir(t):
    if not t:
        return t
    if re.fullmatch(r"-?[\d.,]+( MB)?", t):
        return t.translate(str.maketrans(".,", ",."))
    t = PATRON_INGLES.sub(lambda m: INGLES[m.group(0)], t)
    return re.sub(r"(\d+) mil\b", r"\1K", t)


def a_ingles(fig):
    for tx in fig.findobj(Text):
        tx.set_text(traducir(tx.get_text()))
    for ax in fig.axes:
        for eje in (ax.xaxis, ax.yaxis):
            f = eje.get_major_formatter()
            if getattr(f, "traducido", False):
                continue
            nuevo = FuncFormatter(lambda x, pos=None, f=f: traducir(f(x, pos)))
            nuevo.traducido = True
            eje.set_major_formatter(nuevo)


def guardar(fig, carpeta, nombre, titulo, lectura):
    carpeta.mkdir(parents=True, exist_ok=True)
    fig.savefig(carpeta / f"{nombre}.png")
    fig.savefig(carpeta / f"{nombre}.pdf")
    en = carpeta.parent / f"{carpeta.name}_en"
    en.mkdir(parents=True, exist_ok=True)
    a_ingles(fig)
    fig.savefig(en / f"{nombre}.png")
    fig.savefig(en / f"{nombre}.pdf")
    plt.close(fig)
    FIGURAS.append({"archivo": f"{nombre}.png", "figura": titulo, "como_leerla": lectura})


def tonos(n):
    if n <= 1:
        return [AZULES[6]]
    idx = np.linspace(0, len(AZULES) - 1, n).round().astype(int)
    return [AZULES[i] for i in idx]


def rejilla(n, ancho=7.2, alto_fila=2.2, max_col=4, sharex=False, sharey=False):
    nc = min(n, max_col)
    nf = int(np.ceil(n / nc))
    fig, ejes = plt.subplots(nf, nc, figsize=(ancho, alto_fila * nf + 0.4), squeeze=False, layout="constrained", sharex=sharex, sharey=sharey)
    for ax in ejes.flat[n:]:
        ax.set_visible(False)
    fig.ncol = nc
    return fig, list(ejes.flat[:n])


def rotulos(fig, ejes, xlabel=None, ylabel=None):
    nc = getattr(fig, "ncol", len(ejes))
    n = len(ejes)
    for i, ax in enumerate(ejes):
        ax.set_xlabel(xlabel if xlabel and i + nc >= n else "")
        ax.set_ylabel(ylabel if ylabel and i % nc == 0 else "")


def numero(v, _=None):
    if v >= 1000:
        return f"{v:,.0f}".replace(",", ".")
    return f"{v:g}".replace(".", ",")


def log_y(ax, razon=False):
    ax.set_yscale("log")
    if razon:
        lo, hi = ax.get_ylim()
        marcas = [m for m in (0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.25, 1.5, 2, 3, 4, 5, 6, 8, 10) if lo <= m <= hi]
        ax.yaxis.set_major_locator(FixedLocator(marcas))
    else:
        ax.yaxis.set_major_locator(LogLocator(base=10, subs=(1, 2, 5)))
    ax.yaxis.set_major_formatter(FuncFormatter(numero))
    ax.yaxis.set_minor_locator(NullLocator())


def log_x(ax):
    ax.set_xscale("log")
    lo, hi = ax.get_xlim()
    marcas = [10.0 ** k for k in range(int(np.floor(np.log10(lo))), int(np.ceil(np.log10(hi))) + 1) if lo <= 10.0 ** k <= hi]
    if len(marcas) > 4:
        marcas = marcas[::2]
    ax.xaxis.set_major_locator(FixedLocator(marcas))
    ax.xaxis.set_major_formatter(FuncFormatter(numero))
    ax.xaxis.set_minor_locator(NullLocator())


def separar(ax, items, minimo=8.5, tam=7):
    if not items:
        return
    fig = ax.figure
    k = 72 / fig.dpi
    pts = sorted([(ax.transData.transform((x, y))[1] * k, x, y, t) for x, y, t in items])
    ys = [p[0] for p in pts]
    for i in range(1, len(ys)):
        ys[i] = max(ys[i], ys[i - 1] + minimo)
    for (y0, x, y, t), yn in zip(pts, ys):
        ax.annotate(t, (x, y), xytext=(7, yn - y0), textcoords="offset points", fontsize=tam, va="center", color=TINTA)


def leyenda(fig, handles):
    fig.legend(handles=handles, loc="outside upper center", ncol=len(handles))


def eje_carga(ax, cargas, orden):
    x = cargas.set_index("carga").loc[orden, "explicitas"].to_numpy(float)
    ax.set_xscale("log")
    ax.set_xticks(x)
    if len(orden) > 4:
        ax.set_xticklabels([o.split(" (")[0] for o in orden], rotation=45, ha="right", rotation_mode="anchor")
    else:
        ax.set_xticklabels([o.replace(" (", "\n(") for o in orden], rotation=0)
    ax.xaxis.set_minor_locator(NullLocator())
    ax.set_xlim(x.min() / 1.6, x.max() * 1.6)
    return dict(zip(orden, x))


def fig_tiempos_por_carga(largo, cargas, orden, out):
    ok = largo[(largo["codigo"].astype(str) == "200") & (largo["estado"] == "caliente") & (largo["repo_tipo"] == "ref")]
    pocas = largo[(largo["estado"] == "pocas") & (largo["repo_tipo"] == "ref")]
    limite = False
    perf = [p for p in ("baja", "media", "alta") if p in set(ok["perfil"])]
    cs = [c for c in orden if c in set(ok["carga"])]
    if not perf or len(cs) < 2:
        return
    fig, ejes = rejilla(len(perf), alto_fila=2.5, max_col=3, sharey=True)
    fin = {}
    for ax, p in zip(ejes, perf):
        xs = eje_carga(ax, cargas, cs)
        qs = sorted(ok[ok["perfil"] == p]["consulta"].unique())
        for i, q in enumerate(qs):
            g = ok[(ok["perfil"] == p) & (ok["consulta"] == q)].groupby("carga", observed=True)["ms"]
            med, q1, q3 = g.median(), g.quantile(0.25), g.quantile(0.75)
            x = [xs[c] for c in med.index]
            ax.fill_between(x, q1.to_numpy(), q3.to_numpy(), color=SERIE[i % 3], alpha=0.15, linewidth=0)
            ax.plot(x, med.to_numpy(), color=SERIE[i % 3], linewidth=1.5, marker="o", markersize=4)
            ux, uy = x[-1], med.iloc[-1]
            pz = pocas[(pocas["consulta"] == q) & ~pocas["carga"].isin(list(med.index))]
            if len(pz):
                bien = pz[pz["codigo"].astype(str) == "200"].groupby("carga", observed=True)["ms"].median()
                cortes = pz[pz["codigo"].astype(str) != "200"].groupby("carga", observed=True)["ms"].median()
                bien = bien[[c for c in cs if c in bien.index]]
                cortes = cortes[[c for c in cs if c in cortes.index]]
                xb = [ux] + [xs[c] for c in bien.index]
                yb = [uy] + list(bien.to_numpy())
                if len(cortes):
                    xb.append(xs[cortes.index[0]])
                    yb.append(cortes.iloc[0])
                ax.plot(xb, yb, color=SERIE[i % 3], linewidth=1.2, linestyle="--", marker="o", markersize=4, markevery=list(range(1, len(xb) - (1 if len(cortes) else 0))))
                if len(cortes):
                    limite = True
                    ax.plot([xs[c] for c in cortes.index], cortes.to_numpy(), linestyle="none", marker="^", markersize=6,
                            markerfacecolor="white", markeredgecolor=SERIE[i % 3], markeredgewidth=1.2)
                    ux, uy = xs[cortes.index[-1]], cortes.iloc[-1]
                elif len(bien):
                    ux, uy = xs[bien.index[-1]], bien.iloc[-1]
            fin.setdefault(ax, []).append((ux, uy, q.split("_")[0]))
        ax.set_title(f"Complejidad {PERFILES[p].lower()}")
    log_y(ejes[0])
    for ax in ejes:
        x0, x1 = ax.get_xlim()
        ax.set_xlim(x0, x1 * 1.4)
    for ax, it in fin.items():
        separar(ax, it)
    rotulos(fig, ejes, "Carga (triples explícitos)", "Tiempo de respuesta (ms)")
    nota = ""
    if len(pocas):
        nota = " La línea discontinua es la mediana de 3 ejecuciones fuera de las rondas, para consultas demasiado lentas."
    if limite:
        nota += " El triángulo indica que la consulta no terminó dentro del límite de 10 minutos."
        fig.legend(handles=[Line2D([], [], color=TINTA2, linestyle="--", marker="o", markersize=4, label="Medida aparte (3 ejecuciones)"),
                            Line2D([], [], color=TINTA2, linestyle="none", marker="^", markersize=6, markerfacecolor="white", label="No terminó en 10 min")],
                   loc="outside upper center", ncol=2, frameon=False, fontsize=7)
    guardar(fig, out, "f01_tiempo_por_carga", "Tiempo de respuesta según la carga, por perfil de consulta",
            "Mediana de las corridas con caché caliente en el repositorio de referencia; la banda es el rango intercuartílico. Ambos ejes en escala logarítmica." + nota)


def fig_distribucion(largo, orden, out):
    ok = largo[(largo["codigo"].astype(str) == "200") & (largo["estado"] == "caliente") & (largo["repo_tipo"] == "ref") & largo["perfil"].isin(["baja", "media", "alta"])]
    cs = [c for c in orden if c in set(ok["carga"])]
    if not cs:
        return
    fig, ejes = rejilla(len(cs), alto_fila=2.4, max_col=3, sharey=True)
    for ax, c in zip(ejes, cs):
        g = ok[ok["carga"] == c]
        qs = sorted(g["consulta"].unique(), key=lambda q: ("BMA".index(q[0]) if q[0] in "BMA" else 9, q))
        datos = [g[g["consulta"] == q]["ms"].to_numpy(float) for q in qs]
        colores = [SERIE["BMA".index(q[0]) if q[0] in "BMA" else 0] for q in qs]
        b = ax.boxplot(datos, widths=0.55, patch_artist=True, showfliers=True,
                       flierprops=dict(marker="o", markersize=2.5, markerfacecolor="none", markeredgecolor=TINTA2, markeredgewidth=0.5),
                       medianprops=dict(color=TINTA, linewidth=1), whiskerprops=dict(color=TINTA2, linewidth=0.7), capprops=dict(color=TINTA2, linewidth=0.7),
                       boxprops=dict(linewidth=0.7, edgecolor=TINTA2))
        for p, col in zip(b["boxes"], colores):
            p.set_facecolor(col)
            p.set_alpha(0.75)
        ax.set_xticks(range(1, len(qs) + 1))
        ax.set_xticklabels([q.split("_")[0] for q in qs])
        ax.set_title(f"Carga: {c}")
        ax.grid(axis="x", visible=False)
    log_y(ejes[0])
    rotulos(fig, ejes, None, "Tiempo de respuesta (ms)")
    leyenda(fig, [Patch(facecolor=SERIE[i], alpha=0.75, label=f"Complejidad {n}") for i, n in enumerate(["baja", "media", "alta"])])
    guardar(fig, out, "f02_distribucion_tiempos", "Distribución del tiempo de respuesta por consulta y carga",
            "Cada caja resume las corridas de una consulta con caché caliente; los círculos son valores atípicos (más de 1,5 veces el rango intercuartílico). Eje vertical en escala logarítmica.")


def mapa_divergente():
    return LinearSegmentedColormap.from_list("div", ["#b52d2e", "#ec4647", "#f5a3a3", "#efefef", "#9dc8f7", "#338ced", "#0f4a96"])


def fig_mapa_indices(comp, orden, out):
    t = comp[comp["familia"] == "Índices"]
    if t.empty:
        return
    cs = [c for c in orden if c in set(t["carga"])]
    filas = [v for v in CORTOS.values() if v in set(t["comparacion"])]
    qs = sorted(t["consulta"].unique(), key=lambda q: ("BMAP".index(q[0]) if q[0] in "BMAP" else 9, q))
    fig, ejes = plt.subplots(len(cs), 1, figsize=(7.2, 0.3 * len(filas) * len(cs) + 0.45 * len(cs) + 0.6), squeeze=False, layout="constrained", sharex=True)
    cmap = mapa_divergente()
    for ax, c in zip(ejes[:, 0], cs):
        g = t[t["carga"] == c]
        z = np.zeros((len(filas), len(qs)))
        for _, r in g.iterrows():
            if r["resultado"] in ("Mejora", "Empeora"):
                v = np.log2(r["razon"])
                z[filas.index(r["comparacion"]), qs.index(r["consulta"])] = np.sign(v) * max(abs(v), 0.55)
        ax.imshow(np.clip(z, -2.2, 2.2), cmap=cmap, vmin=-2.2, vmax=2.2, aspect="auto")
        for _, r in g.iterrows():
            if r["resultado"] in ("Mejora", "Empeora"):
                i, j = filas.index(r["comparacion"]), qs.index(r["consulta"])
                ax.text(j, i, numero(round(r["razon"], 1 if r["razon"] >= 0.1 else 2)), ha="center", va="center", fontsize=7, color="white" if abs(np.log2(r["razon"])) > 1 else TINTA)
        ax.set_yticks(range(len(filas)))
        ax.set_yticklabels(filas)
        ax.set_xticks(range(len(qs)))
        ax.set_xticklabels([q.split("_")[0] for q in qs])
        ax.set_title(f"Carga: {c}", loc="left")
        ax.grid(False)
        for s in ax.spines.values():
            s.set_visible(False)
        ax.set_xticks(np.arange(-0.5, len(qs)), minor=True)
        ax.set_yticks(np.arange(-0.5, len(filas)), minor=True)
        ax.grid(which="minor", color="white", linewidth=2)
        ax.tick_params(which="minor", length=0)
    leyenda(fig, [Patch(facecolor="#338ced", label="Con el índice es más rápido"), Patch(facecolor="#efefef", edgecolor="#d0d0d0", label="Sin diferencia significativa"),
                  Patch(facecolor="#ec4647", label="Con el índice es más lento")])
    guardar(fig, out, "f03_efecto_indices", "Efecto de cada índice por consulta y carga",
            "Cada celda compara el repositorio con el índice frente al mismo repositorio sin él (Wilcoxon pareado por corrida, p ajustado por Holm ≤ 0,05). El número es cuántas veces más rápido es con el índice (menor que 1: más lento). Las celdas grises no muestran diferencia significativa.")


def fig_tendencia_indices(comp, cargas, var, orden, out):
    t = comp[comp["familia"] == "Índices"]
    if t.empty or t["carga"].nunique() < 2:
        return
    dirig = {CORTOS.get(r["repo_tipo"], r["nombre"]): str(r["dirigidas"]).split("|") for _, r in var.iterrows() if str(r["repo_tipo"]).startswith("sin_")}
    paneles = [k for k in CORTOS.values() if k in set(t["comparacion"])]
    fig, ejes = rejilla(len(paneles), alto_fila=2.3, max_col=2, ancho=7.2)
    cs = [c for c in orden if c in set(t["carga"])]
    for ax, k in zip(ejes, paneles):
        xs = eje_carga(ax, cargas, cs)
        qs = [q for q in dirig.get(k, []) if q in set(t["consulta"])] or sorted(t[t["comparacion"] == k]["consulta"].unique())[:3]
        fin = []
        for i, q in enumerate(qs[:3]):
            g = t[(t["comparacion"] == k) & (t["consulta"] == q)].set_index("carga").reindex(cs).dropna(subset=["razon"])
            x = [xs[c] for c in g.index]
            ax.plot(x, g["razon"], color=SERIE[i], linewidth=1.5, zorder=2)
            for xi, (_, r) in zip(x, g.iterrows()):
                lleno = r["resultado"] in ("Mejora", "Empeora")
                ax.plot(xi, r["razon"], marker="o", markersize=5.5, color=SERIE[i], markerfacecolor=SERIE[i] if lleno else "white", markeredgewidth=1.2, zorder=3)
            fin.append((x[-1], g["razon"].iloc[-1], q.split("_")[0]))
        ax.axhline(1, color=TINTA2, linewidth=0.8, linestyle=(0, (3, 2)), zorder=1)
        ax.set_yscale("log")
        lo, hi = ax.get_ylim()
        ax.set_ylim(min(lo, 0.8), max(hi, 1.6))
        ax.axhspan(ax.get_ylim()[0], 1, color="#fbe3e3", alpha=0.6, linewidth=0, zorder=0)
        log_y(ax, razon=True)
        x0, x1 = ax.get_xlim()
        ax.set_xlim(x0, x1 * 1.5)
        ax.set_title(f"Índice: {k}")
        separar(ax, fin)
    rotulos(fig, ejes, "Carga (triples explícitos)", "Veces más rápido con el índice")
    leyenda(fig, [Line2D([], [], marker="o", color=TINTA2, markerfacecolor=TINTA2, linewidth=0, label="Diferencia significativa"),
                  Line2D([], [], marker="o", color=TINTA2, markerfacecolor="white", linewidth=0, label="Sin diferencia significativa"),
                  Patch(facecolor="#fbe3e3", label="Zona donde el índice estorba")])
    guardar(fig, out, "f04_tendencia_indices", "Beneficio de cada índice al crecer la carga, en su consulta dirigida",
            "Razón entre el tiempo medio sin el índice y con el índice. Encima de 1 el índice ayuda; debajo (zona rosada), estorba. Sirve para ubicar el umbral desde el que conviene cada índice.")


def fig_texto(largo, orden, out):
    ok = largo[(largo["codigo"].astype(str) == "200") & (largo["estado"] == "caliente") & (largo["repo_tipo"] == "texto")]
    cs = [c for c in orden if c in set(ok["carga"])]
    if not cs:
        return
    qs = sorted(ok["consulta"].unique())
    fig, ejes = rejilla(len(cs), alto_fila=2.3, max_col=3, sharey=True, sharex=True)
    for ax, c in zip(ejes, cs):
        g = ok[ok["carga"] == c]
        for i, m in enumerate(["filter", "lucene", "fts"]):
            h = g[g["metodo"] == m].groupby("consulta")["ms"]
            med, q1, q3 = h.median().reindex(qs), h.quantile(0.25).reindex(qs), h.quantile(0.75).reindex(qs)
            y = np.arange(len(qs)) + (i - 1) * 0.24
            ax.hlines(y, q1, q3, color=SERIE[i], linewidth=1.2)
            ax.plot(med, y, "o", color=SERIE[i], markersize=4.5)
        ax.set_yticks(range(len(qs)))
        ax.set_yticklabels(qs)
        ax.set_title(f"Carga: {c}")
        ax.grid(axis="y", visible=False)
    ejes[0].invert_yaxis()
    log_x(ejes[0])
    rotulos(fig, ejes, "Tiempo de respuesta (ms)")
    leyenda(fig, [Line2D([], [], marker="o", color=SERIE[i], linewidth=1.2, label=METODOS[m]) for i, m in enumerate(["filter", "lucene", "fts"])])
    guardar(fig, out, "f05_busqueda_texto", "Búsqueda de texto: FILTER, conector Lucene y FTS integrado",
            "Punto: mediana con caché caliente; línea: rango intercuartílico. Más a la izquierda es más rápido. Eje horizontal en escala logarítmica.")


def fig_estado_cache(largo, orden, out):
    ok = largo[(largo["codigo"].astype(str) == "200") & largo["estado"].isin(["caliente", "cache_1mb", "frio"])]
    fr = ok[ok["estado"] == "frio"][["repo_tipo", "consulta", "metodo"]].drop_duplicates()
    if fr.empty:
        return
    cs = [c for c in orden if c in set(ok[ok["estado"] == "frio"]["carga"])]
    claves = [tuple(r) for r in fr.sort_values(["repo_tipo", "consulta", "metodo"]).to_numpy()]
    etiquetas = [(q.split("_")[0] if rt != "texto" else f"{q} {METODOS.get(m, m)}") for rt, q, m in claves]
    fig, ejes = rejilla(len(cs), alto_fila=0.24 * len(claves) + 0.9, max_col=3, sharey=True, sharex=True)
    for ax, c in zip(ejes, cs):
        g = ok[ok["carga"] == c]
        for j, (rt, q, m) in enumerate(claves):
            h = g[(g["repo_tipo"] == rt) & (g["consulta"] == q) & (g["metodo"] == m)].groupby("estado")["ms"].median()
            v = [h[e] for e in ESTADOS if e in h]
            if v:
                ax.hlines(j, min(v), max(v), color="#cccccc", linewidth=1.2, zorder=1)
            for i, e in enumerate(ESTADOS):
                if e in h:
                    ax.plot(h[e], j, "o", color=SERIE[i], markersize=4.5, zorder=2)
        ax.set_yticks(range(len(claves)))
        ax.set_yticklabels(etiquetas)
        ax.set_title(f"Carga: {c}")
        ax.grid(axis="y", visible=False)
    ejes[0].invert_yaxis()
    log_x(ejes[0])
    rotulos(fig, ejes, "Mediana del tiempo (ms)")
    leyenda(fig, [Line2D([], [], marker="o", color=SERIE[i], linewidth=0, label=ESTADOS[e]) for i, e in enumerate(ESTADOS)])
    guardar(fig, out, "f06_frio_cache", "Efecto del estado de la caché: caliente, caché de páginas de 1 MB y arranque en frío",
            "Para cada consulta, la distancia entre puntos es cuánto cambia el tiempo según el estado de la caché. Eje horizontal en escala logarítmica.")


def fig_significancia(comp, orden, out):
    nombres = {"Índices": "Índice: {}", "Búsqueda de texto": "{} (caliente)", "Búsqueda de texto en frío": "{} (frío)",
               "Caché de páginas": "Caché de páginas: {}", "Estado de la caché": "{}"}
    paneles = []
    for f in nombres:
        presentes = set(comp[comp["familia"] == f]["comparacion"])
        for k in [x for x in list(CORTOS.values()) + ["Lucene", "FTS", "2 GB frente a 1 MB", "Caliente frente a frío"] if x in presentes]:
            paneles.append((f, k))
    if not paneles:
        return
    cs = [c for c in orden if c in set(comp["carga"])]
    fig, ejes = rejilla(len(paneles), alto_fila=0.22 * len(cs) + 0.85, max_col=3, sharey=True)
    for ax, (f, k) in zip(ejes, paneles):
        g = comp[(comp["familia"] == f) & (comp["comparacion"] == k)]
        c0 = np.zeros(len(cs))
        for res, col in (("Mejora", MEJORA), ("Sin diferencia", NEUTRO), ("Empeora", EMPEORA), ("No concluyente", "#f2f2f2")):
            v = np.array([(g[(g["carga"] == c) & (g["resultado"] == res)]).shape[0] for c in cs])
            ax.barh(range(len(cs)), v, left=c0, color=col, height=0.62, edgecolor="white", linewidth=1)
            for i, (a, b) in enumerate(zip(c0, v)):
                if b > 0:
                    ax.text(a + b / 2, i, str(b), ha="center", va="center", fontsize=6.5, color="white" if res in ("Mejora", "Empeora") else TINTA)
            c0 = c0 + v
        ax.set_yticks(range(len(cs)))
        ax.set_yticklabels(cs)
        ax.xaxis.set_major_locator(MaxNLocator(integer=True, nbins=4))
        ax.set_title(nombres[f].format(k), fontsize=8)
        ax.grid(axis="y", visible=False)
    ejes[0].invert_yaxis()
    rotulos(fig, ejes, "Consultas")
    leyenda(fig, [Patch(facecolor=MEJORA, label="Mejora significativa"), Patch(facecolor=NEUTRO, label="Sin diferencia"), Patch(facecolor=EMPEORA, label="Empeora significativa"),
                  Patch(facecolor="#f2f2f2", edgecolor="#d0d0d0", label="No concluyente (pocas repeticiones)")])
    guardar(fig, out, "f07_significancia", "Cuántas consultas cambian de forma significativa con cada estrategia, por carga",
            "Conteo de consultas según el resultado de Wilcoxon pareado (p ajustado por Holm ≤ 0,05). «No concluyente»: con tan pocas repeticiones la prueba no puede llegar a ser significativa. Permite ver si la conclusión de una carga se mantiene en las demás.")


def fig_espacio(esp, aporte, cargas, orden, out):
    if esp.empty:
        return
    ref = esp[esp["repo_tipo"] == "ref"].copy()
    cs = [c for c in orden if c in set(ref["carga"])]
    if not cs:
        return
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.2, 2.9), layout="constrained", gridspec_kw={"width_ratios": [1.3, 1]})
    piezas = [("tripletas_mb", "Tripletas (PSO, POS)", AZULES[7]), ("contexto_mb", "Índice de contexto", SERIE[1]),
              ("lista_predicados_mb", "Lista de predicados", SERIE[2]), ("literales_mb", "Índice de literales", "#f2a600"),
              ("diccionario_mb", "Diccionario de entidades", AZULES[2]), ("resto", "Historial y otros", "#bdbdbd")]
    ref["resto"] = sum(ref[k] for k in ("historial_mb", "otros_mb", "fts_mb", "conector_lucene_mb") if k in ref)
    ref = ref.set_index("carga").loc[cs]
    izq = np.zeros(len(cs))
    for col, nom, colr in piezas:
        v = ref[col].to_numpy(float)
        a1.barh(range(len(cs)), v, left=izq, color=colr, height=0.62, edgecolor="white", linewidth=1, label=nom)
        izq += v
    for i, tot in enumerate(ref["disco_mb"].to_numpy(float)):
        a1.text(izq[i] + izq.max() * 0.015, i, f"{numero(round(tot))} MB", va="center", fontsize=7, color=TINTA)
    a1.set_yticks(range(len(cs)))
    a1.set_yticklabels(cs)
    a1.invert_yaxis()
    a1.set_xlim(0, izq.max() * 1.2)
    a1.set_xlabel("MB en disco")
    a1.set_title("Composición del repositorio de referencia")
    a1.grid(axis="y", visible=False)
    a1.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=3, fontsize=6.5)
    if not aporte.empty and len(cs) >= 2:
        xs = eje_carga(a2, cargas, cs)
        ap = aporte.replace({"estructura": {"Contexto": "Índice de contexto"}})
        nombres = [n for n in ["Índice de contexto", "Lista de predicados", "FTS integrado", "Conector Lucene"] if n in set(ap["estructura"])]
        colores = {"Índice de contexto": SERIE[1], "Lista de predicados": SERIE[2], "FTS integrado": AZULES[4], "Conector Lucene": "#6a4ce2"}
        fin = []
        for n in nombres:
            g = ap[ap["estructura"] == n].set_index("carga").reindex(cs).dropna(subset=["mb"])
            g = g[g["mb"] > 0.01]
            if g.empty:
                continue
            x = [xs[c] for c in g.index]
            a2.plot(x, g["mb"], color=colores[n], linewidth=1.5, marker="o", markersize=4)
            fin.append((x[-1], g["mb"].iloc[-1], n))
        log_y(a2)
        x0, x1 = a2.get_xlim()
        a2.set_xlim(x0, x1 * 6)
        separar(a2, fin, tam=6.5)
        a2.set_xlabel("Carga (triples explícitos)")
        a2.set_ylabel("MB adicionales")
        a2.set_title("Costo en disco de cada estructura")
    else:
        a2.set_visible(False)
    guardar(fig, out, "f08_espacio", "Espacio en disco del repositorio y costo de cada índice",
            "Medido con el repositorio ya asentado en disco. El costo de un índice es la diferencia entre el repositorio de referencia y el mismo repositorio sin ese índice; el de FTS y Lucene, lo que agregan sobre la referencia.")


def fig_correlacion(corr, out):
    if corr.empty:
        return
    fig, ax = plt.subplots(figsize=(3.8, 3.2), layout="constrained")
    cmap = LinearSegmentedColormap.from_list("div", ["#b52d2e", "#f5a3a3", "#efefef", "#9dc8f7", "#0f4a96"])
    ax.imshow(corr.to_numpy(), cmap=cmap, vmin=-1, vmax=1)
    for i in range(len(corr)):
        for j in range(len(corr)):
            v = corr.iat[i, j]
            ax.text(j, i, numero(round(v, 2)), ha="center", va="center", fontsize=7, color="white" if abs(v) > 0.6 else TINTA)
    ax.set_xticks(range(len(corr)))
    ax.set_xticklabels(corr.columns, rotation=35, ha="right")
    ax.set_yticks(range(len(corr)))
    ax.set_yticklabels(corr.index)
    ax.grid(False)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title("Correlación de Spearman")
    guardar(fig, out, "f09_correlacion", "Correlación entre el tiempo de respuesta y las demás variables",
            "Spearman sobre todas las corridas con caché caliente. Cerca de 1: crecen juntas; cerca de 0: no hay relación.")


def fig_rulesets(rs, orden, out):
    if rs.empty:
        return
    cs = [c for c in orden if c in set(rs["carga"])]
    nombres = list(rs.groupby("ruleset")["carga_ms"].median().sort_values().index)
    fig, ejes = rejilla(len(cs), alto_fila=0.25 * len(nombres) + 1.0, max_col=3, sharey=True)
    for ax, c in zip(ejes, cs):
        g = rs[rs["carga"] == c]
        for i, n in enumerate(nombres):
            v = g[g["ruleset"] == n]["carga_ms"].to_numpy(float) / 1000
            if len(v):
                ax.hlines(i, np.percentile(v, 25), np.percentile(v, 75), color=AZULES[6], linewidth=1.2)
                ax.plot(np.median(v), i, "o", color=AZULES[6], markersize=4.5)
        ax.set_yticks(range(len(nombres)))
        ax.set_yticklabels(nombres)
        ax.set_title(f"Carga: {c}")
        ax.grid(axis="y", visible=False)
        ax.set_xlim(left=0)
    rotulos(fig, ejes, "Tiempo de carga (s)")
    guardar(fig, out, "f10_rulesets", "Tiempo de carga según el conjunto de reglas de inferencia",
            "Mediana y rango intercuartílico de las cargas repetidas de los mismos datos con cada conjunto de reglas.")


def fig_escala(cargas, out):
    c = cargas.dropna(subset=["carga_min"]).sort_values("explicitas")
    if len(c) < 3:
        return
    c = c.assign(velocidad=c["explicitas"] / (c["carga_min"] * 60))
    fig, ejes = plt.subplots(1, 3, figsize=(7.2, 2.4), layout="constrained")
    x = c["explicitas"].to_numpy(float)
    for ax, (col, ylab, tit) in zip(ejes, [("carga_min", "Minutos", "Tiempo de carga"), ("velocidad", "Triples por segundo", "Velocidad de carga"), ("disco_mb", "MB", "Espacio en disco")]):
        y = c[col].to_numpy(float)
        m = ~np.isnan(y)
        ax.plot(x[m], y[m], color=AZULES[6], linewidth=1.5, marker="o", markersize=4)
        ax.set_xscale("log")
        ax.set_xticks(x[m])
        ax.set_xticklabels(c["carga"].to_numpy()[m], rotation=45, ha="right")
        ax.xaxis.set_minor_locator(NullLocator())
        if col != "velocidad":
            log_y(ax)
        else:
            ax.yaxis.set_major_formatter(FuncFormatter(numero))
        ax.set_title(tit)
        ax.set_ylabel(ylab)
    guardar(fig, out, "f11_escala", "Carga y espacio según el tamaño del repositorio",
            "Repositorio de referencia con la configuración base de GraphDB. Eje horizontal en escala logarítmica.")


def resumen_texto(comp, cargas, orden):
    lineas = []
    for c in orden:
        g = comp[comp["carga"] == c]
        if g.empty:
            continue
        lineas.append(f"Carga {c} ({int(cargas.set_index('carga').loc[c, 'explicitas']):,} triples explícitos)".replace(",", "."))
        for (f, k), h in g.groupby(["familia", "comparacion"], observed=True):
            if f == "Opciones de configuración":
                continue
            n, me, em = len(h), (h["resultado"] == "Mejora").sum(), (h["resultado"] == "Empeora").sum()
            lineas.append(f"   {f} / {k}: de {n} consultas, {me} mejoran y {em} empeoran de forma significativa; {n - me - em} sin diferencia.")
    return lineas


COLUMNAS = {"carga": "Carga", "familia": "Familia", "comparacion": "Comparación", "consulta": "Consulta", "metodo": "Método", "perfil": "Perfil",
            "linea_base": "Línea base", "estrategia": "Estrategia", "n": "n", "media_base_ms": "Media base (ms)", "de_base_ms": "DE base (ms)",
            "der_base": "DE relativa base", "media_estr_ms": "Media estrategia (ms)", "de_estr_ms": "DE estrategia (ms)", "der_estr": "DE relativa estrategia",
            "mediana_base_ms": "Mediana base (ms)", "mediana_estr_ms": "Mediana estrategia (ms)", "diferencia_pct": "Diferencia (%)",
            "razon": "Veces más rápido", "w": "W de Wilcoxon", "p": "p", "p_holm": "p ajustado (Holm)", "p_minimo": "p ajustado más bajo posible", "resultado": "Resultado", "magnitud": "Magnitud",
            "consultas": "Consultas", "pct_mejora": "% que mejora", "explicitas": "Triples explícitos", "totales": "Triples totales",
            "origen": "Origen", "corrida": "Corrida", "carga_min": "Minutos de carga", "disco_mb": "Disco (MB)", "estado": "Estado",
            "repo_tipo": "Repositorio", "variante": "Variante", "media_ms": "Media (ms)", "de_ms": "DE (ms)", "der": "DE relativa",
            "shapiro_p": "p de Shapiro-Wilk", "normal": "¿Normal?", "atipicos": "Atípicos", "pct_atipicos": "% atípicos",
            "estructura": "Estructura", "mb": "MB", "pct_del_repositorio": "% del repositorio", "explicitas_wb": "Explícitos", "total_wb": "Totales",
            "conviene_desde": "Conviene desde", "estorba_en": "Estorba en", "spearman_razon_carga": "Spearman razón-carga",
            "archivo": "Archivo", "figura": "Figura", "como_leerla": "Cómo leerla", "ruleset": "Ruleset", "carga_ms": "Carga (ms)",
            "deducidas_wb": "Deducidos"}
COLUMNAS.update({k: v + " (MB)" for k, v in PIEZAS_DISCO.items()})


def a_excel(hojas, ruta, figdir):
    from openpyxl import load_workbook
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    with pd.ExcelWriter(ruta, engine="openpyxl") as w:
        for nombre, (df, nota) in hojas.items():
            if isinstance(df, list):
                pd.DataFrame({"": df}).to_excel(w, sheet_name=nombre, index=False, header=False)
                continue
            d = df.copy()
            if d.index.name or not isinstance(d.index, pd.RangeIndex):
                d = d.reset_index()
            d = d.rename(columns=lambda c: COLUMNAS.get(c, c))
            d.to_excel(w, sheet_name=nombre, index=False, startrow=2 if nota else 0)
    wb = load_workbook(ruta)
    cab = PatternFill("solid", fgColor="EDEDED")
    azul, rojo = PatternFill("solid", fgColor="DCEBFB"), PatternFill("solid", fgColor="FBE0E0")
    for nombre, (df, nota) in hojas.items():
        ws = wb[nombre]
        if isinstance(df, list):
            ws.column_dimensions["A"].width = 130
            for r in ws.iter_rows():
                for c in r:
                    c.alignment = Alignment(wrap_text=True, vertical="top")
            ws["A1"].font = Font(bold=True, size=12)
            continue
        f0 = 3 if nota else 1
        if nota:
            ws["A1"] = nota
            ws["A1"].font = Font(italic=True, color="595959")
        for c in ws[f0]:
            c.font = Font(bold=True)
            c.fill = cab
            c.alignment = Alignment(wrap_text=True, vertical="center")
        ws.freeze_panes = ws.cell(row=f0 + 1, column=1)
        cols = [c.value for c in ws[f0]]
        for j, h in enumerate(cols, start=1):
            largo = max([len(str(h or ""))] + [len(str(ws.cell(row=i, column=j).value or "")) for i in range(f0 + 1, min(ws.max_row, f0 + 200) + 1)])
            ws.column_dimensions[get_column_letter(j)].width = max(9, min(42, largo * 0.95 + 2))
            fmt = None
            if h in ("p", "p ajustado (Holm)", "p de Shapiro-Wilk"):
                fmt = "0.0000"
            elif h in ("DE relativa base", "DE relativa estrategia", "DE relativa", "Spearman razón-carga") or str(h).startswith("razon"):
                fmt = "0.000"
            elif h in ("Triples explícitos", "Triples totales", "Explícitos", "Totales", "Deducidos", "Carga (ms)"):
                fmt = "#,##0"
            for i in range(f0 + 1, ws.max_row + 1):
                c = ws.cell(row=i, column=j)
                if isinstance(c.value, float):
                    c.number_format = fmt or "0.00"
                if h == "Resultado" and c.value in ("Mejora", "Empeora"):
                    c.fill = azul if c.value == "Mejora" else rojo
                if str(h).startswith("resultado ") and c.value in ("Mejora", "Empeora"):
                    c.fill = azul if c.value == "Mejora" else rojo
        ws.auto_filter.ref = f"A{f0}:{get_column_letter(ws.max_column)}{ws.max_row}"
    if FIGURAS:
        ws = wb.create_sheet("Figuras")
        ws.column_dimensions["A"].width = 120
        fila = 1
        for f in FIGURAS:
            ws.cell(row=fila, column=1, value=f["figura"]).font = Font(bold=True, size=11)
            ws.cell(row=fila + 1, column=1, value=f["como_leerla"]).alignment = Alignment(wrap_text=True)
            img = XLImage(str(figdir / f["archivo"]))
            esc = 900 / img.width
            img.width, img.height = img.width * esc, img.height * esc
            ws.add_image(img, f"A{fila + 2}")
            fila += int(img.height / 20) + 5
    wb.save(ruta)


LECTURA = [
    "Análisis estadístico del monitoreo de GraphDB",
    "",
    "Qué se compara. Cada estrategia se contrasta con su línea base, igual que en el estudio de PostgreSQL con TPC-H: el mismo repositorio sin el índice frente a con el índice, FILTER frente a Lucene o FTS, caché de 1 MB frente a la normal, y arranque en frío frente a caché caliente.",
    "Corridas. Cada consulta se repite en rondas (30 en las tres cargas del estudio, 10 en la prueba de escala). En cada ronda se ejecutan todas las consultas en orden aleatorio, así que la línea base y la estrategia de una misma ronda se miden en las mismas condiciones.",
    "Prueba estadística. Wilcoxon de rangos con signo, pareado por ronda, de dos colas. Se usa porque la mayoría de los tiempos no siguen una distribución normal (ver la hoja Normalidad). Los p se ajustan con Holm dentro de cada estrategia y carga (por ejemplo, todas las consultas del índice de contexto con 1 M).",
    "Resultado. «Mejora» o «Empeora» solo cuando el p ajustado es ≤ 0,05; si no, «Sin diferencia». «No concluyente» indica que con ese número de repeticiones el p más bajo posible de Wilcoxon (2/2^n) ya supera el umbral, como en el frío de la prueba de escala (3 repeticiones). La magnitud resume la diferencia de medias: pequeña (< 10 %), moderada (10 a 50 %) o grande (> 50 %).",
    "Columnas como en el artículo. Media, desviación estándar (DE), DE relativa (DE / media), diferencia porcentual entre estrategia y línea base, estadístico W y p.",
    "Veces más rápido. Media de la línea base dividida por la media de la estrategia. Mayor que 1: la estrategia acelera; menor que 1: estorba.",
    "Tendencia y umbral. La hoja Tendencia pone lado a lado el resultado de cada consulta en todas las cargas. «Conviene desde» es la primera carga a partir de la cual la estrategia mejora de forma significativa en todas las cargas mayores.",
    "Espacio. Se mide después de que GraphDB asienta el repositorio en disco. El costo de un índice es la diferencia entre el repositorio de referencia y el mismo repositorio sin ese índice.",
    "Archivos. mediciones.csv tiene una fila por consulta y corrida (formato para el notebook de Colab). Las figuras están en PNG y PDF en la carpeta figuras.",
]


def analizar(datos, salida, titulo_excel="Analisis_paper.xlsx"):
    estilo()
    FIGURAS.clear()
    salida = Path(salida)
    salida.mkdir(parents=True, exist_ok=True)
    figdir = salida / "figuras"
    cargas, largo, var, rs, esp, orden = leer_datos(datos)
    M = muestras(largo)
    comp = comparar(especificaciones(largo, var, orden), M)
    cnt = conteo(comp)
    cnt_perfil = conteo(comp[comp["familia"].isin(["Índices", "Caché de páginas", "Estado de la caché"])], ("carga", "familia", "comparacion", "perfil"))
    tend = tendencia(comp, orden)
    norm = normalidad(largo)
    corr = correlaciones(largo)
    esp_tab, aporte = espacio_tabla(esp, orden)
    fig_tiempos_por_carga(largo, cargas, orden, figdir)
    fig_distribucion(largo, orden, figdir)
    fig_mapa_indices(comp, orden, figdir)
    fig_tendencia_indices(comp, cargas, var, orden, figdir)
    fig_texto(largo, orden, figdir)
    fig_estado_cache(largo, orden, figdir)
    fig_significancia(comp, orden, figdir)
    fig_espacio(esp, aporte, cargas, orden, figdir)
    fig_correlacion(corr, figdir)
    fig_rulesets(rs, orden, figdir)
    fig_escala(cargas, figdir)
    norm_res = norm.groupby(["carga", "estado"], observed=True).agg(grupos=("n", "size"), no_normales=("normal", lambda s: (s == "no").sum()),
                                                                    atipicos=("atipicos", "sum"), mediciones=("n", "sum")).reset_index() if not norm.empty else pd.DataFrame()
    if not norm_res.empty:
        norm_res["pct_no_normales"] = (norm_res["no_normales"] / norm_res["grupos"] * 100).round(1)
        norm_res["pct_atipicos"] = (norm_res["atipicos"] / norm_res["mediciones"] * 100).round(2)
    fam = lambda f: comp[comp["familia"].isin(f)] if not comp.empty else comp
    hojas = {
        "Lectura": (LECTURA, None),
        "Resumen": (resumen_texto(comp, cargas, orden), None),
        "Cargas": (cargas, "Cargas analizadas, de menor a mayor."),
        "Conteo": (cnt, "Cuántas consultas mejoran, no cambian o empeoran con cada estrategia, por carga."),
        "Conteo_por_perfil": (cnt_perfil, "Lo mismo, separado por perfil de complejidad de la consulta."),
        "Indices": (fam(["Índices"]), "Repositorio sin el índice (línea base) frente a con el índice (estrategia). Wilcoxon pareado por ronda."),
        "Texto": (fam(["Búsqueda de texto", "Búsqueda de texto en frío"]), "FILTER (línea base) frente a conector Lucene o FTS integrado."),
        "Cache": (fam(["Caché de páginas"]), "Caché de páginas de 1 MB (línea base) frente a la caché normal de 2 GB."),
        "Frio": (fam(["Estado de la caché"]), "Arranque en frío (línea base) frente a caché caliente."),
        "Opciones": (fam(["Opciones de configuración"]), "Repositorio de referencia frente a cada opción de configuración."),
        "Tendencia": (tend, "Resultado de cada consulta en todas las cargas, para ubicar desde dónde conviene cada estrategia o si estorba."),
        "Espacio": (esp_tab, "Espacio en disco por repositorio y estructura, medido con el repositorio asentado."),
        "Costo_indices": (aporte, "MB que agrega cada estructura respecto del repositorio sin ella."),
        "Correlacion": (corr.round(3), "Spearman entre variables, sobre todas las corridas con caché caliente."),
        "Normalidad": (norm_res, "Resumen de Shapiro-Wilk y atípicos (regla de 1,5 veces el rango intercuartílico) por carga y estado."),
        "Normalidad_detalle": (norm, None),
        "Rulesets": (rs, "Tiempo de carga de los mismos datos con cada conjunto de reglas."),
    }
    hojas = {k: v for k, v in hojas.items() if isinstance(v[0], list) or not v[0].empty}
    a_excel(hojas, salida / titulo_excel, figdir)
    comp.to_csv(salida / "comparaciones.csv", index=False, encoding="utf-8")
    pares = []
    for s in especificaciones(largo, var, orden):
        a, b = M.get((s["carga"],) + s["base"]), M.get((s["carga"],) + s["estr"])
        if a is None or b is None:
            continue
        for i in range(min(len(a), len(b))):
            pares.append({"carga": s["carga"], "familia": s["familia"], "comparacion": s["comparacion"], "consulta": s["consulta"], "metodo": s["metodo"],
                          "perfil": s["perfil"], "iteracion": i + 1, "tiempo_base_ms": a[i], "tiempo_estrategia_ms": b[i]})
    pd.DataFrame(pares).to_csv(salida / "pares.csv", index=False, encoding="utf-8")
    pd.DataFrame(FIGURAS).to_csv(salida / "figuras.csv", index=False, encoding="utf-8")
    return comp


NO_NOTEBOOK = {"recolectar_estudio", "recolectar_escala", "recolectar", "notebook", "principal", "corridas_por_defecto"}


def notebook(destino):
    fuente = Path(__file__).read_text(encoding="utf-8")
    arbol = ast.parse(fuente)
    bloques = []
    for nodo in arbol.body:
        nombre = getattr(nodo, "name", None)
        if nombre in NO_NOTEBOOK or isinstance(nodo, ast.If):
            continue
        if isinstance(nodo, (ast.Import, ast.ImportFrom)) and any(a.name in ("ast", "argparse") for a in nodo.names):
            continue
        bloques.append(ast.get_source_segment(fuente, nodo))
    imports = "\n".join(b for b in bloques if b.startswith(("import", "from", "matplotlib.use", "warnings.")))
    resto = [b for b in bloques if not b.startswith(("import", "from", "matplotlib.use", "warnings."))]
    celdas = [
        ("markdown", "# Análisis estadístico del monitoreo de GraphDB\n\nCompara cada estrategia (índices, búsqueda de texto, caché) con su línea base usando Wilcoxon pareado por corrida, como en el estudio de PostgreSQL con TPC-H. Genera las tablas en Excel y las figuras para el artículo.\n\n1. Subir `cargas.csv`, `mediciones.csv`, `variantes.csv` y, si existen, `espacio.csv` y `rulesets.csv` (carpeta `datos` del análisis).\n2. Ejecutar todas las celdas.\n3. Descargar `salida/Analisis_paper.xlsx` y la carpeta `salida/figuras`."),
        ("code", "try:\n    from google.colab import files\n    subidos = files.upload()\nexcept ImportError:\n    pass"),
        ("code", imports),
        ("markdown", "## Funciones"),
    ]
    celdas += [("code", b) for b in resto]
    celdas += [
        ("markdown", "## Ejecutar el análisis"),
        ("code", "comp = analizar(\".\", \"salida\")\ncomp.groupby([\"carga\", \"familia\", \"comparacion\"], observed=True)[\"resultado\"].value_counts().unstack(fill_value=0)"),
        ("markdown", "## Figuras"),
        ("code", "from IPython.display import Image, display\nfor f in FIGURAS:\n    print(f[\"figura\"])\n    display(Image(filename=\"salida/figuras/\" + f[\"archivo\"], width=900))"),
        ("markdown", "## Una consulta en detalle (como en el artículo)\n\nCambiar la carga, la comparación y la consulta para ver los valores de las 30 corridas."),
        ("code", "pares = pd.read_csv(\"salida/pares.csv\")\nsel = pares[(pares.carga == pares.carga.iloc[0]) & (pares.comparacion == \"Caché de idioma\") & (pares.consulta == \"P11_idioma_en\")]\nprint(stats.wilcoxon(sel.tiempo_base_ms, sel.tiempo_estrategia_ms))\nsel[[\"tiempo_base_ms\", \"tiempo_estrategia_ms\"]].plot(kind=\"box\", logy=True)"),
        ("code", "import shutil\nshutil.make_archive(\"salida\", \"zip\", \"salida\")\ntry:\n    files.download(\"salida.zip\")\nexcept NameError:\n    pass"),
    ]
    nb = {"nbformat": 4, "nbformat_minor": 5, "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3"}, "language_info": {"name": "python"}},
          "cells": []}
    for i, (t, src) in enumerate(celdas):
        c = {"cell_type": t, "metadata": {}, "source": src.splitlines(keepends=True), "id": f"c{i:03d}"}
        if t == "code":
            c.update({"execution_count": None, "outputs": []})
        nb["cells"].append(c)
    Path(destino).write_text(json.dumps(nb, ensure_ascii=False, indent=1), encoding="utf-8")


def corridas_por_defecto(raiz):
    sal = []
    for c in sorted((raiz / "resultados").glob("*")):
        if not c.is_dir() or "rapido" in c.name or c.name.startswith(("zz_", "analisis")):
            continue
        if (c / "crudo" / "caliente.csv").exists() or (c / "escala_resumen.csv").exists():
            sal.append(c)
    return sal


def principal():
    ap = argparse.ArgumentParser(description="Análisis estadístico entre cargas: Wilcoxon por consulta, tendencia, espacio y figuras para el artículo.")
    ap.add_argument("corridas", nargs="*", help="carpetas de resultados; por defecto, todas las corridas completas")
    ap.add_argument("--salida", help="carpeta de salida (por defecto resultados/analisis_paper)")
    a = ap.parse_args()
    raiz = Path(__file__).resolve().parent.parent
    corridas = [Path(c) for c in a.corridas] or corridas_por_defecto(raiz)
    salida = Path(a.salida) if a.salida else raiz / "resultados" / "analisis_paper"
    print("corridas:", ", ".join(c.name for c in corridas))
    cargas = recolectar(corridas, salida / "datos")
    print("cargas:", ", ".join(cargas["carga"]))
    comp = analizar(salida / "datos", salida)
    notebook(salida / "analisis_paper.ipynb")
    print(f"{len(comp)} comparaciones, {comp['resultado'].isin(['Mejora', 'Empeora']).sum()} significativas, {len(FIGURAS)} figuras")
    print("Excel:", salida / "Analisis_paper.xlsx")


if __name__ == "__main__":
    principal()
