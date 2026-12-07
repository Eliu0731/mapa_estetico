"""Cimas y parajes que faltan en el mapa (OSM los trae incompletos): se añaden desde GeoNames y se les lee la altitud del DEM.

Escribe  <trabajo>/data/<slug>_labels_extra.json  con rótulos de tipo xpeak / xvill (posición lon/lat), que render_tz.py dibuja.
Se colocan sin pisar los rótulos que OSM ya dibuja (se leen de las teselas de OpenFreeMap) ni los puntos de otros lugares.
"""
import os, io, re, json, math, gzip, zipfile, unicodedata
import numpy as np

GEONAMES = "https://download.geonames.org/export/dump/DO.zip"
# Correcciones verificadas (GeoNames sitúa Pico Duarte ~1,7 km fuera de su cima; las alturas oficiales vienen de fuentes publicadas)
CORRECCIONES = {"Pico Duarte": (19.02306, -70.99806, 3098), "Loma La Pelona": (None, None, 3094), "Loma La Rucilla": (None, None, 3049)}
GENERICOS = r"^(?:Cordillera|Sierra|Serran|Macizo|Valle|Llano|Sabana)"


def _norm(s):
    s = unicodedata.normalize("NFD", str(s)); s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()


def _geonames(work):
    import pandas as pd
    arch = os.path.join(work, "DO.txt")
    if not os.path.exists(arch):
        import httpx
        r = httpx.get(GEONAMES, timeout=120, follow_redirects=True); r.raise_for_status()
        zipfile.ZipFile(io.BytesIO(r.content)).extract("DO.txt", work)
    cols = "id name ascii alt lat lon fclass fcode cc cc2 a1 a2 a3 a4 pop elev dem tz mod".split()
    return pd.read_csv(arch, sep="\t", header=None, names=cols, usecols=range(19), low_memory=False)


def _osm_existentes(common, g, cx, cy, W, H, url_base):
    """Lugares y cimas con nombre que OpenFreeMap ya dibuja dentro de la provincia: [(nombre, capa, clase, lon, lat)]."""
    import httpx
    import mapbox_vector_tile as mvt
    from shapely.geometry import Point
    z = 12; x0, y0 = cx - W / 2, cy - H / 2; out = {}
    with httpx.Client(timeout=60, follow_redirects=True) as c:
        for tx in range(int(x0 // 512), int((x0 + W) // 512) + 1):
            for ty in range(int(y0 // 512), int((y0 + H) // 512) + 1):
                try: r = c.get(f"{url_base}{z}/{tx}/{ty}.pbf")
                except Exception: continue
                if r.status_code != 200: continue
                d = r.content
                try: d = gzip.decompress(d)
                except Exception: pass
                t = mvt.decode(d)
                for lay in ("place", "mountain_peak"):
                    for f in t.get(lay, {}).get("features", []):
                        p = f["properties"]; nm = p.get("name:es") or p.get("name")
                        if not nm or f["geometry"]["type"] != "Point": continue
                        px, py = f["geometry"]["coordinates"]; lon, lat = common.px_world((tx + px / 4096) * 512, (ty + 1 - py / 4096) * 512)
                        if Point(lon, lat).within(g): out[(nm, lay)] = (nm, lay, p.get("class"), lon, lat)
    return list(out.values())


def rotulos_extra(work, slug, n_cimas=12, n_parajes=50, sep_cimas_km=3.6, sep_parajes_km=2.3, verbose=True):
    """Calcula y guarda los rótulos extra. Devuelve (n_cimas, n_parajes). Requiere que ya existan data/<slug>.geojson y data_<slug>/dem.npy."""
    import common
    from shapely.geometry import shape, Point
    lf = f"{work}/data/{slug}_labels_extra.json"
    if os.path.exists(lf): os.remove(lf)
    if n_cimas <= 0 and n_parajes <= 0: return 0, 0
    g = shape(common.province()); cx, cy, W, H = common.view_rect(); D = f"{work}/data_{slug}"
    zona = g.buffer(0.0008)                                             # ~90 m: cimas de frontera quedan dentro aunque el límite difiera un poco
    url_base = re.search(r"https://tiles\.openfreemap\.org/planet/[^/]+/", open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "render_tz.py")).read()).group(0)
    def cpx(lon, lat): x, y = common.world_px(lon, lat); return x - (cx - W / 2), y - (cy - H / 2)
    ex = _osm_existentes(common, g, cx, cy, W, H, url_base); exn = {_norm(e[0]) for e in ex}
    m_px = 40075016.686 / (common.TILE * 2 ** common.ZOOM) * math.cos(math.radians(common.px_world(cx, cy)[1]))
    dem = np.load(f"{D}/dem.npy"); tx0, ty0, _, _ = map(int, open(f"{D}/dem_origin.txt").read().split())
    r_dem = max(2, int(250 / m_px))
    def elev(lon, lat):
        x, y = common.world_px(lon, lat); i = int(y - ty0 * common.TILE); j = int(x - tx0 * common.TILE)
        w = dem[max(0, i - r_dem):i + r_dem + 1, max(0, j - r_dem):j + r_dem + 1]; return float(w.max()) if w.size else float("nan")
    gn = _geonames(work); gn = gn[(gn.lon > -72.1) & (gn.lon < -68.0) & (gn.lat > 17.3) & (gn.lat < 20.1)]
    b = zona.bounds; gn = gn[(gn.lon > b[0]) & (gn.lon < b[2]) & (gn.lat > b[1]) & (gn.lat < b[3])]
    gn = gn[[Point(a, c).within(zona) for a, c in zip(gn.lon, gn.lat)]].copy()
    # -------- espacio ocupado por lo que OSM ya dibuja --------
    occ, pts = [], []
    for nm, lay, cl, lon, lat in ex:
        x, y = cpx(lon, lat); pts.append((x, y))
        if lay == "mountain_peak": occ.append((x + 10, y - 40, x + 14 + 0.58 * 34 * max(len(nm), 5), y + 40))
        elif cl == "city": occ.append((x + 14, y - 34, x + 16 + 0.62 * 62 * len(nm), y + 34))
        elif cl == "town": occ.append((x + 12, y - 26, x + 14 + 0.62 * 44 * len(nm), y + 26))
        else: occ.append((x + 8, y - 18, x + 10 + 0.55 * 28 * len(nm), y + 18))
    def rect(x, y, txt, fs, anc, off=14):
        lines = txt.split("\n"); w = 0.56 * fs * max(len(l) for l in lines) + 8; h = fs * 1.25 * len(lines)
        return {"left": (x + off, y - h / 2, x + off + w, y + h / 2), "right": (x - off - w, y - h / 2, x - off, y + h / 2),
                "top": (x - w / 2, y + off * 0.5, x + w / 2, y + off * 0.5 + h)}.get(anc, (x - w / 2, y - off * 0.5 - h, x + w / 2, y - off * 0.5))
    def libre(r, propio):
        if r[0] < 0.01 * W or r[2] > 0.99 * W or r[1] < 0.19 * H or r[3] > 0.965 * H: return False
        if any(not (r[2] < q[0] or r[0] > q[2] or r[3] < q[1] or r[1] > q[3]) for q in occ): return False
        return not any((px, py) != propio and r[0] - 8 < px < r[2] + 8 and r[1] - 8 < py < r[3] + 8 for px, py in pts)
    out = []
    def poner(txt, lon, lat, fs, kind):
        x, y = cpx(lon, lat)
        for a in ("left", "right", "top", "bottom"):
            r = rect(x, y, txt, fs, a)
            if libre(r, (x, y)):
                occ.append(r); pts.append((x, y)); out.append([txt, 0, 0, kind, 0, {"ll": [lon, lat], "anchor": a}]); return True
        return False
    # -------- cimas --------
    nc = 0
    if n_cimas > 0:
        cand = []
        pk = gn[(gn.fclass == "T") & gn.fcode.isin(["MT", "PK", "HLL"]) & gn.name.notna()]
        pk = pk[~pk.name.astype(str).str.contains(GENERICOS, case=False, regex=True)]
        for _, r in pk.iterrows():
            if r["name"] in CORRECCIONES or _norm(r["name"]) in exn: continue
            e = elev(r.lon, r.lat)
            if e == e: cand.append((e, str(r["name"]), float(r.lat), float(r.lon)))
        for nom, (la, lo, el) in CORRECCIONES.items():            # cimas famosas con ubicación/altura verificadas (solo si caen en la provincia)
            if _norm(nom) in exn: continue
            if la is None:
                f = gn[gn.name == nom]
                if not len(f): continue
                la, lo = float(f.iloc[0].lat), float(f.iloc[0].lon)
            if Point(lo, la).within(zona): cand.append((float(el) + 1e4, nom, la, lo, float(el)))
        cand.sort(key=lambda t: -t[0]); sel = [(float(p[0]), p[2], p[3]) for p in []]
        puestos = [(x, y) for x, y in pts]; sep = sep_cimas_km * 1000 / m_px
        for t in cand:
            if nc >= n_cimas: break
            e, nom, la, lo = t[0], t[1], t[2], t[3]; el = t[4] if len(t) > 4 else e
            x, y = cpx(lo, la)
            famosa = nom in CORRECCIONES
            if not famosa and any(math.hypot(x - a, y - b) < sep for a, b in puestos): continue
            if poner(f"{nom}\n{int(round(el))}", lo, la, 34, "xpeak"): nc += 1; puestos.append((x, y))
            elif verbose: print("  cima sin sitio:", nom)
    # -------- parajes (selección repartida: se va eligiendo el que más lejos queda de lo ya puesto) --------
    nv = 0
    if n_parajes > 0:
        pp = gn[(gn.fclass == "P") & ~gn.name.map(_norm).isin(exn)].copy()
        pp = pp[[Point(a, c).within(g) for a, c in zip(pp.lon, pp.lat)]]
        if len(pp):
            P = np.array([cpx(a, c) for a, c in zip(pp.lon, pp.lat)]); nombres = pp["name"].astype(str).tolist()
            prio = (pp["pop"].fillna(0).to_numpy() >= 1500) | pp.fcode.isin(["PPLA", "PPLA2", "PPLA3"]).to_numpy()
            ya = np.array(pts) if pts else np.zeros((0, 2)); dmin = np.full(len(P), np.inf)
            if len(ya): dmin = np.min(np.hypot(P[:, None, 0] - ya[None, :, 0], P[:, None, 1] - ya[None, :, 1]), axis=1)
            sep = sep_parajes_km * 1000 / m_px; usados = np.zeros(len(P), bool)
            while nv < n_parajes:
                score = np.where(usados | (dmin < sep), -1, dmin + 1e9 * prio)
                i = int(np.argmax(score))
                if score[i] < 0: break
                usados[i] = True
                if poner(nombres[i], float(pp.iloc[i].lon), float(pp.iloc[i].lat), 28, "xvill"):
                    nv += 1; dmin = np.minimum(dmin, np.hypot(P[:, 0] - P[i, 0], P[:, 1] - P[i, 1]))
    json.dump(out, open(lf, "w"), ensure_ascii=False)
    if verbose: print(f"rótulos extra: {nc} cimas, {nv} parajes (ya había {len(ex)} de OSM)")
    return nc, nv
