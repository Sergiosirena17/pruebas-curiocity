"""Analisis estadistico y Excel del monitoreo automatizado.

Uso:  python analizar_excel.py <carpeta de la corrida>
Lee los CSV que deja ejecutar.ps1 y escribe <carpeta>/Monitoreo_<corrida>.xlsx y <carpeta>/graficos/*.png
"""
import json
import sys
import warnings
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.drawing.image import Image as XLImage
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

warnings.filterwarnings("ignore")
OUT = Path(sys.argv[1]).resolve()
FIG = OUT / "graficos"
FIG.mkdir(exist_ok=True)
ALFA = 0.05
RNG = np.random.default_rng(2026)


def leer_json(n):
    p = OUT / n
    return json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else {}


def leer(rel):
    p = OUT / rel
    return pd.read_csv(p, encoding="utf-8-sig") if p.exists() and p.stat().st_size > 0 else pd.DataFrame()


cfg = leer_json("config_usada.json")
VARS = leer_json("variables.json")
PRE = cfg.get("prefijo_repos", "auto_")
VEST = cfg.get("variantes_estudio", [])
REF = PRE + "ref"
TEX = PRE + "texto"
NOMBRE_REPO = {PRE + v["repo"]: v["nombre"] for v in VEST}
DIRIGIDAS = {PRE + v["repo"]: v.get("dirigidas", []) for v in VEST}
RULE_REF = cfg.get("referencia", {}).get("ruleset", "rdfsplus-optimized")


def num(df, cols):
    for c in cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


archivos = num(leer("dataset_archivos.csv"), ["bytes", "mb"])
grafos = num(leer("dataset_grafos.csv"), ["triples", "piezas"])
prep = num(leer("preparacion.csv"), ["crear_ms", "carga_ms", "explicitas_wb", "deducidas_wb", "total_wb", "explicitas", "total", "piezas", "disco_mb",
                                      "conector_lucene_ms", "conector_lucene_mb"])
ver = leer("verificacion.csv")
opr = num(leer("opciones_repos.csv"), ["crear_ms", "carga_ms", "explicitas_wb", "deducidas_wb", "total_wb", "explicitas", "total", "disco_mb", "insertar_ms", "borrar_ms"])
PARTES = {"tripletas_mb": "Tripletas PSO y POS (MB)", "contexto_mb": "Índice de contexto (MB)", "lista_predicados_mb": "Lista de predicados (MB)",
          "literales_mb": "Índice de literales y FTS (MB)", "fts_mb": "FTS (MB)", "conector_lucene_mb": "Conector Lucene (MB)",
          "diccionario_mb": "Diccionario de entidades (MB)", "historial_mb": "Historial (MB)", "otros_mb": "Otros (MB)"}
esp = num(leer("espacio.csv"), ["explicitas_wb", "total_wb", "disco_mb", "disco_sin_asentar_mb"] + list(PARTES))
if not esp.empty and not prep.empty and "repo" in esp.columns:
    _e = esp.drop_duplicates("repo", keep="last").set_index("repo")
    prep["disco_mb"] = prep["repo"].map(_e["disco_mb"]).fillna(prep["disco_mb"])
    if "conector_lucene_mb" in _e.columns:
        prep["conector_lucene_mb"] = np.where(prep["repo"] == PRE + "texto", prep["repo"].map(_e["conector_lucene_mb"]), prep["conector_lucene_mb"])
if not opr.empty and "disco_asentado" not in opr.columns:
    opr["disco_mb"] = np.nan
opc = num(leer("crudo/opciones.csv"), ["rep", "ms", "paginas", "miss", "codigo"])
cal = leer("crudo/caliente.csv")
cac = leer("crudo/cache.csv")
fri = leer("crudo/frio.csv")
rul = num(leer("crudo/rulesets.csv"), ["carga_ms", "explicitas_wb", "deducidas_wb", "total_wb"])
sis = leer("sistema.csv")
fases = num(leer("fases.csv"), ["minutos"])
crudo = pd.concat([d for d in [cal, cac, fri] if not d.empty], ignore_index=True) if any(not d.empty for d in [cal, cac, fri]) else pd.DataFrame()
if not crudo.empty:
    crudo = num(crudo, ["ronda", "orden", "ms", "paginas", "miss", "filas", "codigo"])
    crudo = crudo[crudo["codigo"] == 200].copy()
EST_CACHE = sorted([e for e in crudo["estado"].unique() if str(e).startswith("cache")]) if not crudo.empty else []


def describir(x):
    x = np.asarray(x, dtype=float)
    n = len(x)
    m = x.mean()
    s = x.std(ddof=1) if n > 1 else 0.0
    q1, med, q3 = np.percentile(x, [25, 50, 75])
    h = stats.t.ppf(0.975, n - 1) * s / np.sqrt(n) if n > 1 else 0.0
    return dict(n=n, media=m, desv=s, mediana=med, q1=q1, q3=q3, iqr=q3 - q1, minimo=x.min(), maximo=x.max(),
                cv_pct=100 * s / m if m else np.nan, ic95_inf=m - h, ic95_sup=m + h)


def shapiro(x):
    x = np.asarray(x, dtype=float)
    if len(x) < 3 or np.ptp(x) == 0:
        return np.nan, np.nan
    return stats.shapiro(x)


def comparar(a, b, na, nb):
    a, b = np.asarray(a, float), np.asarray(b, float)
    if na and nb:
        est, p = stats.ttest_ind(a, b, equal_var=False)
        prueba = "Welch t"
    else:
        est, p = stats.mannwhitneyu(a, b, alternative="two-sided")
        prueba = "Mann-Whitney U"
    u = stats.mannwhitneyu(a, b, alternative="two-sided").statistic
    r = 1 - 2 * u / (len(a) * len(b))
    return prueba, est, p, r


def ic_razon(a, b, n=2000):
    a, b = np.asarray(a, float), np.asarray(b, float)
    raz = np.median(RNG.choice(b, (n, len(b))), axis=1) / np.median(RNG.choice(a, (n, len(a))), axis=1)
    return np.percentile(raz, [2.5, 97.5])


def holm(ps):
    ps = np.asarray(ps, float)
    orden = np.argsort(ps)
    m = len(ps)
    aj = np.empty(m)
    acum = 0.0
    for i, j in enumerate(orden):
        acum = max(acum, min(1.0, (m - i) * ps[j]))
        aj[j] = acum
    return aj


def efecto(r):
    a = abs(r)
    return "despreciable" if a < 0.147 else "pequeño" if a < 0.33 else "mediano" if a < 0.474 else "grande"


CLAVES = ["estado", "repo", "variante", "consulta", "metodo", "grupo"]
desc_rows, norm_rows = [], []
if not crudo.empty:
    for k, g in crudo.groupby(CLAVES):
        d = dict(zip(CLAVES, k))
        d.update(describir(g["ms"]))
        d["paginas"] = g["paginas"].median()
        d["fallos_cache"] = g["miss"].median()
        d["filas"] = g["filas"].mode().iloc[0]
        desc_rows.append(d)
        w, p = shapiro(g["ms"])
        norm_rows.append(dict(zip(CLAVES, k), n=len(g), W=w, p=p, normal=bool(p >= ALFA) if not np.isnan(p) else False))
if not rul.empty:
    for r, g in rul.groupby("ruleset"):
        w, p = shapiro(g["carga_ms"])
        norm_rows.append(dict(estado="carga", repo=PRE + "carga", variante=r, consulta="carga", metodo=r, grupo="ruleset", n=len(g), W=w, p=p,
                              normal=bool(p >= ALFA) if not np.isnan(p) else False))
desc = pd.DataFrame(desc_rows)
norm = pd.DataFrame(norm_rows)
ES_NORMAL = {tuple(r[c] for c in CLAVES): r["normal"] for _, r in norm.iterrows()} if not norm.empty else {}

pruebas, kws = [], []


def muestra(estado, repo, consulta, metodo="sparql"):
    if crudo.empty:
        return None, False
    g = crudo[(crudo.estado == estado) & (crudo.repo == repo) & (crudo.consulta == consulta) & (crudo.metodo == metodo)]
    if g.empty:
        return None, False
    k = (estado, repo, g["variante"].iloc[0], consulta, metodo, g["grupo"].iloc[0])
    return g["ms"].values, ES_NORMAL.get(k, False)


def agregar(familia, hip, na_, nb_, a, b, norm_a, norm_b, **extra):
    if a is None or b is None or len(a) < 2 or len(b) < 2:
        return
    try:
        prueba, est, p, r = comparar(a, b, norm_a, norm_b)
    except ValueError:
        return
    lo, hi = ic_razon(a, b)
    d = dict(familia=familia, hipotesis_nula=hip, a=na_, b=nb_, n_a=len(a), n_b=len(b), mediana_a=np.median(a), mediana_b=np.median(b),
             razon=np.median(b) / np.median(a) if np.median(a) else np.nan, razon_ic95_inf=lo, razon_ic95_sup=hi,
             media_a=np.mean(a), desv_a=np.std(a, ddof=1), media_b=np.mean(b), desv_b=np.std(b, ddof=1),
             prueba=prueba, estadistico=est, p=p, r=r, efecto=efecto(r))
    d.update(extra)
    pruebas.append(d)


if not crudo.empty:
    qref = sorted(crudo[(crudo.estado == "caliente") & (crudo.repo == REF)]["consulta"].unique())
    for v in VEST:
        rid = PRE + v["repo"]
        if v["repo"] in ("ref", "texto"):
            continue
        for q in qref:
            a, na = muestra("caliente", REF, q)
            b, nb = muestra("caliente", rid, q)
            agregar("indices", f"{q} tarda lo mismo con y sin el cambio ({v['nombre']})", "Referencia", v["nombre"], a, b, na, nb,
                    consulta=q, dirigida=q in v.get("dirigidas", []), estado="caliente", metodo="sparql")
    for estado in ["caliente", "frio"]:
        sub = crudo[(crudo.estado == estado) & (crudo.repo == TEX)]
        for q, g in sub.groupby("consulta"):
            grupos = {m: gg["ms"].values for m, gg in g.groupby("metodo")}
            if len(grupos) == 3 and all(len(x) > 1 for x in grupos.values()):
                h, p = stats.kruskal(*grupos.values())
                kws.append(dict(familia=f"texto_{estado}", consulta=q, prueba="Kruskal-Wallis H", estadistico=h, p=p,
                                hipotesis_nula=f"FILTER, Lucene y FTS tardan lo mismo en {q}"))
            for m1, m2 in combinations(["filter", "lucene", "fts"], 2):
                a, na = muestra(estado, TEX, q, m1)
                b, nb = muestra(estado, TEX, q, m2)
                agregar(f"texto_{estado}", f"{m1} y {m2} tardan lo mismo en {q}", m1, m2, a, b, na, nb, consulta=q, estado=estado)
    if not fri.empty:
        for (repo, q, m), _ in crudo[crudo.estado == "frio"].groupby(["repo", "consulta", "metodo"]):
            a, na = muestra("caliente", repo, q, m)
            b, nb = muestra("frio", repo, q, m)
            agregar("frio_vs_caliente", f"{q}/{m} tarda lo mismo en frio y en caliente", "caliente", "frio", a, b, na, nb, consulta=q, metodo=m, repo=repo)
    for ec in EST_CACHE:
        for (repo, q, m), _ in crudo[crudo.estado == ec].groupby(["repo", "consulta", "metodo"]):
            a, na = muestra("caliente", repo, q, m)
            b, nb = muestra(ec, repo, q, m)
            agregar("cache", f"{q}/{m} tarda lo mismo con la cache normal y con {ec}", "cache normal", ec, a, b, na, nb, consulta=q, metodo=m, repo=repo)
    ref = crudo[(crudo.estado == "caliente") & (crudo.repo == REF) & crudo.grupo.isin(["baja", "media", "alta"])]
    if not ref.empty and ref.grupo.nunique() == 3:
        niv = {n: ref[ref.grupo == n]["ms"].values for n in ["baja", "media", "alta"]}
        h, p = stats.kruskal(*niv.values())
        kws.append(dict(familia="complejidad", consulta="conjunto", prueba="Kruskal-Wallis H", estadistico=h, p=p,
                        hipotesis_nula="Las consultas baja, media y alta tardan lo mismo"))
        for n1, n2 in combinations(["baja", "media", "alta"], 2):
            agregar("complejidad", f"Las consultas {n1} y {n2} tardan lo mismo", n1, n2, niv[n1], niv[n2], False, False, consulta="conjunto")
if not rul.empty and rul.ruleset.nunique() > 1:
    gr = {r: g["carga_ms"].dropna().values for r, g in rul.groupby("ruleset")}
    if all(len(x) > 1 for x in gr.values()):
        h, p = stats.kruskal(*gr.values())
        kws.append(dict(familia="rulesets", consulta="carga", prueba="Kruskal-Wallis H", estadistico=h, p=p, hipotesis_nula="Los rulesets cargan en el mismo tiempo"))
    nr = {r: bool(norm[(norm.grupo == "ruleset") & (norm.metodo == r)]["normal"].iloc[0]) if not norm.empty and ((norm.grupo == "ruleset") & (norm.metodo == r)).any() else False for r in gr}
    if RULE_REF in gr:
        for r in gr:
            if r != RULE_REF:
                agregar("rulesets", f"{r} carga en el mismo tiempo que {RULE_REF}", RULE_REF, r, gr[RULE_REF], gr[r], nr[RULE_REF], nr[r], consulta="carga")
REF_OP = next((v["id"] for v in cfg.get("variantes_opciones", []) if not v.get("cambio")), None)
if not opc.empty and REF_OP:
    o = opc[opc.codigo == 200]
    for (vid, q), g in o.groupby(["id", "consulta"]):
        if vid == REF_OP:
            continue
        a = o[(o.id == REF_OP) & (o.consulta == q)]["ms"].values
        agregar("opciones", f"{q} tarda lo mismo en la referencia y en {vid}", REF_OP, vid, a, g["ms"].values, False, False, consulta=q, id=vid)

pr = pd.DataFrame(pruebas)
kw = pd.DataFrame(kws)
for df in (pr, kw):
    if not df.empty:
        df["p_holm"] = np.nan
        for fam, idx in df.groupby("familia").groups.items():
            df.loc[idx, "p_holm"] = holm(df.loc[idx, "p"].values)
        df["significativo"] = np.where(df["p_holm"] < ALFA, "Sí", "No")

der = []
if not cal.empty:
    c2 = num(cal.copy(), ["ronda", "ms"])
    for (repo, q, m), g in c2.groupby(["repo", "consulta", "metodo"]):
        if g["ronda"].nunique() > 2:
            rho, p = stats.spearmanr(g["ronda"], g["ms"])
            der.append(dict(repo=repo, consulta=q, metodo=m, rho=rho, p=p))
der = pd.DataFrame(der)
if not der.empty:
    der["p_holm"] = holm(der["p"].fillna(1).values)
    der["deriva_significativa"] = np.where(der["p_holm"] < ALFA, "Sí", "No")

for nombre, df in [("descriptivas", desc), ("normalidad", norm), ("pruebas", pr), ("kruskal", kw), ("deriva", der)]:
    if not df.empty:
        df.to_csv(OUT / f"analisis_{nombre}.csv", index=False, encoding="utf-8-sig")

esr = num(leer("escala_resumen.csv"), ["tamano_m", "triples_dataset", "partes", "carga_min", "carga_partes_s", "triples_por_s", "conector_lucene_ms",
                                        "explicitas_wb", "deducidas_wb", "total_wb", "disco_mb", "graphdb_mb_carga", "graphdb_mb_consultas", "arranque_s"])
esc_carga = num(leer("crudo/escala_carga.csv"), ["tamano_m", "parte", "triples", "ms", "acumulado_triples", "acumulado_min"])
esc_raw = num(leer("crudo/escala_caliente.csv"), ["tamano_m", "ronda", "orden", "ms", "paginas", "miss", "filas", "codigo"])
esc_fri = num(leer("crudo/escala_frio.csv"), ["tamano_m", "ronda", "orden", "ms", "paginas", "miss", "filas", "codigo"])
esc_arr = num(leer("crudo/escala_arranque.csv"), ["tamano_m", "reinicio", "graphdb_ms", "repo_listo_ms"])
incid = leer("incidentes.csv")
ESC_REF, ESC_TEX = PRE + "esc_ref", PRE + "esc_texto"
esc_cal = esc_raw[esc_raw.codigo == 200].copy() if not esc_raw.empty else esc_raw
EK = ["tamano_m", "repo", "variante", "consulta", "metodo", "grupo"]
esc_desc = pd.DataFrame()
esc_err = pd.DataFrame()
if not esc_cal.empty:
    filas_ = []
    for k, g in esc_cal.groupby(EK):
        d = dict(zip(EK, k))
        d.update(describir(g["ms"]))
        d["paginas"] = g["paginas"].median()
        d["filas"] = g["filas"].mode().iloc[0]
        w, p = shapiro(g["ms"])
        d["normal"] = bool(p >= ALFA) if not np.isnan(p) else False
        filas_.append(d)
    esc_desc = pd.DataFrame(filas_)
if not esc_raw.empty:
    e2 = esc_raw[esc_raw.codigo != 200]
    if len(e2):
        esc_err = e2.groupby(["tamano_m", "repo", "consulta", "metodo", "codigo"]).size().reset_index(name="veces")


def emed(t, repo, q, m="sparql", campo="mediana"):
    if esc_desc.empty:
        return np.nan
    d = esc_desc[(esc_desc.tamano_m == t) & (esc_desc.repo == repo) & (esc_desc.consulta == q) & (esc_desc.metodo == m)]
    return d[campo].iloc[0] if len(d) else np.nan


def emuestra(t, repo, q, m="sparql"):
    g = esc_cal[(esc_cal.tamano_m == t) & (esc_cal.repo == repo) & (esc_cal.consulta == q) & (esc_cal.metodo == m)]
    if g.empty:
        return None, False
    d = esc_desc[(esc_desc.tamano_m == t) & (esc_desc.repo == repo) & (esc_desc.consulta == q) & (esc_desc.metodo == m)]
    return g["ms"].values, bool(d["normal"].iloc[0]) if len(d) else False


esc_tests = []


def eprueba(familia, t, na_, nb_, a, b, norm_a, norm_b, **extra):
    if a is None or b is None or len(a) < 2 or len(b) < 2:
        return
    try:
        prueba, est, p, r = comparar(a, b, norm_a, norm_b)
    except ValueError:
        return
    lo, hi = ic_razon(a, b)
    d = dict(familia=familia, tamano_m=t, a=na_, b=nb_, mediana_a=np.median(a), mediana_b=np.median(b),
             razon=np.median(b) / np.median(a) if np.median(a) else np.nan, razon_ic95_inf=lo, razon_ic95_sup=hi,
             prueba=prueba, estadistico=est, p=p, r=r, efecto=efecto(r))
    d.update(extra)
    esc_tests.append(d)


TAMS = sorted(esc_cal["tamano_m"].unique()) if not esc_cal.empty else []
for t in TAMS:
    for v in VEST:
        rid = PRE + "esc_" + v["repo"]
        for q in v.get("dirigidas", []):
            a, na = emuestra(t, ESC_REF, q)
            b, nb = emuestra(t, rid, q)
            eprueba("escala_indices", t, "Referencia", v["nombre"], a, b, na, nb, consulta=q)
    for q in sorted(esc_cal[(esc_cal.tamano_m == t) & (esc_cal.repo == ESC_TEX) & (esc_cal.grupo == "texto")]["consulta"].unique()):
        for m in ["lucene", "fts"]:
            a, na = emuestra(t, ESC_TEX, q, "filter")
            b, nb = emuestra(t, ESC_TEX, q, m)
            eprueba("escala_texto", t, "filter", m, a, b, na, nb, consulta=q)
    a, na = emuestra(t, ESC_TEX, "WT", "filter")
    b, nb = emuestra(t, ESC_TEX, "WT", "fts")
    eprueba("escala_texto", t, "filter", "fts", a, b, na, nb, consulta="WT (reseñas WatDiv)")
esc_pr = pd.DataFrame(esc_tests)
if not esc_pr.empty:
    esc_pr["p_holm"] = np.nan
    for fam, idx in esc_pr.groupby("familia").groups.items():
        esc_pr.loc[idx, "p_holm"] = holm(esc_pr.loc[idx, "p"].values)
    esc_pr["significativo"] = np.where(esc_pr["p_holm"] < ALFA, "Sí", "No")

esc_tend = []
if len(TAMS) > 1:
    for (repo, q, m), g in esc_cal[esc_cal.repo.isin([ESC_REF, ESC_TEX])].groupby(["repo", "consulta", "metodo"]):
        if g["tamano_m"].nunique() < 2:
            continue
        rho, p = stats.spearmanr(g["tamano_m"], g["ms"])
        t0, t1 = g["tamano_m"].min(), g["tamano_m"].max()
        m0, m1 = g[g.tamano_m == t0]["ms"].median(), g[g.tamano_m == t1]["ms"].median()
        esc_tend.append(dict(repo=repo, consulta=q, metodo=m, grupo=g["grupo"].iloc[0], tamano_min=t0, tamano_max=t1, mediana_min=m0, mediana_max=m1,
                             crecimiento=m1 / m0 if m0 else np.nan, rho=rho, p=p))
esc_tend = pd.DataFrame(esc_tend)
if not esc_tend.empty:
    esc_tend["p_holm"] = holm(esc_tend["p"].fillna(1).values)
    esc_tend["crece_con_la_carga"] = np.where((esc_tend["p_holm"] < ALFA) & (esc_tend["rho"] > 0), "Sí", "No")
for nombre, df in [("escala_descriptivas", esc_desc), ("escala_pruebas", esc_pr), ("escala_tendencia", esc_tend)]:
    if not df.empty:
        df.to_csv(OUT / f"analisis_{nombre}.csv", index=False, encoding="utf-8-sig")


plt.rcParams.update({"font.family": "Calibri", "font.size": 9, "axes.edgecolor": "#333333", "axes.linewidth": 0.6, "figure.dpi": 160})
COLORES = {"filter": "#ffffff", "lucene": "#9e9e9e", "fts": "#3f3f3f"}
ETIQ = {"filter": "FILTER CONTAINS", "lucene": "Conector Lucene", "fts": "FTS integrado", "sparql": "SPARQL"}
pngs = []


def caja(ax, datos, etiquetas, colores):
    b = ax.boxplot(datos, tick_labels=etiquetas, patch_artist=True, widths=0.6, medianprops=dict(color="black", linewidth=1.2),
                   flierprops=dict(marker=".", markersize=3, color="#555555"))
    for i, p in enumerate(b["boxes"]):
        p.set_facecolor(colores[i % len(colores)])
        p.set_edgecolor("#333333")
    ax.grid(axis="y", color="#e0e0e0", linewidth=0.5)
    ax.set_axisbelow(True)


def guardar(fig, nombre, titulo):
    p = FIG / nombre
    fig.tight_layout()
    fig.savefig(p)
    plt.close(fig)
    pngs.append((p, titulo))


if not crudo.empty:
    sub = crudo[(crudo.estado == "caliente") & (crudo.repo == REF) & crudo.grupo.isin(["baja", "media", "alta"])]
    if not sub.empty:
        qs = sorted(sub.consulta.unique(), key=lambda q: ("BMA".index(q[0]), q))
        fig, ax = plt.subplots(figsize=(7.5, 3.2))
        caja(ax, [sub[sub.consulta == q]["ms"].values for q in qs], [q.split("_")[0] for q in qs],
             [{"B": "#ffffff", "M": "#bdbdbd", "A": "#6e6e6e"}[q[0]] for q in qs])
        ax.set_ylabel("Tiempo (ms)")
        ax.set_title("Complejidad de las consultas (referencia, en caliente)")
        guardar(fig, "complejidad.png", "Complejidad de las consultas")
    pares = [(PRE + v["repo"], q, v["nombre"]) for v in VEST for q in v.get("dirigidas", [])]
    if pares:
        fig, axs = plt.subplots(1, len(pares), figsize=(1.6 * len(pares) + 1, 2.8), squeeze=False)
        for ax, (rid, q, nom) in zip(axs[0], pares):
            a = crudo[(crudo.estado == "caliente") & (crudo.repo == REF) & (crudo.consulta == q)]["ms"].values
            b = crudo[(crudo.estado == "caliente") & (crudo.repo == rid) & (crudo.consulta == q)]["ms"].values
            if len(a) and len(b):
                caja(ax, [a, b], ["con", "sin"], ["#ffffff", "#8c8c8c"])
            ax.set_title(f"{q.split('_')[0]}\n{nom.replace('Sin ', '')}", fontsize=7)
        axs[0][0].set_ylabel("Tiempo (ms)")
        guardar(fig, "indices.png", "Consultas dirigidas con y sin cada índice")
    from matplotlib.patches import Patch
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
    for estado in ["caliente", "frio"]:
        sub = crudo[(crudo.estado == estado) & (crudo.repo == TEX)]
        if sub.empty:
            continue
        qs = sorted(sub.consulta.unique())
        datos, etq, col = [], [], []
        for q in qs:
            for m in ["filter", "lucene", "fts"]:
                v = sub[(sub.consulta == q) & (sub.metodo == m)]["ms"].values
                if len(v):
                    datos.append(v); etq.append(q if m == "lucene" else ""); col.append(COLORES[m])
        fig, ax = plt.subplots(figsize=(7.5, 3.3))
        caja(ax, datos, etq, col)
        ax.set_yscale("log")
        lo, hi = min(np.min(d) for d in datos), max(np.max(d) for d in datos)
        ax.yaxis.set_major_locator(FixedLocator([v for v in [1, 2, 3, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000] if lo / 1.5 <= v <= hi * 1.5]))
        ax.yaxis.set_minor_locator(NullLocator())
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
        ax.set_ylabel("Tiempo (ms, escala log)")
        ax.set_title(f"Búsquedas de texto ({estado})")
        fig.legend(handles=[Patch(facecolor=COLORES[m], edgecolor="#333333") for m in COLORES], labels=[ETIQ[m] for m in COLORES],
                   loc="lower center", ncol=3, frameon=False, fontsize=8)
        fig.tight_layout(rect=(0, 0.08, 1, 1))
        p = FIG / f"texto_{estado}.png"
        fig.savefig(p)
        plt.close(fig)
        pngs.append((p, f"Búsquedas de texto en {estado}"))
    if EST_CACHE:
        ec = EST_CACHE[0]
        filas = []
        for (repo, q, m), g in crudo[crudo.estado == ec].groupby(["repo", "consulta", "metodo"]):
            a = crudo[(crudo.estado == "caliente") & (crudo.repo == repo) & (crudo.consulta == q) & (crudo.metodo == m)]["ms"]
            filas.append((f"{q.split('_')[0]}{'' if m == 'sparql' else '/' + m}", a.median(), g["ms"].median()))
        if filas:
            fig, ax = plt.subplots(figsize=(8, 3.2))
            x = np.arange(len(filas))
            ax.bar(x - 0.2, [f[1] for f in filas], 0.4, color="#ffffff", edgecolor="#333333", label="cache normal")
            ax.bar(x + 0.2, [f[2] for f in filas], 0.4, color="#7f7f7f", edgecolor="#333333", label=ec.replace("_", " "))
            ax.set_xticks(x)
            ax.set_xticklabels([f[0] for f in filas], rotation=60, fontsize=7)
            ax.set_ylabel("Mediana (ms)")
            ax.legend(frameon=False, fontsize=8)
            ax.grid(axis="y", color="#e0e0e0", linewidth=0.5)
            ax.set_title("Cache de páginas normal contra reducida")
            guardar(fig, "cache.png", "Cache de páginas normal contra reducida")
if not rul.empty:
    orden = [r for r in cfg.get("rulesets_carga", sorted(rul.ruleset.unique())) if r in set(rul.ruleset)]
    fig, ax = plt.subplots(figsize=(6.5, 2.9))
    caja(ax, [rul[rul.ruleset == r]["carga_ms"].dropna().values for r in orden], orden, ["#8c8c8c" if r == RULE_REF else "#ffffff" for r in orden])
    ax.set_ylabel("Tiempo de carga (ms)")
    ax.set_title("Costo de carga por ruleset")
    guardar(fig, "rulesets.png", "Costo de carga por ruleset")

ER = esr[esr.repo == ESC_REF].sort_values("tamano_m") if not esr.empty else pd.DataFrame()
if len(ER) and ER["estado"].eq("completo").any():
    E = ER[ER.estado == "completo"]
    fig, axs = plt.subplots(1, 3, figsize=(9.5, 3.0))
    axs[0].plot(E["triples_dataset"] / 1e6, E["carga_min"], "o-", color="#333333")
    axs[0].set_xlabel("Millones de triples"); axs[0].set_ylabel("Minutos"); axs[0].set_title("Tiempo de carga")
    axs[1].plot(E["triples_dataset"] / 1e6, E["triples_por_s"] / 1000, "o-", color="#333333")
    axs[1].set_xlabel("Millones de triples"); axs[1].set_ylabel("Miles de triples/s"); axs[1].set_title("Velocidad de carga")
    axs[2].plot(E["triples_dataset"] / 1e6, E["disco_mb"] / 1024, "o-", color="#333333", label="disco (GB)")
    axs[2].plot(E["triples_dataset"] / 1e6, pd.to_numeric(E["graphdb_mb_consultas"], errors="coerce") / 1024, "s--", color="#8c8c8c", label="memoria GraphDB (GB)")
    axs[2].set_xlabel("Millones de triples"); axs[2].set_title("Disco y memoria"); axs[2].legend(frameon=False, fontsize=7)
    for ax in axs:
        ax.grid(color="#e0e0e0", linewidth=0.5)
    guardar(fig, "escala_carga.png", "Escala: carga, velocidad, disco y memoria")
if not esc_desc.empty and len(TAMS) > 1:
    d = esc_desc[esc_desc.repo == ESC_REF]
    fig, ax = plt.subplots(figsize=(7.5, 3.4))
    estilos = {"watdiv_L": ("o-", "#000000", "WatDiv lineales"), "watdiv_S": ("s-", "#444444", "WatDiv estrella"), "watdiv_F": ("^-", "#777777", "WatDiv copo de nieve"),
               "watdiv_C": ("D-", "#aaaaaa", "WatDiv complejas"), "baja": ("o--", "#000000", "CURIOCITY baja"), "media": ("s--", "#555555", "CURIOCITY media"),
               "alta": ("^--", "#999999", "CURIOCITY alta"), "texto_watdiv": ("x:", "#000000", "Texto WatDiv (FILTER)")}
    for gru, (est_, col_, lab) in estilos.items():
        s = d[d.grupo == gru].groupby("tamano_m")["mediana"].median()
        if len(s) > 1:
            ax.plot(s.index, s.values, est_, color=col_, label=lab, markersize=4)
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlabel("Millones de triples de WatDiv"); ax.set_ylabel("Mediana (ms)")
    ax.set_title("Tiempo de las consultas al crecer la carga (referencia)")
    ax.legend(frameon=False, fontsize=7, ncol=2); ax.grid(color="#e0e0e0", linewidth=0.5)
    guardar(fig, "escala_consultas.png", "Escala: tiempo de las consultas según el volumen")
if not esc_pr.empty and (esc_pr.familia == "escala_indices").any():
    d = esc_pr[esc_pr.familia == "escala_indices"]
    fig, ax = plt.subplots(figsize=(7.5, 3.2))
    for (b, q), g in d.groupby(["b", "consulta"]):
        g = g.sort_values("tamano_m")
        ax.errorbar(g["tamano_m"], g["razon"], yerr=[g["razon"] - g["razon_ic95_inf"], g["razon_ic95_sup"] - g["razon"]], fmt="o-", capsize=3, markersize=4,
                    label=f"{b.replace('Sin ', 'sin ')} ({q.split('_')[0]})")
    ax.axhline(1, color="#999999", linewidth=0.8, linestyle="--")
    ax.set_xscale("log"); ax.set_xlabel("Millones de triples de WatDiv"); ax.set_ylabel("Razón sin / con índice")
    ax.set_title("¿Se mantiene el efecto de cada índice al crecer la carga?")
    ax.legend(frameon=False, fontsize=7); ax.grid(color="#e0e0e0", linewidth=0.5)
    guardar(fig, "escala_indices.png", "Escala: efecto de cada índice según el volumen")


TOL = 15
MIN_INST = 20


def corto(u):
    u = str(u)
    neg = u.startswith("^")
    u = u.lstrip("^")
    for p, ns in (("ecrm:", "http://erlangen-crm.org/170309/"), ("rdfs:", "http://www.w3.org/2000/01/rdf-schema#"), ("rdf:", "http://www.w3.org/1999/02/22-rdf-syntax-ns#"),
                  ("owl:", "http://www.w3.org/2002/07/owl#"), ("time:", "http://www.w3.org/2006/time#"), ("cit:", "http://curiocity.org/")):
        if u.startswith(ns):
            u = p + u[len(ns):]
            break
    return ("^" if neg else "") + u


def comparar_tabla(real, datos, clave, pz_r, pz_d):
    t = pd.merge(real, datos, on=clave, how="outer", suffixes=("_real", "_datos")).fillna(0)
    t["por_pieza_real"] = t["n_real"] / pz_r
    t["por_pieza_datos"] = t["n_datos"] / pz_d
    t["dif"] = np.where(t["n_real"] > 0, 100 * (t["por_pieza_datos"] / t["por_pieza_real"].replace(0, np.nan) - 1), np.nan)
    t["estado"] = np.select(
        [t["n_datos"] == 0, t["n_real"] == 0, t["n_real"] < MIN_INST, t["dif"].abs() <= TOL],
        ["falta en la carga", "no está en los reales", "pocas en los reales (solo indicativo)", "igual"], "proporción distinta")
    t[clave] = t[clave].map(corto)
    return t.sort_values("n_real", ascending=False)


def calidad_datos():
    dq = OUT / "calidad"
    if not dq.exists() or not (dq / "C4_propiedades_por_pieza.csv").exists():
        return None
    usados_txt = OUT / "datos_usados.txt"
    usados = usados_txt.read_text(encoding="utf-8-sig").strip() if usados_txt.exists() else ""
    ref = cfg.get("calidad", {}).get("referencia", "reales")
    es_real = Path(usados).name == ref

    def csv(nombre):
        p = dq / nombre
        d = pd.read_csv(p, encoding="utf-8-sig", dtype=str) if p.exists() and p.stat().st_size > 0 else pd.DataFrame()
        for c in ("n", "piezas"):
            if c in d.columns:
                d[c] = pd.to_numeric(d[c], errors="coerce")
        return d

    nombres = ["C1_clases", "C2_propiedades", "C3_cobertura_piezas", "C4_propiedades_por_pieza", "C5_enlaces_sin_tipo"]
    datos = {n: csv(n + ".csv") for n in nombres}
    real = {n: (csv("real_" + n + ".csv") if (dq / ("real_" + n + ".csv")).exists() else datos[n]) for n in nombres}
    pz_r = float(real["C4_propiedades_por_pieza"]["piezas"].iloc[0])
    pz_d = float(datos["C4_propiedades_por_pieza"]["piezas"].iloc[0])
    sin_ni = lambda d: d[d["clase"] != "http://www.w3.org/2002/07/owl#NamedIndividual"]
    clases = comparar_tabla(sin_ni(real["C1_clases"]), sin_ni(datos["C1_clases"]), "clase", pz_r, pz_d)
    props = comparar_tabla(real["C2_propiedades"], datos["C2_propiedades"], "propiedad", pz_r, pz_d)
    cob = pd.merge(real["C3_cobertura_piezas"], datos["C3_cobertura_piezas"], on="propiedad", how="outer", suffixes=("_real", "_datos")).fillna(0)
    cob["pct_real"] = 100 * cob["n_real"] / pz_r
    cob["pct_datos"] = 100 * cob["n_datos"] / pz_d
    cob["dif_puntos"] = cob["pct_datos"] - cob["pct_real"]
    cob["propiedad"] = cob["propiedad"].map(corto)
    cob = cob.sort_values("pct_real", ascending=False)

    cq = pd.DataFrame()
    cr = csv("consultas_reales.csv")
    if not ver.empty and not cr.empty:
        v_ = ver.copy()
        v_ = v_[((v_.repo == REF) & (v_.metodo == "sparql")) | ((v_.repo == TEX) & (v_.metodo == "filter"))]
        v_ = v_.drop_duplicates(["consulta", "metodo"])[["consulta", "metodo", "resultado"]]
        cr = cr.drop_duplicates(["consulta", "metodo"])[["consulta", "metodo", "resultado"]]
        cq = pd.merge(cr, v_, on=["consulta", "metodo"], how="outer", suffixes=("_real", "_datos"))
        for c in ("resultado_real", "resultado_datos"):
            cq[c] = pd.to_numeric(cq[c], errors="coerce")
        tipo = []
        for q, m in zip(cq["consulta"], cq["metodo"]):
            archivos_q = list((OUT / "consultas").rglob((q + "_filter" if m == "filter" else q) + ".rq"))
            txt = archivos_q[0].read_text(encoding="utf-8") if archivos_q else ""
            tipo.append("una" if VARS.get("PIEZA") and VARS["PIEZA"] in txt else "limite" if "LIMIT" in txt.upper() else "")
        cq["tipo"] = tipo
        cq["consulta"] = np.where(cq["metodo"] == "filter", cq["consulta"] + " (FILTER)", cq["consulta"])
        cq["razon_por_pieza"] = (cq["resultado_datos"] / pz_d) / (cq["resultado_real"] / pz_r)
        cq["estado"] = np.select(
            [cq["tipo"] == "una", (cq["resultado_real"] > 0) & (cq["resultado_datos"].fillna(0) == 0), cq["resultado_real"].fillna(0) == 0,
             cq["tipo"] == "limite", cq["razon_por_pieza"].between(0.8, 1.25), cq["razon_por_pieza"] < 0.8],
            ["sobre una pieza concreta (no se compara)", "SIN RESULTADOS en la carga", "sin resultados en los reales", "tamaño fijo (LIMIT)",
             "proporcional", "crece menos que las piezas"], "crece más que las piezas")
        cq = cq.sort_values("consulta")

    faltan_c = clases[clases.estado == "falta en la carga"]["clase"].tolist()
    sobran_c = clases[clases.estado == "no está en los reales"]["clase"].tolist()
    faltan_p = props[props.estado == "falta en la carga"]["propiedad"].tolist()
    sobran_p = props[props.estado == "no está en los reales"]["propiedad"].tolist()
    sin_tipo_r = int(real["C5_enlaces_sin_tipo"]["n"].iloc[0])
    sin_tipo_d = int(datos["C5_enlaces_sin_tipo"]["n"].iloc[0])
    cob_max = float(cob["dif_puntos"].abs().max()) if len(cob) else np.nan
    cl_eval = clases[clases.estado.isin(["igual", "proporción distinta"])]
    pr_eval = props[props.estado.isin(["igual", "proporción distinta"])]
    ok_c = int((cl_eval.estado == "igual").sum())
    ok_p = int((pr_eval.estado == "igual").sum())
    q_eval = cq[~cq.estado.isin(["sobre una pieza concreta (no se compara)", "sin resultados en los reales"])] if not cq.empty else cq
    q_sin = q_eval[q_eval.estado == "SIN RESULTADOS en la carga"] if not q_eval.empty else q_eval
    q_prop = q_eval[q_eval.estado.isin(["proporcional", "tamaño fijo (LIMIT)"])] if not q_eval.empty else q_eval
    lista = lambda xs: ", ".join(xs[:6]) + (" …" if len(xs) > 6 else "")
    resumen = [
        ("Piezas", pz_r, pz_d, f"la carga tiene ×{pz_d / pz_r:.2f} las piezas reales; lo demás se compara por pieza"),
        ("Clases usadas", int((clases.n_real > 0).sum()), int((clases.n_datos > 0).sum()),
         "las mismas" if not faltan_c and not sobran_c else f"faltan: {lista(faltan_c) or 'ninguna'}; sobran: {lista(sobran_c) or 'ninguna'}"),
        ("Propiedades usadas", int((props.n_real > 0).sum()), int((props.n_datos > 0).sum()),
         "las mismas" if not faltan_p and not sobran_p else f"faltan: {lista(faltan_p) or 'ninguna'}; sobran: {lista(sobran_p) or 'ninguna'}"),
        ("Propiedades distintas por pieza (media)", round(float(real["C4_propiedades_por_pieza"]["n"].iloc[0]), 2),
         round(float(datos["C4_propiedades_por_pieza"]["n"].iloc[0]), 2), "cuántas propiedades distintas tiene cada pieza"),
        ("Enlaces a objetos sin tipo", sin_tipo_r, sin_tipo_d, "0 = no hay enlaces rotos"),
        ("Cobertura de propiedades en las piezas (dif. máx., puntos)", "", round(cob_max, 1), "% de piezas que tienen cada propiedad, reales contra carga"),
        (f"Clases con la misma proporción por pieza (±{TOL} %)", len(cl_eval), ok_c, f"de las clases con {MIN_INST} o más instancias reales"),
        (f"Propiedades con la misma proporción por pieza (±{TOL} %)", len(pr_eval), ok_p, f"de las propiedades con {MIN_INST} o más usos reales"),
        ("Consultas del framework que dan resultados", len(q_eval), len(q_eval) - len(q_sin), "si una da 0 en la carga y no en los reales, falta algo"),
        ("Consultas proporcionales a las piezas", len(q_eval), len(q_prop), "razón por pieza entre 0.8 y 1.25, o igual si tienen LIMIT"),
    ]
    graves = []
    if faltan_c or faltan_p:
        graves.append("faltan clases o propiedades")
    if sobran_c or sobran_p:
        graves.append("hay clases o propiedades que no están en los reales")
    if sin_tipo_d > sin_tipo_r:
        graves.append("hay enlaces rotos")
    if len(q_sin):
        graves.append(f"{len(q_sin)} consultas sin resultados")
    if pd.notna(cob_max) and cob_max > 5:
        graves.append("la cobertura de propiedades en las piezas cambia")
    distintas = [f"{r.clase} {r.dif:+.0f} %" for r in cl_eval.itertuples() if r.estado != "igual"]
    if es_real:
        veredicto = "La corrida usa los datos reales: se comparan consigo mismos."
    elif graves:
        veredicto = "Revisar: " + "; ".join(graves) + "."
    else:
        veredicto = "Misma estructura que los datos reales: mismas clases y propiedades, sin enlaces rotos y todas las consultas dan resultados."
        if distintas:
            veredicto += " Proporción distinta en: " + ", ".join(distintas) + "."
    return dict(resumen=pd.DataFrame(resumen, columns=["Indicador", "Reales", "Datos de la corrida", "Lectura"]), veredicto=veredicto,
                clases=clases, props=props, cob=cob, consultas=cq, ref=ref, usados=usados, es_real=es_real)


try:
    CAL = calidad_datos()
except Exception as e:
    print(f"   calidad de los datos: no se pudo calcular ({e})")
    CAL = None

AZUL = "1F4E78"
F_TIT = Font(name="Calibri", size=16, bold=True, color=AZUL)
F_SUB = Font(name="Calibri", size=10, italic=True, color="595959")
F_SEC = Font(name="Calibri", size=12, bold=True, color=AZUL)
VERDE = PatternFill("solid", fgColor="C6EFCE")
GRIS = PatternFill("solid", fgColor="EDEDED")
wb = Workbook()
_ntab = [0]

COLS = {
    "estado": "Estado", "repo": "Repositorio", "variante": "Variante", "consulta": "Consulta", "metodo": "Método", "grupo": "Grupo",
    "n": "n", "media": "Media (ms)", "desv": "DE (ms)", "mediana": "Mediana (ms)", "q1": "Q1 (ms)", "q3": "Q3 (ms)", "iqr": "RIC (ms)",
    "minimo": "Mín (ms)", "maximo": "Máx (ms)", "cv_pct": "CV (%)", "ic95_inf": "IC95 inf (ms)", "ic95_sup": "IC95 sup (ms)",
    "paginas": "Páginas", "fallos_cache": "Fallos de caché", "filas": "Filas", "W": "W", "p": "p", "normal": "Normal",
    "familia": "Familia", "hipotesis_nula": "Hipótesis nula", "a": "Grupo A", "b": "Grupo B", "n_a": "n A", "n_b": "n B",
    "mediana_a": "Mediana A (ms)", "mediana_b": "Mediana B (ms)", "razon": "Razón B/A", "razon_ic95_inf": "Razón IC95 inf",
    "razon_ic95_sup": "Razón IC95 sup", "media_a": "Media A (ms)", "desv_a": "DE A (ms)", "media_b": "Media B (ms)", "desv_b": "DE B (ms)",
    "prueba": "Prueba", "estadistico": "Estadístico", "r": "r (efecto)", "efecto": "Efecto", "p_holm": "p (Holm)", "significativo": "Significativo",
    "dirigida": "Dirigida", "id": "ID", "rho": "rho Spearman", "deriva_significativa": "Deriva significativa",
}


def fmt(h):
    hl = h.lower()
    if h in ("p", "p (Holm)") or hl.startswith("p "):
        return "0.00E+00"
    if "razón" in hl or h in ("W", "r (efecto)", "rho Spearman", "Factor", "Estadístico"):
        return "0.000"
    if "(ms)" in hl:
        return "#,##0.00"
    if "(mb)" in hl or hl == "mb":
        return "#,##0.00"
    if "(%)" in hl:
        return "0.0"
    return "#,##0" if any(k in hl for k in ["triples", "piezas", "páginas", "fallos", "explícitas", "deducidas", "total", "filas", "bytes"]) else "General"


def limpio(v):
    if isinstance(v, (np.floating, float)):
        return None if np.isnan(v) else float(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.bool_, bool)):
        return "Sí" if v else "No"
    return v


def tabla(ws, df, fila, titulo=None, col=1, colores=True, nota=None):
    """escribe df como tabla de Excel con estilo; devuelve dict con posiciones"""
    if df is None or df.empty:
        if titulo:
            ws.cell(fila, col, titulo).font = F_SEC
            ws.cell(fila + 1, col, "(sin datos en esta corrida)").font = F_SUB
        return dict(ini=fila, fin=fila + 1, sig=fila + 3, cols={})
    if titulo:
        ws.cell(fila, col, titulo).font = F_SEC
        fila += 1
    if nota:
        ws.cell(fila, col, nota).font = F_SUB
        fila += 1
    df = df.rename(columns=COLS)
    df.columns = [str(c) for c in df.columns]
    for j, h in enumerate(df.columns):
        ws.cell(fila, col + j, h)
    for i, fila_df in enumerate(df.itertuples(index=False), start=1):
        for j, v in enumerate(fila_df):
            c = ws.cell(fila + i, col + j, limpio(v))
            f = fmt(df.columns[j])
            if f != "General":
                c.number_format = f
    fin = fila + len(df)
    ref = f"{get_column_letter(col)}{fila}:{get_column_letter(col + len(df.columns) - 1)}{fin}"
    _ntab[0] += 1
    t = Table(displayName=f"T{_ntab[0]}", ref=ref)
    t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    ws.add_table(t)
    cols = {h: col + j for j, h in enumerate(df.columns)}
    if colores:
        for h, cidx in cols.items():
            rng = f"{get_column_letter(cidx)}{fila + 1}:{get_column_letter(cidx)}{fin}"
            if h in ("Significativo", "Normal", "Dirigida", "Deriva significativa"):
                ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"Sí"'], fill=VERDE))
            if h.startswith("Razón") and "IC95" not in h:
                ws.conditional_formatting.add(rng, ColorScaleRule(start_type="num", start_value=0.5, start_color="63BE7B", mid_type="num", mid_value=1,
                                                                  mid_color="FFFFFF", end_type="num", end_value=2, end_color="F8696B"))
    return dict(ini=fila, fin=fin, sig=fin + 3, cols=cols)


def ancho(ws, minimo=9, maximo=48):
    for col in ws.columns:
        largo = max((len(str(c.value)) for c in col if c.value is not None and c.row > 2), default=8)
        ws.column_dimensions[get_column_letter(col[0].column)].width = max(minimo, min(maximo, largo + 2))


def encabezado(ws, titulo, sub):
    ws["A1"] = titulo
    ws["A1"].font = F_TIT
    ws["A2"] = sub
    ws["A2"].font = F_SUB
    ws.sheet_view.showGridLines = False
    return 4


def barras(ws, info, cat, vals, ancla, titulo, eje, ancho_=17, alto=8, horizontal=False):
    if not info["cols"] or cat not in info["cols"]:
        return
    ch = BarChart()
    ch.type = "bar" if horizontal else "col"
    ch.title = titulo
    ch.y_axis.title = eje
    ch.width, ch.height = ancho_, alto
    for v in vals:
        if v in info["cols"]:
            ch.add_data(Reference(ws, min_col=info["cols"][v], min_row=info["ini"], max_row=info["fin"]), titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=info["cols"][cat], min_row=info["ini"] + 1, max_row=info["fin"]))
    ws.add_chart(ch, ancla)


wbd = Workbook()
DETALLE = {"Repos_estudio", "Opciones_detalle", "Opciones_consultas", "Indices_todas", "Texto_pares", "Complejidad_pares", "Calidad_detalle",
           "Normalidad", "Descriptivas", "Pruebas", "Estabilidad"}
ORDEN = ["Resumen", "Calidad_datos", "Indices", "Texto", "Frio_vs_caliente", "Cache_paginas", "Complejidad", "Opciones", "Rulesets", "Espacio", "Escala", "Graficos", "Dataset", "Metodologia"]


def hoja(nombre):
    if nombre in DETALLE or nombre.startswith(("Crudo_", "Escala_")):
        return wbd.create_sheet(nombre)
    return wb.create_sheet(nombre)


def med(estado, repo, consulta, metodo="sparql", campo="mediana"):
    if desc.empty:
        return np.nan
    d = desc[(desc.estado == estado) & (desc.repo == repo) & (desc.consulta == consulta) & (desc.metodo == metodo)]
    return d[campo].iloc[0] if len(d) else np.nan


def sub_pr(familia, **cond):
    if pr.empty:
        return pd.DataFrame()
    d = pr[pr.familia == familia]
    for k, v in cond.items():
        d = d[d[k] == v]
    return d


ws_res = wb.active
ws_res.title = "Resumen"

ws = hoja("Dataset")
f = encabezado(ws, "Dataset cargado", "Archivos, peso y triples de la carga. El peso en MB de los TTL es la medida para comparar cargas.")
dfa = archivos.copy()
if not dfa.empty and not grafos.empty:
    dfa = dfa.merge(grafos[["archivo", "triples", "piezas"]], on="archivo", how="left")
if not dfa.empty:
    dfa = dfa.rename(columns={"archivo": "Archivo", "tipo": "Tipo", "grafo": "Grafo con nombre", "bytes": "Bytes", "mb": "MB", "triples": "Triples en el grafo", "piezas": "Piezas"})
    tot = {c: "" for c in dfa.columns}
    tot.update({"Archivo": "TOTAL", "Bytes": dfa["Bytes"].sum(), "MB": round(dfa["Bytes"].sum() / 1048576, 3)})
    if "Triples en el grafo" in dfa:
        tot["Triples en el grafo"] = dfa["Triples en el grafo"].sum()
        tot["Piezas"] = dfa["Piezas"].sum()
    dfa = pd.concat([dfa, pd.DataFrame([tot])], ignore_index=True)
info_ds = tabla(ws, dfa, f, "Archivos")
r0 = prep[prep.repo == REF] if not prep.empty else pd.DataFrame()
if not r0.empty:
    r0 = r0.iloc[0]
    resumen_ds = pd.DataFrame([
        ("Archivos .ttl", len(archivos)), ("Peso total de los TTL (MB)", round(archivos["bytes"].sum() / 1048576, 3)),
        ("Triples explícitas (SPARQL, sin repetir)", r0["explicitas"]), ("Triples totales con inferencia (SPARQL)", r0["total"]),
        ("Sentencias explícitas (Workbench)", r0["explicitas_wb"]), ("Sentencias deducidas (Workbench)", r0["deducidas_wb"]),
        ("Sentencias totales (Workbench)", r0["total_wb"]), ("Factor de expansión (Workbench)", round(r0["total_wb"] / r0["explicitas_wb"], 3) if r0["explicitas_wb"] else None),
        ("Piezas (E22_Man-Made_Object)", r0["piezas"]), ("Tiempo de carga en la referencia (ms)", r0["carga_ms"]),
        ("Disco del repositorio de referencia (MB)", r0["disco_mb"]), ("Grafo usado en las consultas de grafo", VARS.get("GRAFO", "")),
        ("Pieza usada en las consultas de una pieza", VARS.get("PIEZA", "")),
    ], columns=["Medida", "Valor"])
    info2 = tabla(ws, resumen_ds, info_ds["sig"], "Medidas de la carga", colores=False)
    for rr in range(info2["ini"] + 1, info2["fin"] + 1):
        ws.cell(rr, 2).number_format = "#,##0.###"
if not grafos.empty:
    barras(ws, info_ds, "Archivo", ["Triples en el grafo"], "J4", "Triples por archivo", "triples")
ancho(ws)

if CAL:
    ws = hoja("Calidad_datos")
    f = encabezado(ws, "Calidad de los datos de la corrida", CAL["veredicto"])
    ws["A2"].font = Font(name="Calibri", size=11, bold=True)
    ws.cell(3, 1, f"Se comparan con los datos de referencia (carpeta datos/{CAL['ref']}). Todo se divide por el número de piezas para poder comparar cargas de distinto tamaño.").font = F_SUB
    i_c = tabla(ws, CAL["resumen"], f + 1, "Indicadores", colores=False)
    for rr_ in range(i_c["ini"] + 1, i_c["fin"] + 1):
        for cc in (2, 3):
            ws.cell(rr_, cc).number_format = "#,##0.##"
    cq = CAL["consultas"]
    if not cq.empty:
        d = cq[["consulta", "resultado_real", "resultado_datos", "razon_por_pieza", "estado"]].rename(columns={"consulta": "Consulta",
            "resultado_real": "Resultado con los reales", "resultado_datos": "Resultado con la carga", "razon_por_pieza": "Razón por pieza", "estado": "Estado"})
        i_q = tabla(ws, d, i_c["sig"], "Consultas del framework", colores=False,
                    nota="Razón por pieza = (resultado de la carga / sus piezas) ÷ (resultado real / piezas reales). 1 = proporcional.")
        c = get_column_letter(i_q["cols"]["Razón por pieza"])
        for rr_ in range(i_q["ini"] + 1, i_q["fin"] + 1):
            ws[f"{c}{rr_}"].number_format = "0.00"
        sig_ = i_q["sig"]
    else:
        sig_ = i_c["sig"]
    cl = CAL["clases"][["clase", "n_real", "n_datos", "por_pieza_real", "por_pieza_datos", "dif", "estado"]].rename(columns={
        "clase": "Clase", "n_real": "Instancias reales", "n_datos": "Instancias en la carga", "por_pieza_real": "Por pieza (reales)",
        "por_pieza_datos": "Por pieza (carga)", "dif": "Diferencia (%)", "estado": "Estado"})
    i_cl = tabla(ws, cl, sig_, "Instancias por clase", colores=False)
    for h in ("Por pieza (reales)", "Por pieza (carga)"):
        c = get_column_letter(i_cl["cols"][h])
        for rr_ in range(i_cl["ini"] + 1, i_cl["fin"] + 1):
            ws[f"{c}{rr_}"].number_format = "0.000"
    ancho(ws, maximo=60)
    ws.column_dimensions["D"].width = 70
    ws2 = hoja("Calidad_detalle")
    f2 = encabezado(ws2, "Calidad de los datos: detalle", "Uso de cada propiedad y cobertura en las piezas, reales contra la carga de la corrida.")
    pp_ = CAL["props"][["propiedad", "n_real", "n_datos", "por_pieza_real", "por_pieza_datos", "dif", "estado"]].rename(columns={
        "propiedad": "Propiedad", "n_real": "Usos reales", "n_datos": "Usos en la carga", "por_pieza_real": "Por pieza (reales)",
        "por_pieza_datos": "Por pieza (carga)", "dif": "Diferencia (%)", "estado": "Estado"})
    i_p = tabla(ws2, pp_, f2, "Usos de cada propiedad", colores=False)
    cb = CAL["cob"][["propiedad", "pct_real", "pct_datos", "dif_puntos"]].rename(columns={"propiedad": "Propiedad (^ = entrante)",
        "pct_real": "% de piezas reales (%)", "pct_datos": "% de piezas de la carga (%)", "dif_puntos": "Diferencia (puntos)"})
    tabla(ws2, cb, i_p["sig"], "Qué porcentaje de las piezas tiene cada propiedad", colores=False)
    ancho(ws2, maximo=60)

ws = hoja("Repos_estudio")
f = encabezado(ws, "Repositorios del estudio estadístico", "Mismos datos; cada uno cambia un parámetro respecto de la referencia.")
dp = prep.drop(columns=["repo"], errors="ignore").rename(columns={"crear_ms": "Creación (ms)", "carga_ms": "Carga (ms)", "explicitas_wb": "Explícitas (WB)",
    "deducidas_wb": "Deducidas (WB)", "total_wb": "Total (WB)", "explicitas": "Explícitas (SPARQL)", "total": "Total (SPARQL)", "piezas": "Piezas",
    "disco_mb": "Disco (MB)", "conector_lucene_ms": "Conector Lucene (ms)", "conector_lucene_mb": "Conector Lucene (MB)", "cambio": "Cambio"})
tabla(ws, dp, f, "Carga de cada repositorio")
info_v = None
if not ver.empty:
    vt = ver[ver.grupo == "texto"].pivot_table(index="consulta", columns="metodo", values="filas", aggfunc="first").reset_index()
    if not vt.empty:
        vt["Coinciden"] = np.where(vt[[c for c in ["filter", "lucene", "fts"] if c in vt]].nunique(axis=1) == 1, "Sí", "No")
        vt = vt.rename(columns={"consulta": "Búsqueda", "filter": "Filas FILTER", "lucene": "Filas Lucene", "fts": "Filas FTS"})
        ii = tabla(ws, vt, len(dp) + f + 4, "Verificación: las tres formas de cada búsqueda devuelven lo mismo")
        if ii["cols"].get("Coinciden"):
            c = get_column_letter(ii["cols"]["Coinciden"])
            ws.conditional_formatting.add(f"{c}{ii['ini'] + 1}:{c}{ii['fin']}", CellIsRule(operator="equal", formula=['"No"'], fill=PatternFill("solid", fgColor="FFC7CE")))
ancho(ws)

ws = hoja("Opciones")
f = encabezado(ws, "Opciones del formulario (una pasada)", "Un repositorio por opción, mismos datos. Conteos del Workbench, costos de carga, escritura y disco.")
if not opr.empty:
    o = opr.copy()
    refrow = o[o.cambio.astype(str).str.startswith("ninguno")]
    if len(refrow):
        rr = refrow.iloc[0]
        o["Carga (× ref.)"] = o["carga_ms"] / rr["carga_ms"]
        o["Disco (× ref.)"] = o["disco_mb"] / rr["disco_mb"]
        o["Insertar (× ref.)"] = o["insertar_ms"] / rr["insertar_ms"]
    o["factor"] = o["total_wb"] / o["explicitas_wb"]
    if not opc.empty:
        resp = opc[opc.rep == 1].pivot_table(index="id", columns="consulta", values="resultado", aggfunc="first")
        sel = [c for c in resp.columns if c.split("_")[0] in ("P03", "P04", "P05", "P06", "P14", "P15")]
        resp = resp[sel].rename(columns={c: "Resp. " + c.split("_")[0] for c in sel}).reset_index()
        o = o.merge(resp, on="id", how="left")
    o = o.rename(columns={"id": "ID", "grupo": "Grupo", "variante": "Variante", "cambio": "Cambio", "crear_ms": "Creación (ms)", "carga_ms": "Carga (ms)",
                          "explicitas_wb": "Explícitas (WB)", "deducidas_wb": "Deducidas (WB)", "total_wb": "Total (WB)", "explicitas": "Explícitas (SPARQL)",
                          "total": "Total (SPARQL)", "disco_mb": "Disco (MB)", "insertar_ms": "Insertar 200 (ms)", "borrar_ms": "Borrar 200 (ms)", "nota": "Nota",
                          "factor": "Factor"})
    tabla(hoja("Opciones_detalle"), o, 4, "Resultado por opción (todas las columnas)")
    clave_o = [c for c in ["ID", "Grupo", "Variante", "Carga (× ref.)", "Disco (× ref.)", "Insertar (× ref.)", "Explícitas (WB)", "Deducidas (WB)", "Factor"] if c in o.columns] + \
              [c for c in o.columns if str(c).startswith("Resp.")] + [c for c in ["Nota"] if c in o.columns]
    info_o = tabla(ws, o[clave_o], f, "Resultado por opción",
                   nota="× ref. = veces la referencia. Resp. P03 = actores por herencia, P04 = entidades raíz, P05 = propiedad inversa, P06 = transitiva, P14 = filas de 1000 pedidas, P15 = owl:sameAs.")
    for h in ("Carga (× ref.)", "Disco (× ref.)", "Insertar (× ref.)"):
        if h in info_o["cols"]:
            c = get_column_letter(info_o["cols"][h])
            for rr_ in range(info_o["ini"] + 1, info_o["fin"] + 1):
                ws[f"{c}{rr_}"].number_format = '0.00"×"'
            ws.conditional_formatting.add(f"{c}{info_o['ini'] + 1}:{c}{info_o['fin']}", ColorScaleRule(start_type="num", start_value=0.5, start_color="63BE7B",
                                          mid_type="num", mid_value=1, mid_color="FFFFFF", end_type="num", end_value=3, end_color="F8696B"))
    rs = o[o["Grupo"] == "Ruleset"]
    if len(rs):
        i2 = tabla(ws, rs[["Variante", "Explícitas (WB)", "Deducidas (WB)", "Total (WB)", "Carga (ms)"]], info_o["sig"], "Rulesets: sentencias y carga", colores=False)
        barras(ws, i2, "Variante", ["Deducidas (WB)"], f"H{i2['ini']}", "Sentencias deducidas por ruleset", "sentencias")
        barras(ws, i2, "Variante", ["Carga (ms)"], f"H{i2['ini'] + 18}", "Tiempo de carga por ruleset (una pasada)", "ms")
ancho(ws, maximo=36)

ws = hoja("Opciones_consultas")
f = encabezado(ws, "Opciones: tiempo de cada consulta", "Mediana (ms) de las repeticiones de la pasada; color de verde (rápido) a rojo (lento) por consulta.")
if not opc.empty:
    oc = opc[opc.codigo == 200]
    piv = oc.pivot_table(index=["id", "variante"], columns="consulta", values="ms", aggfunc="median").reset_index()
    piv.columns = ["ID", "Variante"] + [c.split("_")[0] + " (ms)" for c in piv.columns[2:]]
    info_p = tabla(ws, piv, f, "Mediana del tiempo por opción y consulta (ms)", colores=False)
    for h, cidx in info_p["cols"].items():
        if h.endswith("(ms)"):
            c = get_column_letter(cidx)
            ws.conditional_formatting.add(f"{c}{info_p['ini'] + 1}:{c}{info_p['fin']}", ColorScaleRule(start_type="min", start_color="63BE7B", mid_type="percentile",
                                          mid_value=50, mid_color="FFEB84", end_type="max", end_color="F8696B"))
    pg = oc.pivot_table(index=["id", "variante"], columns="consulta", values="paginas", aggfunc="median").reset_index()
    pg.columns = ["ID", "Variante"] + [c.split("_")[0] + " páginas" for c in pg.columns[2:]]
    tabla(ws, pg, info_p["sig"], "Páginas leídas de la caché por opción y consulta", colores=False)
    po = sub_pr("opciones")
    if not po.empty:
        sig = po[po.significativo == "Sí"][["id", "consulta", "mediana_a", "mediana_b", "razon", "p_holm", "efecto"]]
        tabla(ws, sig, info_p["sig"] + len(pg) + 4, "Diferencias significativas contra la referencia (Mann-Whitney + Holm)")
ancho(ws, maximo=30)

ws = hoja("Indices")
f = encabezado(ws, "Índices internos (30 corridas en caliente)", "Referencia contra cada repositorio sin un índice. H0: el índice no cambia el tiempo.")
pi = sub_pr("indices")
if not pi.empty:
    d = pi[pi.dirigida == True][["b", "consulta", "media_a", "desv_a", "media_b", "desv_b", "razon", "razon_ic95_inf", "razon_ic95_sup", "p_holm", "efecto", "significativo"]]
    d = d.rename(columns={"b": "Variante", "media_a": "Media con (ms)", "desv_a": "DE con (ms)", "media_b": "Media sin (ms)", "desv_b": "DE sin (ms)", "razon": "Razón sin/con"})
    info_i = tabla(ws, d, f, "Consulta dirigida de cada índice", nota="Razón sin/con: 1 = el índice no cambia nada; 2 = sin el índice la consulta tarda el doble.")
    barras(ws, info_i, "Consulta", ["Razón sin/con"], f"B{info_i['sig']}", "Razón de tiempo sin / con el índice", "razón (1 = sin efecto)")
    todas = pi[["b", "consulta", "dirigida", "mediana_a", "mediana_b", "razon", "p_holm", "efecto", "significativo"]]
    wi = hoja("Indices_todas")
    tabla(wi, todas, encabezado(wi, "Índices: todas las consultas", "Cada repositorio sin un índice contra la referencia, en todas las consultas."),
          f"Todas las consultas ({len(pi)} pruebas; {int((pi.significativo == 'Sí').sum())} significativas)")
    ancho(wi, maximo=34)
ancho(ws, maximo=34)

ws = hoja("Texto")
f = encabezado(ws, "Búsqueda de texto: FILTER CONTAINS, conector Lucene y FTS integrado", "Mediana (ms) de 30 corridas; Kruskal-Wallis entre los tres métodos y Mann-Whitney por pares (Holm).")
for estado in ["caliente", "frio"]:
    sub = desc[(desc.estado == estado) & (desc.repo == TEX)] if not desc.empty else pd.DataFrame()
    if sub.empty:
        continue
    t = sub.pivot_table(index="consulta", columns="metodo", values="mediana").reset_index()
    t = t.rename(columns={"consulta": "Búsqueda", "filter": "FILTER (ms)", "lucene": "Lucene (ms)", "fts": "FTS (ms)"})
    if not kw.empty:
        k2 = kw[kw.familia == f"texto_{estado}"][["consulta", "estadistico", "p_holm", "significativo"]].rename(columns={"consulta": "Búsqueda", "estadistico": "H Kruskal-Wallis"})
        t = t.merge(k2, on="Búsqueda", how="left")
    if "Lucene (ms)" in t and "FILTER (ms)" in t:
        t["Razón Lucene/FILTER"] = t["Lucene (ms)"] / t["FILTER (ms)"]
    if "FTS (ms)" in t and "FILTER (ms)" in t:
        t["Razón FTS/FILTER"] = t["FTS (ms)"] / t["FILTER (ms)"]
    info_t = tabla(ws, t, f, f"Medianas en {estado}")
    barras(ws, info_t, "Búsqueda", ["FILTER (ms)", "Lucene (ms)", "FTS (ms)"], f"N{info_t['ini']}", f"Mediana por método ({estado})", "ms", ancho_=18, alto=8)
    f = max(info_t["sig"], info_t["ini"] + 18)
    pp = sub_pr(f"texto_{estado}")
    if not pp.empty:
        if "Texto_pares" not in wbd.sheetnames:
            wtp = hoja("Texto_pares")
            f_tp = encabezado(wtp, "Búsqueda de texto: comparaciones por pares", "Mann-Whitney por pares con corrección de Holm.")
        info_pp = tabla(wtp, pp[["consulta", "a", "b", "mediana_a", "mediana_b", "razon", "razon_ic95_inf", "razon_ic95_sup", "p_holm", "r", "efecto", "significativo"]],
                        f_tp, f"Comparaciones por pares en {estado}")
        f_tp = info_pp["sig"]
        ancho(wtp, maximo=26)
ancho(ws, maximo=26)

ws = hoja("Frio_vs_caliente")
f = encabezado(ws, "Caché fría contra caché caliente", "Frío: GraphDB reiniciado antes de cada medición. Razón = frío / caliente.")
pf = sub_pr("frio_vs_caliente")
if not pf.empty:
    d = pf[["repo", "consulta", "metodo", "mediana_a", "mediana_b", "razon", "razon_ic95_inf", "razon_ic95_sup", "p_holm", "efecto", "significativo"]].copy()
    d["repo"] = d["repo"].map(NOMBRE_REPO).fillna(d["repo"])
    d = d.rename(columns={"mediana_a": "Caliente (ms)", "mediana_b": "Frío (ms)", "razon": "Razón frío/caliente"})
    info_f = tabla(ws, d, f)
    barras(ws, info_f, "Consulta", ["Caliente (ms)", "Frío (ms)"], f"B{info_f['sig']}", "Mediana en caliente y en frío", "ms")
ancho(ws, maximo=30)

ws = hoja("Cache_paginas")
f = encabezado(ws, "Caché de páginas normal contra reducida", f"Se reinició GraphDB con {cfg.get('graphdb', {}).get('cache_pequena_mb', '?')} MB de caché de páginas y se repitieron las consultas.")
pc = sub_pr("cache")
if not pc.empty:
    d = pc[["repo", "consulta", "metodo", "mediana_a", "mediana_b", "razon", "razon_ic95_inf", "razon_ic95_sup", "p_holm", "efecto", "significativo"]].copy()
    d["repo"] = d["repo"].map(NOMBRE_REPO).fillna(d["repo"])
    for ec in EST_CACHE:
        fx = []
        for _, rr_ in d.iterrows():
            rid = next((k for k, v in NOMBRE_REPO.items() if v == rr_["repo"]), rr_["repo"])
            fx.append((med("caliente", rid, rr_["consulta"], rr_["metodo"], "fallos_cache"), med(ec, rid, rr_["consulta"], rr_["metodo"], "fallos_cache")))
        d["Fallos normal"] = [x[0] for x in fx]
        d["Fallos reducida"] = [x[1] for x in fx]
    d = d.rename(columns={"mediana_a": "Normal (ms)", "mediana_b": "Reducida (ms)", "razon": "Razón reducida/normal"})
    tabla(ws, d, f, nota=f"{int((pc.significativo == 'Sí').sum())} de {len(pc)} consultas cambian de forma significativa.")
ancho(ws, maximo=30)

ws = hoja("Complejidad")
f = encabezado(ws, "Complejidad de las consultas", "Referencia en caliente. B = baja, M = media, A = alta.")
if not desc.empty:
    d = desc[(desc.estado == "caliente") & (desc.repo == REF) & desc.grupo.isin(["baja", "media", "alta"])].copy()
    if not d.empty:
        d["o"] = d["consulta"].str[0].map({"B": 0, "M": 1, "A": 2})
        d = d.sort_values(["o", "consulta"])[["consulta", "grupo", "n", "media", "desv", "mediana", "ic95_inf", "ic95_sup", "filas"]]
        info_c = tabla(ws, d, f, "Tiempo por consulta")
        barras(ws, info_c, "Consulta", ["Mediana (ms)"], f"M{info_c['ini']}", "Mediana por consulta", "ms")
        f = max(info_c["sig"], info_c["ini"] + 18)
k_c = kw[kw.familia == "complejidad"] if not kw.empty else pd.DataFrame()
tabla(ws, k_c[["hipotesis_nula", "prueba", "estadistico", "p_holm", "significativo"]] if not k_c.empty else k_c, f, "Kruskal-Wallis entre niveles")
pcx = sub_pr("complejidad")
if not pcx.empty:
    wcp = hoja("Complejidad_pares")
    tabla(wcp, pcx[["a", "b", "mediana_a", "mediana_b", "razon", "p_holm", "r", "efecto", "significativo"]],
          encabezado(wcp, "Complejidad: comparación por pares", "Mann-Whitney por pares con corrección de Holm."), "Comparación por pares")
    ancho(wcp, maximo=40)
ancho(ws, maximo=40)

if not esp.empty and "tamano_m" not in esp.columns:
    ws = hoja("Espacio")
    f = encabezado(ws, "Espacio en disco", "Medido después de que GraphDB asienta el repositorio en disco (reinicio del repositorio).")
    e = esp.copy()
    e["variante"] = e["variante"].astype(str)
    cols_e = ["variante", "explicitas_wb", "total_wb", "disco_mb"] + [k for k in PARTES if k in e.columns and e[k].fillna(0).sum() > 0]
    t = e[cols_e].rename(columns=dict(PARTES, variante="Variante", explicitas_wb="Explícitas (WB)", total_wb="Total (WB)", disco_mb="Disco (MB)"))
    i1 = tabla(ws, t, f, "Espacio por repositorio y estructura")
    r = e.set_index("repo")
    filas_c = []
    if PRE + "ref" in r.index:
        d0 = float(r.loc[PRE + "ref", "disco_mb"])
        for v in VEST:
            rid = PRE + v["repo"]
            if v["repo"].startswith("sin_") and rid in r.index:
                d = d0 - float(r.loc[rid, "disco_mb"])
                filas_c.append({"Estructura": v["nombre"].replace("Sin ", "").capitalize(), "MB": round(d, 2), "% del repositorio": round(d / d0 * 100, 2)})
        if PRE + "texto" in r.index:
            t_ = r.loc[PRE + "texto"]
            fts = float(t_.get("literales_mb", 0)) - float(r.loc[PRE + "ref"].get("literales_mb", 0))
            for n_, d in (("FTS integrado", fts), ("Conector Lucene", float(t_.get("conector_lucene_mb", 0)))):
                filas_c.append({"Estructura": n_, "MB": round(d, 2), "% del repositorio": round(d / d0 * 100, 2)})
    tabla(ws, pd.DataFrame(filas_c), i1["sig"], "Costo de cada estructura", nota="Diferencia entre el repositorio de referencia y el mismo sin esa estructura.")
    ancho(ws)

ws = hoja("Rulesets")
f = encabezado(ws, "Costo de carga por ruleset", f"La carga completa repetida varias veces por ruleset, en orden aleatorio. Referencia: {RULE_REF}.")
if not rul.empty:
    g = rul.groupby("ruleset").agg(n=("carga_ms", "count"), media=("carga_ms", "mean"), desv=("carga_ms", "std"), mediana=("carga_ms", "median"),
                                   explicitas=("explicitas_wb", "first"), deducidas=("deducidas_wb", "first"), total=("total_wb", "first")).reset_index()
    pru = sub_pr("rulesets")
    if not pru.empty:
        g = g.merge(pru[["b", "razon", "p_holm", "efecto", "significativo"]].rename(columns={"b": "ruleset"}), on="ruleset", how="left")
    g = g.rename(columns={"ruleset": "Ruleset", "explicitas": "Explícitas (WB)", "deducidas": "Deducidas (WB)", "total": "Total (WB)"})
    info_r = tabla(ws, g, f, "Tiempo de carga")
    barras(ws, info_r, "Ruleset", ["Media (ms)"], f"B{info_r['sig']}", "Tiempo medio de carga por ruleset", "ms")
    k_r = kw[kw.familia == "rulesets"] if not kw.empty else pd.DataFrame()
    tabla(ws, k_r[["hipotesis_nula", "prueba", "estadistico", "p_holm", "significativo"]] if not k_r.empty else k_r, info_r["sig"] + 18, "Kruskal-Wallis")
ancho(ws, maximo=40)

from openpyxl.chart import LineChart

if not esr.empty:
    ws = hoja("Escala")
    f = encabezado(ws, "Escalabilidad: ¿hasta dónde soporta GraphDB?",
                   "Dataset grande cargado en cortes acumulativos (1M, 2M, 5M...), junto con los datos de CURIOCITY. Cada corte en repositorios nuevos.")
    ok_ = esr[(esr.repo == ESC_REF) & (esr.estado == "completo")]
    fallo_ = esr[esr.estado != "completo"]
    conc = [("Tamaño más grande cargado y medido (millones de triples)", ok_["tamano_m"].max() if len(ok_) else "—"),
            ("Triples del dataset en ese corte", ok_.loc[ok_["tamano_m"].idxmax(), "triples_dataset"] if len(ok_) else "—"),
            ("Tiempo de carga de ese corte (min)", ok_.loc[ok_["tamano_m"].idxmax(), "carga_min"] if len(ok_) else "—"),
            ("Disco de ese corte (MB)", ok_.loc[ok_["tamano_m"].idxmax(), "disco_mb"] if len(ok_) else "—"),
            ("Cargas que fallaron o superaron el límite", "; ".join(f"{r.tamano_m:g}M {r.variante}: {r.nota}" for r in fallo_.itertuples()) if len(fallo_) else "ninguna"),
            ("Reinicios de emergencia de GraphDB", len(incid) if not incid.empty else 0)]
    i0 = tabla(ws, pd.DataFrame(conc, columns=["Pregunta", "Respuesta"]), f, "Respuesta corta", colores=False)
    for rr_ in range(i0["ini"] + 1, i0["fin"] + 1):
        ws.cell(rr_, 2).number_format = "#,##0.##"
        ws.cell(rr_, 2).alignment = Alignment(horizontal="left")
    t1 = esr[esr.repo == ESC_REF].sort_values("tamano_m")[["tamano_m", "triples_dataset", "estado", "carga_min", "triples_por_s", "explicitas_wb", "deducidas_wb", "total_wb",
                                                            "disco_mb", "graphdb_mb_carga", "graphdb_mb_consultas", "arranque_s", "nota"]].copy()
    t1["factor"] = t1["total_wb"] / t1["explicitas_wb"]
    t1 = t1.rename(columns={"tamano_m": "Tamaño (M)", "triples_dataset": "Triples dataset", "estado": "Estado", "carga_min": "Carga (min)", "triples_por_s": "Triples por s",
                            "explicitas_wb": "Explícitas (WB)", "deducidas_wb": "Deducidas (WB)", "total_wb": "Total (WB)", "disco_mb": "Disco (MB)",
                            "graphdb_mb_carga": "Memoria tras carga (MB)", "graphdb_mb_consultas": "Memoria tras consultas (MB)", "arranque_s": "Arranque en frío (s)",
                            "nota": "Nota", "factor": "Factor"})
    i1 = tabla(ws, t1, i0["sig"], "Referencia: carga, disco, memoria y arranque por tamaño")
    if i1["cols"]:
        for (col_val, tit, eje, anc) in [("Carga (min)", "Tiempo de carga", "minutos", "B"), ("Disco (MB)", "Disco del repositorio", "MB", "K"),
                                         ("Triples por s", "Velocidad de carga", "triples/s", "T")]:
            ch = LineChart(); ch.title = tit; ch.y_axis.title = eje; ch.x_axis.title = "millones de triples"; ch.width, ch.height = 15, 7.5
            ch.add_data(Reference(ws, min_col=i1["cols"][col_val], min_row=i1["ini"], max_row=i1["fin"]), titles_from_data=True)
            ch.set_categories(Reference(ws, min_col=i1["cols"]["Tamaño (M)"], min_row=i1["ini"] + 1, max_row=i1["fin"]))
            ws.add_chart(ch, f"{anc}{i1['sig']}")
    t2 = esr.sort_values(["tamano_m", "repo"]).drop(columns=["repo"]).rename(columns={"tamano_m": "Tamaño (M)", "triples_dataset": "Triples dataset", "partes": "Partes",
            "variante": "Variante", "estado": "Estado", "carga_min": "Carga (min)", "carga_partes_s": "Carga del dataset (s)", "triples_por_s": "Triples por s",
            "conector_lucene_ms": "Conector Lucene (ms)", "explicitas_wb": "Explícitas (WB)", "deducidas_wb": "Deducidas (WB)", "total_wb": "Total (WB)", "disco_mb": "Disco (MB)",
            "graphdb_mb_carga": "Memoria tras carga (MB)", "graphdb_mb_consultas": "Memoria tras consultas (MB)", "arranque_s": "Arranque en frío (s)", "nota": "Nota"})
    i2 = tabla(ws, t2, i1["sig"] + 17, "Todas las variantes por tamaño", colores=False)
    if not incid.empty:
        tabla(ws, incid, i2["sig"], "Reinicios de emergencia (GraphDB dejó de responder)", colores=False)
    ancho(ws, maximo=40)

    if not esc_carga.empty:
        ws = hoja("Escala_carga")
        f = encabezado(ws, "Carga parte por parte", "Cada parte tiene ~250 000 triples. Si la velocidad cae con el volumen, se ve aquí.")
        ec = esc_carga.copy()
        ec["triples_por_s"] = ec["triples"] / (ec["ms"] / 1000)
        rs_ = ec[ec.variante == NOMBRE_REPO.get(REF, "Referencia")].groupby("tamano_m").agg(partes=("parte", "count"), mediana_ms=("ms", "median"),
                                                                                          tps_mediana=("triples_por_s", "median"), tps_min=("triples_por_s", "min")).reset_index()
        rs_ = rs_.rename(columns={"tamano_m": "Tamaño (M)", "partes": "Partes", "mediana_ms": "Mediana por parte (ms)", "tps_mediana": "Triples por s (mediana)",
                                  "tps_min": "Triples por s (mínimo)"})
        i3 = tabla(ws, rs_, f, "Referencia: velocidad por parte", colores=False)
        tabla(ws, ec.rename(columns={"tamano_m": "Tamaño (M)", "variante": "Variante", "parte": "Parte", "triples": "Triples", "ms": "Tiempo (ms)",
                                     "acumulado_triples": "Triples acumulados", "acumulado_min": "Minutos acumulados", "triples_por_s": "Triples por s"}), i3["sig"], "Detalle", colores=False)
        ancho(ws, maximo=30)

    if not esc_desc.empty:
        ws = hoja("Escala_consultas")
        f = encabezado(ws, "Consultas al crecer la carga", "Mediana (ms) de cada consulta por tamaño. Verde = rápido, rojo = lento. Crecimiento = mediana en el tamaño mayor / en el menor.")
        for repo_, tit in [(ESC_REF, "Referencia"), (ESC_TEX, "Repositorio con FTS + Lucene")]:
            d = esc_desc[esc_desc.repo == repo_]
            if d.empty:
                continue
            pv = d.pivot_table(index=["grupo", "consulta", "metodo"], columns="tamano_m", values="mediana").reset_index()
            pv.columns = ["Grupo", "Consulta", "Método"] + [f"{c:g} M (ms)" for c in pv.columns[3:]]
            if not esc_tend.empty:
                tt = esc_tend[esc_tend.repo == repo_][["consulta", "metodo", "crecimiento", "rho", "p_holm", "crece_con_la_carga"]].rename(
                    columns={"consulta": "Consulta", "metodo": "Método", "crecimiento": "Crecimiento (×)", "rho": "rho Spearman", "crece_con_la_carga": "Crece con la carga"})
                pv = pv.merge(tt, on=["Consulta", "Método"], how="left")
            ip = tabla(ws, pv, f, tit, colores=False)
            for h, cidx in ip["cols"].items():
                if h.endswith("M (ms)"):
                    c = get_column_letter(cidx)
                    ws.conditional_formatting.add(f"{c}{ip['ini'] + 1}:{c}{ip['fin']}", ColorScaleRule(start_type="min", start_color="63BE7B", mid_type="percentile",
                                                  mid_value=50, mid_color="FFEB84", end_type="max", end_color="F8696B"))
                if h == "Crece con la carga":
                    c = get_column_letter(cidx)
                    ws.conditional_formatting.add(f"{c}{ip['ini'] + 1}:{c}{ip['fin']}", CellIsRule(operator="equal", formula=['"Sí"'], fill=PatternFill("solid", fgColor="FFC7CE")))
            f = ip["sig"]
        if not esc_err.empty:
            tabla(ws, esc_err, f, "Consultas que no terminaron (código distinto de 200; 000 = superó el tiempo máximo)", colores=False)
        ancho(ws, maximo=28)

    if not esc_pr.empty:
        ws = hoja("Escala_indices")
        f = encabezado(ws, "¿Se mantiene el efecto de cada índice al crecer la carga?", "Referencia contra el repositorio sin el índice, en cada tamaño (Mann-Whitney + Holm).")
        d = esc_pr[esc_pr.familia == "escala_indices"]
        if not d.empty:
            pv = d.pivot_table(index=["b", "consulta"], columns="tamano_m", values="razon").reset_index()
            pv.columns = ["Variante", "Consulta"] + [f"Razón {c:g} M" for c in pv.columns[2:]]
            tabla(ws, pv, f, "Razón sin / con índice por tamaño (1 = sin efecto)")
            tabla(ws, d.drop(columns=["familia"]).rename(columns={"tamano_m": "Tamaño (M)"}), f + len(pv) + 5, "Detalle de las pruebas")
        ancho(ws, maximo=30)
        ws = hoja("Escala_texto")
        f = encabezado(ws, "Búsqueda de texto al crecer la carga", "FILTER contra Lucene y FTS en las búsquedas de CURIOCITY, y FILTER contra FTS en las reseñas de WatDiv.")
        d = esc_pr[esc_pr.familia == "escala_texto"]
        if not d.empty:
            pv = d.pivot_table(index=["consulta", "b"], columns="tamano_m", values="razon").reset_index()
            pv.columns = ["Búsqueda", "Método"] + [f"Razón {c:g} M" for c in pv.columns[2:]]
            tabla(ws, pv, f, "Razón método / FILTER por tamaño (menor que 1 = más rápido que FILTER)")
            tabla(ws, d.drop(columns=["familia"]).rename(columns={"tamano_m": "Tamaño (M)"}), f + len(pv) + 5, "Detalle de las pruebas")
        ancho(ws, maximo=30)

    if not esc_fri.empty or not esc_arr.empty:
        ws = hoja("Escala_frio")
        f = encabezado(ws, "Arranque y primera consulta tras reiniciar", "GraphDB se reinicia antes de cada medición; se mide cuánto tarda en estar listo y la primera consulta.")
        if not esc_arr.empty:
            a_ = esc_arr.groupby(["tamano_m", "repo"]).agg(reinicios=("reinicio", "count"), graphdb_s=("graphdb_ms", lambda x: x.median() / 1000),
                                                           repo_s=("repo_listo_ms", lambda x: x.median() / 1000)).reset_index()
            a_["repo"] = a_["repo"].map({ESC_REF: "Referencia", ESC_TEX: "FTS + Lucene"}).fillna(a_["repo"])
            a_ = a_.rename(columns={"tamano_m": "Tamaño (M)", "repo": "Repositorio", "reinicios": "Reinicios", "graphdb_s": "GraphDB listo (s)", "repo_s": "Repositorio listo (s)"})
            f = tabla(ws, a_, f, "Tiempo de arranque (mediana)", colores=False)["sig"]
        if not esc_fri.empty:
            fr_ = esc_fri[esc_fri.codigo == 200].groupby(["tamano_m", "repo", "consulta", "metodo"]).agg(n=("ms", "count"), mediana=("ms", "median")).reset_index()
            fr_["caliente"] = [emed(r.tamano_m, r.repo, r.consulta, r.metodo) for r in fr_.itertuples()]
            fr_["razon"] = fr_["mediana"] / fr_["caliente"]
            fr_ = fr_.rename(columns={"tamano_m": "Tamaño (M)", "mediana": "Frío (ms)", "caliente": "Caliente (ms)", "razon": "Razón frío/caliente"})
            tabla(ws, fr_, f, "Primera consulta tras reiniciar contra caliente")
        ancho(ws, maximo=30)

ws = hoja("Normalidad")
f = encabezado(ws, "Normalidad (Shapiro-Wilk, α = 0.05)", "Si p < 0.05 el grupo no es normal y se usan pruebas no paramétricas.")
if not norm.empty:
    rz = norm.groupby("estado").agg(grupos=("normal", "size"), normales=("normal", "sum")).reset_index()
    rz["no_normales"] = rz["grupos"] - rz["normales"]
    rz = rz.rename(columns={"estado": "Estado", "grupos": "Grupos", "normales": "Normales", "no_normales": "No normales"})
    i_n = tabla(ws, rz, f, "Resumen", colores=False)
    tabla(ws, norm, i_n["sig"], "Detalle por grupo")
ancho(ws, maximo=34)
ws = hoja("Descriptivas")
f = encabezado(ws, "Estadística descriptiva por grupo", "Un grupo = estado + repositorio + consulta + método.")
tabla(ws, desc, f, colores=False)
ancho(ws, maximo=34)
ws = hoja("Pruebas")
f = encabezado(ws, "Todas las pruebas de hipótesis", "Mann-Whitney (o Welch si ambos grupos son normales), Holm dentro de cada familia, r biserial de rangos.")
i_k = tabla(ws, kw, f, "Kruskal-Wallis")
tabla(ws, pr, i_k["sig"], "Comparaciones de dos grupos")
ancho(ws, maximo=40)
ws = hoja("Estabilidad")
f = encabezado(ws, "Estabilidad de la corrida", "Spearman entre número de ronda y tiempo (deriva) y estado del sistema durante la corrida.")
i_d = tabla(ws, der, f, "Deriva por grupo (en caliente)")
tabla(ws, sis, i_d["sig"], "Estado del sistema", colores=False)
tabla(ws, fases, i_d["sig"] + len(sis) + 4, "Duración de cada fase", colores=False)
ancho(ws, maximo=60)

ws = hoja("Graficos")
encabezado(ws, "Gráficos", "Cajas: la línea es la mediana, la caja va del primer al tercer cuartil y los puntos son valores aislados.")
fila_img = 4
for p, t in pngs:
    ws.cell(fila_img, 1, t).font = F_SEC
    img = XLImage(str(p))
    esc = 900 / img.width
    img.width, img.height = int(img.width * esc), int(img.height * esc)
    ws.add_image(img, f"A{fila_img + 1}")
    fila_img += int(img.height / 20) + 4

for nombre, df in [("Crudo_caliente", cal), ("Crudo_cache", cac), ("Crudo_frio", fri), ("Crudo_opciones", opc), ("Crudo_rulesets", rul), ("Crudo_escala", esc_raw), ("Crudo_escala_frio", esc_fri)]:
    if df.empty:
        continue
    ws = hoja(nombre)
    f = encabezado(ws, nombre.replace("_", " "), "Una fila por medición.")
    tabla(ws, df, f, colores=False)
    ws.freeze_panes = ws.cell(f + 1, 1)
    ancho(ws, maximo=30)

ws = hoja("Metodologia")
encabezado(ws, "Metodología", "Cómo se obtuvo cada número de este libro.")
texto_m = [
    ("Diseño", "Un repositorio por variante: cada variante cambia un solo parámetro de la referencia y recibe exactamente los mismos archivos."),
    ("Referencia", ", ".join(f"{k} = {v}" for k, v in cfg.get("referencia", {}).items())),
    ("Carga", "Cada .ttl se carga en su propio grafo con nombre (prefijo " + cfg.get("datos", {}).get("prefijo_grafo", "") + " + nombre del archivo)."),
    ("Opciones", f"Una pasada por opción: 2 ejecuciones de calentamiento y {cfg.get('repeticiones', {}).get('opciones')} medidas por consulta (o las de modo rápido)."),
    ("Caliente", "Calentamiento previo y luego rondas; en cada ronda todas las combinaciones repositorio-consulta se ejecutan una vez en orden aleatorio."),
    ("Caché reducida", "Se reinicia GraphDB con la caché de páginas reducida y se repiten las rondas en la referencia y en el repositorio de texto."),
    ("Frío", "Se reinicia GraphDB completo antes de cada medición; la caché de archivos del sistema operativo no se vacía."),
    ("Rulesets", "Se crea un repositorio, se cargan todos los archivos y se borra, varias veces por ruleset en orden aleatorio."),
    ("Tiempo", "Tiempo total de la petición HTTP medido por curl, en ms."),
    ("Páginas leídas", "Aciertos + fallos de la caché de páginas de GraphDB durante la consulta. No depende del ruido de la máquina."),
    ("Conteos WB", "Sentencias explícitas, deducidas y totales tal como las muestra el Workbench (endpoint /rest/repositories/<id>/size). Cuentan una triple por cada grafo donde aparece."),
    ("Conteos SPARQL", "COUNT(*) sobre el grafo por defecto: cada triple una sola vez."),
    ("Normalidad", "Shapiro-Wilk por grupo, α = 0.05."),
    ("Dos grupos", "Welch t si ambos grupos son normales; si no, Mann-Whitney U bilateral."),
    ("Tres o más", "Kruskal-Wallis H."),
    ("Múltiples pruebas", "Corrección de Holm dentro de cada familia. Significativo si p (Holm) < 0.05."),
    ("Efecto", "r biserial de rangos: despreciable < 0.147, pequeño < 0.33, mediano < 0.474, grande en otro caso."),
    ("Razón", "Mediana del grupo B / mediana del grupo A, con IC95 por bootstrap (2 000 remuestreos). 1 = sin diferencia."),
    ("Deriva", "Spearman entre número de ronda y tiempo para detectar cambios a lo largo de la corrida."),
    ("Escala: dataset", "Dataset grande en N-Triples (por defecto WatDiv, benchmark de estrés para almacenes RDF; Aluç et al., ISWC 2014) repartido en partes de ~250 000 "
                        "triples según un hash del sujeto: cada parte tiene la misma mezcla de tipos y cada entidad queda completa. Un corte de N millones = partes 1..k "
                        "(los cortes son acumulativos)."),
    ("Escala: repositorios", "En cada tamaño se crean repositorios nuevos (todas las variantes de índice hasta el umbral configurado; por encima, solo la referencia) "
                             "y se cargan CURIOCITY + el corte. Se mide la carga parte por parte, las sentencias (Workbench), el disco y la memoria del proceso GraphDB."),
    ("Escala: consultas", "Consultas de CURIOCITY (complejidad, dirigidas y texto) y las 20 plantillas básicas de WatDiv (lineales, estrella, copo de nieve y complejas) "
                          "envueltas en COUNT, con constantes elegidas en el primer corte. Calentamiento y rondas en orden aleatorio."),
    ("Escala: frío", "GraphDB se reinicia antes de cada medición; se registra cuánto tarda en estar listo y la primera consulta."),
    ("Escala: tendencia", "Spearman entre tamaño y tiempo por consulta (Holm). Para los índices: Mann-Whitney referencia contra variante en cada tamaño (Holm)."),
    ("Escala: límites", "Si una carga falla o supera el tiempo máximo configurado, se detiene el aumento de tamaño: ese es el límite medido."),
    ("Calidad: datos", "Las consultas de calidad se ejecutan en el repositorio de referencia sin inferencia (solo triples explícitas). Los mismos archivos .rq se ejecutan "
                       "con rdflib sobre la ontología y los datos reales, que son la referencia."),
    ("Calidad: por pieza", f"Cada conteo se divide por el número de piezas (E22) de su carga. Una clase o propiedad es igual si su valor por pieza difiere en {TOL} % o menos. "
                           f"Las clases con menos de {MIN_INST} instancias reales se muestran pero no se cuentan, porque un solo caso mueve mucho el porcentaje."),
    ("Calidad: consultas", "Se compara el resultado de cada consulta del framework con el que da sobre los datos reales, por pieza. Proporcional = razón entre 0.8 y 1.25. "
                           "Las consultas con LIMIT deben dar lo mismo. No se comparan las que usan grafos con nombre, las de una pieza concreta ni los rangos de años."),
]
for i, (k, v) in enumerate(texto_m, start=4):
    ws.cell(i, 1, k).font = Font(bold=True)
    ws.cell(i, 2, v).alignment = Alignment(wrap_text=True, vertical="top")
ws.column_dimensions["A"].width = 20
ws.column_dimensions["B"].width = 120

ws = ws_res
encabezado(ws, "Monitoreo automatizado del repositorio GraphDB — CURIOCITY", f"Corrida {OUT.name}")
filas_r = [("Corrida", OUT.name), ("Modo", "rápido" if "rapido" in OUT.name else "completo")]
if not fases.empty:
    filas_r.append(("Duración total (min)", round(float(fases["minutos"].sum()), 1)))
    filas_r.append(("Fases ejecutadas", ", ".join(fases["fase"].astype(str))))
rep_ = cfg.get("repeticiones_rapido" if "rapido" in OUT.name else "repeticiones", {})
filas_r.append(("Repeticiones", ", ".join(f"{k} {v}" for k, v in rep_.items())))
if not archivos.empty:
    filas_r += [("Archivos .ttl", len(archivos)), ("Peso de la carga (MB de TTL)", round(archivos["bytes"].sum() / 1048576, 3))]
if not prep.empty and len(prep[prep.repo == REF]):
    r0 = prep[prep.repo == REF].iloc[0]
    filas_r += [("Triples explícitas (SPARQL)", r0["explicitas"]), ("Triples con inferencia (SPARQL)", r0["total"]), ("Piezas", r0["piezas"]),
                ("Sentencias totales (Workbench)", r0["total_wb"]), ("Disco de la referencia (MB)", r0["disco_mb"])]
info_g = tabla(ws, pd.DataFrame(filas_r, columns=["Dato", "Valor"]), 4, "Datos de la corrida", colores=False)
for rr_ in range(info_g["ini"] + 1, info_g["fin"] + 1):
    ws.cell(rr_, 2).number_format = "#,##0.###"
    ws.cell(rr_, 2).alignment = Alignment(horizontal="left")

clave = []
if CAL:
    clave.append(("Datos", "Calidad de la carga contra los datos reales", CAL["veredicto"], None, "—", "ver hoja Calidad_datos"))


def rango(s):
    s = s.dropna()
    return "—" if s.empty else (f"×{s.min():.2f}" if abs(s.max() - s.min()) < 0.005 else f"×{s.min():.2f} a ×{s.max():.2f}")


if not pi.empty:
    for _, x in pi[pi.dirigida == True].iterrows():
        clave.append(("Índices", f"{x['b']} ({x['consulta'].split('_')[0]})", f"×{x['razon']:.2f} [{x['razon_ic95_inf']:.2f}, {x['razon_ic95_sup']:.2f}]", x["p_holm"], x["significativo"],
                      "sin el índice la consulta tarda más" if x["significativo"] == "Sí" and x["razon"] > 1 else "sin efecto medible" if x["significativo"] == "No" else "sin el índice es más rápida"))
for estado in ["caliente", "frio"]:
    pp = sub_pr(f"texto_{estado}")
    for m in ["lucene", "fts"]:
        s = pp[(pp.a == "filter") & (pp.b == m)] if not pp.empty else pd.DataFrame()
        if len(s):
            clave.append(("Texto", f"{ETIQ[m]} contra FILTER ({estado})", rango(s["razon"]) + " del tiempo de FILTER", s["p_holm"].max(),
                          f"{int((s.significativo == 'Sí').sum())} de {len(s)}", f"más rápido en {int(((s.razon < 1) & (s.significativo == 'Sí')).sum())} de {len(s)} búsquedas"))
if not pf.empty:
    clave.append(("Caché", "Frío contra caliente", rango(pf["razon"]), pf["p_holm"].max(), f"{int((pf.significativo == 'Sí').sum())} de {len(pf)}", "razón frío / caliente"))
if not pc.empty:
    clave.append(("Caché", f"Caché de páginas reducida ({EST_CACHE[0] if EST_CACHE else ''})", rango(pc["razon"]), pc["p_holm"].max(),
                  f"{int((pc.significativo == 'Sí').sum())} de {len(pc)}", "razón reducida / normal"))
pru = sub_pr("rulesets")
for _, x in pru.iterrows():
    clave.append(("Ruleset", f"{x['b']} contra {RULE_REF} (carga)", f"×{x['razon']:.2f}", x["p_holm"], x["significativo"], "tiempo de carga"))
if not k_c.empty:
    clave.append(("Complejidad", "Baja, media y alta", f"H = {k_c['estadistico'].iloc[0]:.1f}", k_c["p_holm"].iloc[0], k_c["significativo"].iloc[0], "Kruskal-Wallis"))
if not norm.empty:
    nc = norm[norm.estado == "caliente"]
    if len(nc):
        clave.append(("Estadística", "Grupos no normales (caliente)", f"{int((~nc.normal.astype(bool)).sum())} de {len(nc)}", None, "—", "por eso pruebas no paramétricas"))
if not esr.empty:
    okr = esr[(esr.repo == ESC_REF) & (esr.estado == "completo")].sort_values("tamano_m")
    if len(okr):
        u = okr.iloc[-1]
        clave.append(("Escala", "Tamaño más grande cargado", f"{u['triples_dataset'] / 1e6:.1f} M triples en {u['carga_min']:.1f} min ({u['disco_mb'] / 1024:.2f} GB)", None,
                      "—", f"{len(okr)} tamaños medidos; velocidad {okr['triples_por_s'].min():,.0f}–{okr['triples_por_s'].max():,.0f} triples/s"))
    fal = esr[esr.estado != "completo"]
    if len(fal):
        clave.append(("Escala", "Primer fallo", f"{fal['tamano_m'].min():g} M", None, "—", str(fal.iloc[0]["nota"])[:120]))
if not esc_pr.empty:
    for (b, q), g in esc_pr[esc_pr.familia == "escala_indices"].groupby(["b", "consulta"]):
        g = g.sort_values("tamano_m")
        clave.append(("Escala", f"{b} ({q.split('_')[0]}) según el tamaño", " → ".join(f"×{x:.2f}" for x in g["razon"]), g["p_holm"].max(),
                      f"{int((g.significativo == 'Sí').sum())} de {len(g)}", "razón sin/con en " + ", ".join(f"{t:g}M" for t in g["tamano_m"])))
if not esc_tend.empty:
    tr_ = esc_tend[esc_tend.repo == ESC_REF]
    clave.append(("Escala", "Consultas que crecen con la carga (referencia)", f"{int((tr_.crece_con_la_carga == 'Sí').sum())} de {len(tr_)}", None, "—",
                  f"crecimiento mediano ×{tr_['crecimiento'].median():.2f} entre {tr_['tamano_min'].min():g}M y {tr_['tamano_max'].max():g}M"))
info_k = tabla(ws, pd.DataFrame(clave, columns=["Aspecto", "Comparación", "Resultado", "p (Holm)", "Significativo", "Lectura"]), info_g["sig"], "Resultados clave")
indice = [("Calidad_datos", "Si los datos de la carga se parecen a los reales"), ("Indices", "Efecto de cada índice con 30 corridas"),
          ("Texto", "FILTER, Lucene y FTS en caliente y en frío"), ("Frio_vs_caliente", "Costo de la caché vacía"),
          ("Cache_paginas", "Caché de páginas normal contra reducida"), ("Complejidad", "Consultas baja, media y alta"),
          ("Opciones", "Cada opción del formulario de GraphDB"), ("Rulesets", "Costo de carga por ruleset"),
          ("Escala", "Hasta dónde soporta GraphDB: carga, disco, memoria, arranque"), ("Graficos", "Gráficos de cajas de los tiempos"),
          ("Dataset", "Archivos, peso en MB, triples y piezas"),
          ("Metodologia", "Cómo se obtuvo cada número")]
detalle = [("Calidad_detalle", "Uso de cada propiedad y cobertura en las piezas"), ("Repos_estudio", "Carga de los repositorios del estudio y verificación de búsquedas"),
           ("Opciones_detalle", "Todas las columnas de cada opción"), ("Opciones_consultas", "Tiempo y páginas por opción y consulta"),
           ("Indices_todas", "Cada índice en todas las consultas"), ("Texto_pares", "Comparaciones por pares de los métodos de texto"),
           ("Complejidad_pares", "Comparaciones por pares de complejidad"), ("Escala_carga", "Velocidad de carga parte por parte"),
           ("Escala_consultas", "Tiempo de cada consulta según el volumen"), ("Escala_indices", "Efecto de los índices según el volumen"),
           ("Escala_texto", "Búsqueda de texto según el volumen"), ("Escala_frio", "Arranque y frío según el volumen"),
           ("Normalidad", "Shapiro-Wilk de cada grupo"), ("Descriptivas", "Media, DE, mediana, IC95 de cada grupo"), ("Pruebas", "Todas las pruebas de hipótesis"),
           ("Estabilidad", "Deriva, estado del sistema y duración de fases")]
destino = OUT / f"Monitoreo_{OUT.name}.xlsx"
destino_d = OUT / f"Monitoreo_{OUT.name}_detalle.xlsx"
fi = info_k["sig"]
ws.cell(fi, 1, "Hojas de este libro").font = F_SEC
fila_i = fi + 1
for n, d in indice:
    if n in wb.sheetnames:
        c = ws.cell(fila_i, 1, n)
        c.hyperlink = f"#'{n}'!A1"
        c.style = "Hyperlink"
        ws.cell(fila_i, 2, d)
        fila_i += 1
ws.cell(fila_i + 1, 1, f"El detalle estadístico y las mediciones crudas están en {destino_d.name}").font = F_SUB
ws.column_dimensions["A"].width = 22
ws.column_dimensions["B"].width = 44
for col_ in "CDEF":
    ws.column_dimensions[col_].width = 26
wb._sheets.sort(key=lambda s: ORDEN.index(s.title) if s.title in ORDEN else len(ORDEN))

wsd = wbd.active
wsd.title = "Contenido"
encabezado(wsd, "Detalle del monitoreo", f"Corrida {OUT.name}. Lo principal está en {destino.name}; aquí va la estadística completa y cada medición.")
fila_i = 4
for n, d in detalle:
    if n in wbd.sheetnames:
        c = wsd.cell(fila_i, 1, n)
        c.hyperlink = f"#'{n}'!A1"
        c.style = "Hyperlink"
        wsd.cell(fila_i, 2, d)
        fila_i += 1
for n in wbd.sheetnames:
    if n.startswith("Crudo_"):
        c = wsd.cell(fila_i, 1, n)
        c.hyperlink = f"#'{n}'!A1"
        c.style = "Hyperlink"
        wsd.cell(fila_i, 2, "Una fila por medición")
        fila_i += 1
wsd.column_dimensions["A"].width = 22
wsd.column_dimensions["B"].width = 60

wb.save(destino)
wbd.save(destino_d)
print(f"Excel: {destino}")
print(f"   {len(wb.sheetnames)} hojas principales y {len(wbd.sheetnames)} de detalle, {len(pr)} pruebas "
      f"({int((pr.significativo == 'Sí').sum()) if not pr.empty else 0} significativas), {len(pngs)} gráficos")
if CAL:
    print(f"   calidad de los datos: {CAL['veredicto']}")
