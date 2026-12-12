"""Cimas y parajes que faltan en el mapa (OSM los trae incompletos): se añaden desde GeoNames y se les lee la altitud del DEM.

Escribe  <trabajo>/data/<slug>_labels_extra.json  con rótulos de tipo xpeak / xvill / xagua (posición lon/lat), que render_tz.py dibuja.
xagua = lagunas, lagos y presas con nombre (GeoNames) que OSM trae sin rótulo: el nombre se ancla al polígono de agua de OpenFreeMap más cercano.
Se colocan sin pisar los rótulos que OSM ya dibuja (se leen de las teselas de OpenFreeMap) ni los puntos de otros lugares.
"""
import os, io, re, json, math, gzip, zipfile, unicodedata
import numpy as np

GEONAMES = "https://download.geonames.org/export/dump/DO.zip"
# Correcciones verificadas (GeoNames sitúa Pico Duarte ~1,7 km fuera de su cima; las alturas oficiales vienen de fuentes publicadas)
CORRECCIONES = {"Pico Duarte": (19.02306, -70.99806, 3098), "Loma La Pelona": (None, None, 3094), "Loma La Rucilla": (None, None, 3049), "Loma Siete Picos": (18.74511, -70.16576, 934)}   # Siete Picos: cota 934 leída en la hoja topográfica
# Lomas que se rotulan siempre que caigan dentro de la provincia: (nombre, lat, lon); la cima se ajusta al punto más alto del DEM a <500 m y la altura sale del DEM.
# Sirve para nombres locales que GeoNames trae con otro nombre principal (p. ej. «Loma del Viento» = «Loma Come Gente», Valverde).
FORZADAS = [("Loma Come Gente", 19.5032, -70.9640)]
GENERICOS = r"^(?:Cordillera|Sierra|Serran|Macizo|Valle|Llano|Sabana)"


def _norm(s):
    s = unicodedata.normalize("NFD", str(s)); s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^a-z0-9 ]", "", s.lower())
    return " ".join(w for w in s.split() if w not in ("de", "del", "la", "las", "los", "el"))     # «Bahía de Neiba» == «Bahía Neiba» para no rotular dos veces lo mismo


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


def _osm_aguas(common, cx, cy, W, H, url_base):
    """Polígonos de lagos/embalses de OpenFreeMap (px del lienzo, unidos entre teselas) y nombres de agua que OSM ya rotula: ([Polygon], [(nombre, x, y)])."""
    import httpx
    import mapbox_vector_tile as mvt
    from shapely.geometry import shape as _shape, Point
    from shapely.ops import unary_union
    z = 12; x0, y0 = cx - W / 2, cy - H / 2; piezas, nombres = [], []
    with httpx.Client(timeout=60, follow_redirects=True) as c:
        for tx in range(int((x0 - 256) // 512), int((x0 + W + 256) // 512) + 1):
            for ty in range(int((y0 - 256) // 512), int((y0 + H + 256) // 512) + 1):
                try: r = c.get(f"{url_base}{z}/{tx}/{ty}.pbf")
                except Exception: continue
                if r.status_code != 200: continue
                d = r.content
                try: d = gzip.decompress(d)
                except Exception: pass
                t = mvt.decode(d)
                def cv(pt): return (tx * 512 + pt[0] / 4096 * 512 - x0, (ty + 1) * 512 - pt[1] / 4096 * 512 - y0)
                for f in t.get("water", {}).get("features", []):
                    if f["properties"].get("class") != "lake" or f["geometry"]["type"] not in ("Polygon", "MultiPolygon"): continue
                    polys = [f["geometry"]["coordinates"]] if f["geometry"]["type"] == "Polygon" else f["geometry"]["coordinates"]
                    for pg in polys:
                        try:
                            q = _shape({"type": "Polygon", "coordinates": [[cv(p) for p in ring] for ring in pg]}).buffer(0.6)
                            if not q.is_empty: piezas.append(q)
                        except Exception: pass
                for f in t.get("water_name", {}).get("features", []):
                    nm = f["properties"].get("name:es") or f["properties"].get("name")
                    if nm and f["geometry"]["type"] == "Point":
                        px, py = f["geometry"]["coordinates"]; nombres.append((nm, tx * 512 + px / 4096 * 512 - x0, (ty + 1) * 512 - py / 4096 * 512 - y0))
    if not piezas: return [], nombres
    u = unary_union(piezas).buffer(-0.6)
    return [g for g in (list(u.geoms) if u.geom_type == "MultiPolygon" else [u]) if not g.is_empty], nombres


def _linea_nombre(nm):
    """Parte un nombre largo en dos líneas (Laguna / Redonda)."""
    nm = re.sub(r"\s+", " ", str(nm)).strip()
    if len(nm) <= 13 or " " not in nm: return nm
    pal = nm.split(" "); mejor = min(range(1, len(pal)), key=lambda i: abs(len(" ".join(pal[:i])) - len(" ".join(pal[i:]))))
    return " ".join(pal[:mejor]) + "\n" + " ".join(pal[mejor:])


_COSTA = {  # fcode GeoNames -> (clase, peso, patrón de nombre)
    "GULF": ("bay", 3.0, r"^(?:Golfo|Bah[ií]a)"), "BAY": ("bay", 2.6, r"^(?:Bah[ií]a|Golfo)"), "BAYS": ("bay", 2.0, r"^(?:Bah[ií]a|Golfo)"),
    "AREA": ("bay", 2.2, r"^(?:Bah[ií]a|Golfo|Ensenada)"),     # GeoNames guarda algunas bahías como AREA (p. ej. Bahía Escocesa)
    "INLT": ("bay", 1.2, r"^(?:Ensenada|Bah[ií]a|Boca)"), "COVE": ("bay", 1.0, r"^(?:Ensenada|Caleta|Bah[ií]a)"), "STRT": ("bay", 1.6, r"^(?:Canal|Paso|Estrecho)"),
    "CAPE": ("cape", 2.0, r"^(?:Cabo|Punta)"), "PT": ("cape", 1.4, r"^(?:Cabo|Punta)"), "PEN": ("cape", 1.6, r"^(?:Pen[ií]nsula)"),
    "ISL": ("islet", 1.8, r"^(?:Isla|Cayo)"), "ISLS": ("islet", 1.4, r"^(?:Cayos|Islas)"), "ISLT": ("islet", 1.0, r"^(?:Isla|Cayo)"), "CAY": ("islet", 1.0, r"^(?:Cayo|Cayos)"),
}
_TAM = {"bay": 42, "cape": 36, "islet": 34}


def _rotulos_costa(common, gn, g, D, cx, cy, W, H, m_px, cpx, libre, occ, pts, exn, out, n_max, verbose, clave_prov=""):
    """Rotula los accidentes costeros más importantes (importancia ~ n.º de nombres alternativos en GeoNames y cercanía a la provincia)."""
    import pandas as pd
    from scipy import ndimage as ndi
    from shapely.geometry import Point
    lon0, lat1 = common.px_world(cx - W / 2, cy - H / 2); lon1, lat0 = common.px_world(cx + W / 2, cy + H / 2)
    c = gn[(gn.fcode.isin(_COSTA)) & gn.name.notna() & (gn.lon > lon0) & (gn.lon < lon1) & (gn.lat > lat0) & (gn.lat < lat1)].copy()
    c = c[[bool(re.search(_COSTA[fc][2], str(nm), re.I)) for nm, fc in zip(c["name"], c.fcode)]]
    c = c[~c.name.map(_norm).isin(exn)].drop_duplicates("name")
    if not len(c): return 0
    # mar: máscara de la carpeta de trabajo (o, si falta, cota <= 0 del DEM)
    tx0, ty0, _, _ = map(int, open(f"{D}/dem_origin.txt").read().split())
    sf = f"{D}/sea_mask.npy"
    sea = (np.load(sf) > 0.5) if os.path.exists(sf) else (np.load(f"{D}/dem.npy") <= 0.5)
    s = 6; sm = sea[::s, ::s]
    gx0, gy0 = tx0 * common.TILE - (cx - W / 2), ty0 * common.TILE - (cy - H / 2)       # origen de la rejilla en px del lienzo
    prox = max(1, int(round(34 / s)))
    sm_seguro = ndi.binary_erosion(sm, iterations=prox)                              # el rótulo no toca la costa (ni la sombra de la losa)
    dist_g = lambda lon, lat: Point(lon, lat).distance(g)
    # importancia: tipo de rasgo + n.º de nombres alternativos + gran bono si el nombre lleva el de la provincia (Bahía de Samaná en Samaná) − lejanía
    c["score"] = [_COSTA[fc][1] + 0.6 * math.log1p(len([a for a in str(al).split(",") if a])) - 0.35 * dist_g(lo, la) * 111 / 10
                  + (2.5 if clave_prov and len(clave_prov) > 3 and clave_prov in _norm(nm) else 0.0)
                  for fc, al, lo, la, nm in zip(c.fcode, c["alt"].fillna(""), c.lon, c.lat, c["name"])]
    c = c.sort_values("score", ascending=False)
    cupo = {"bay": max(3, int(n_max * 0.75)), "cape": max(2, int(n_max * 0.4)), "islet": max(1, int(n_max * 0.25))}
    n = 0; usados = []
    for _, r in c.iterrows():
        if n >= n_max: break
        cl = _COSTA[r.fcode][0]
        dbg = os.environ.get('DEBUG_COSTA')
        if cupo[cl] <= 0:
            if dbg: print('  [costa] sin cupo', r['name'])
            continue
        px_, py_ = cpx(r.lon, r.lat)
        if not (0 < px_ < W and 0.03 * H < py_ < H):
            if dbg: print('  [costa] fuera del lienzo', r['name'])
            continue
        if any(math.hypot(px_ - a, py_ - b) < 3500 / m_px for a, b in usados):
            if dbg: print('  [costa] cerca de otro', r['name'])
            continue
        fs = _TAM[cl]; txt = _linea_nombre(str(r["name"]))
        sp = 0.18 if cl == "bay" else 0.14 if cl == "cape" else 0.06
        w, h = common.texto_rect(txt, fs, sp); w += 16; h += 10
        wc, hc = int(math.ceil(w / 2 / s)), int(math.ceil(h / 2 / s))
        rmax = 4500 if cl == "bay" else 2500                                           # m: cuánto puede alejarse el rótulo del rasgo
        R = int(rmax / m_px / s)
        ci, cj = int(round((py_ - gy0) / s)), int(round((px_ - gx0) / s))
        i0, i1, j0, j1 = max(0, ci - R - hc), min(sm.shape[0], ci + R + hc + 1), max(0, cj - R - wc), min(sm.shape[1], cj + R + wc + 1)   # ventana + medio rótulo: si no, un cabo (R pequeño) nunca cabría
        if i1 <= i0 or j1 <= j0:
            if dbg: print('  [costa] ventana vacía', r['name'])
            continue
        ok = ndi.minimum_filter(sm_seguro[i0:i1, j0:j1].astype(np.uint8), size=(2 * hc + 1, 2 * wc + 1), mode="constant", cval=0) == 1
        ii, jj = np.nonzero(ok)
        cerca_ = np.hypot(ii + i0 - ci, jj + j0 - cj) <= R; ii, jj = ii[cerca_], jj[cerca_]
        if not len(ii):
            if dbg: print('  [costa] sin mar libre cerca', r['name'])
            continue
        d = np.hypot(ii + i0 - ci, jj + j0 - cj); best = None
        for k in np.argsort(d):
            x = gx0 + (jj[k] + j0) * s; y = gy0 + (ii[k] + i0) * s
            rc = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
            if libre(rc, (None, None)):
                best = (x, y, rc); break
            if d[k] * s > rmax / m_px: break
        if not best:
            if dbg: print('  [costa] sin hueco libre', r['name'])
            continue
        x, y, rc = best; occ.append(rc); usados.append((px_, py_)); cupo[cl] -= 1
        lon, lat = common.px_world(x + cx - W / 2, y + cy - H / 2)
        out.append([txt, 0, 0, cl, 0, {"ll": [lon, lat], "anchor": "center", "size": fs}]); n += 1
        if verbose: print(f"  costa: {r['name']} ({r.fcode})")
    return n


def _rotulos_rios(common, g, cx, cy, W, H, url_base, occ, pts, out, n_max, verbose, fs=34, sp=0.12):
    """Nombres de ríos (OpenFreeMap) rotulados a lo largo del cauce, dentro de la provincia y sin pisar otros rótulos ni puntos.

    ml2drender no coloca texto sobre líneas, así que el rótulo se calcula aquí: se busca un tramo casi recto del río, se rota el texto con el
    ángulo del tramo y se comprueba el rectángulo girado contra lo ya ocupado. Hasta 2 rótulos por río (si es largo)."""
    import httpx, mapbox_vector_tile as mvt
    from shapely.geometry import LineString, MultiLineString, Polygon, Point, box
    from shapely.ops import linemerge, unary_union, transform as _tr
    z = 12; x0, y0 = cx - W / 2, cy - H / 2; piezas = {}; nombre_ok = {}
    with httpx.Client(timeout=60, follow_redirects=True) as c:
        for tx in range(int((x0 - 256) // 512), int((x0 + W + 256) // 512) + 1):
            for ty in range(int((y0 - 256) // 512), int((y0 + H + 256) // 512) + 1):
                try: r = c.get(f"{url_base}{z}/{tx}/{ty}.pbf")
                except Exception: continue
                if r.status_code != 200: continue
                d = r.content
                try: d = gzip.decompress(d)
                except Exception: pass
                t = mvt.decode(d)
                for f in t.get("waterway", {}).get("features", []):
                    p = f["properties"]; nm = p.get("name:es") or p.get("name")
                    if p.get("class") != "river" or not nm or f["geometry"]["type"] not in ("LineString", "MultiLineString"): continue
                    nm = re.sub(r"\s*\(.*?\)\s*", " ", str(nm)).strip()
                    lines = [f["geometry"]["coordinates"]] if f["geometry"]["type"] == "LineString" else f["geometry"]["coordinates"]
                    k_ = _norm(nm)                                            # «Río Camú» y «Rio Camu» son el mismo río: se unen y se conserva la grafía con tilde
                    if k_ in nombre_ok and unicodedata.normalize("NFD", nm) != nm: nombre_ok[k_] = nm
                    nombre_ok.setdefault(k_, nm)
                    for ln in lines:
                        if len(ln) < 2: continue
                        piezas.setdefault(k_, []).append(LineString([(tx * 512 + q[0] / 4096 * 512 - x0, (ty + 1) * 512 - q[1] / 4096 * 512 - y0) for q in ln]))
    if not piezas: return 0
    gpx = _tr(lambda a, b, *_: (common.world_px(a, b)[0] - x0, common.world_px(a, b)[1] - y0), g)
    dentro = gpx.buffer(-26)                                           # el rótulo no toca el borde de la losa
    dentro_ancho = gpx.buffer(-8)
    cand = []
    for k_, ls in piezas.items():
        nm = nombre_ok[k_]; m = unary_union(ls); m = linemerge(m) if m.geom_type == "MultiLineString" else m
        tramo = m.intersection(dentro)
        partes = [q for q in (list(tramo.geoms) if hasattr(tramo, "geoms") else [tramo]) if q.geom_type == "LineString" and q.length > 0]
        L = sum(q.length for q in partes)
        if partes: cand.append((L, nm, partes))
    cand.sort(key=lambda t: -t[0]); n = 0
    for L, nm, partes in cand:
        if n >= n_max: break
        txt = nm; w, h = common.texto_rect(txt, fs, sp, 0.55); w += 12; h = fs * 1.25
        pos = []
        for q in partes:
            if q.length < w * 1.05: continue
            for dd in np.arange(w / 2, q.length - w / 2 + 1, 20):
                ds = np.linspace(dd - w / 2, dd + w / 2, 9); P = np.array([q.interpolate(float(v)).coords[0] for v in ds])
                a, b = P[0], P[-1]; ch = b - a; lc = np.hypot(*ch)
                if lc < 0.72 * w: continue
                dev = np.abs(ch[0] * (P[:, 1] - a[1]) - ch[1] * (P[:, 0] - a[0])) / lc
                if dev.max() > 0.15 * w + 8: continue
                ang = math.degrees(math.atan2(ch[1], ch[0]))
                if ang > 90: ang -= 180
                if ang < -90: ang += 180
                ctr = P[4]; th = math.radians(ang); co, si = math.cos(th), math.sin(th)
                poly = Polygon([(ctr[0] + u * co - v * si, ctr[1] + u * si + v * co) for u, v in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))])
                pos.append((dev.max() / w + 0.0004 * abs(dd - q.length / 2), float(ctr[0]), float(ctr[1]), ang, poly))
        pos.sort(key=lambda t: t[0]); puestos = []
        if verbose and os.environ.get('DEBUG_RIOS'): print(f'   {nm}: L={L:.0f}, w={w:.0f}, posiciones={len(pos)}')
        for sc, x, y, ang, poly in pos:
            if len(puestos) >= 2: break
            if any(math.hypot(x - a_, y - b_) < 1000 for a_, b_ in puestos): continue
            bx = poly.bounds
            if bx[0] < 0.01 * W or bx[2] > 0.99 * W or bx[1] < 0.03 * H or bx[3] > 0.965 * H: continue
            if any(poly.intersects(box(*qq)) for qq in occ): continue
            if any(poly.distance(Point(px, py)) < 12 for px, py in pts): continue
            if not poly.within(dentro_ancho): continue                   # el rótulo entero queda dentro de la provincia
            lon, lat = common.px_world(x + x0, y + y0)
            if not Point(lon, lat).within(g): continue                    # comprobación independiente en lon/lat
            occ.append(bx); puestos.append((x, y))
            out.append([txt, 0, 0, "xrio", round(ang, 1), {"ll": [lon, lat], "anchor": "center", "size": fs}])
        if puestos:
            n += 1
            if verbose: print(f"  río: {nm} ({len(puestos)})")
    return n


def rotulos_extra(work, slug, n_cimas=12, n_parajes=50, sep_cimas_km=3.6, sep_parajes_km=2.3, verbose=True, aguas=True, costa=8, cimas_manuales=None, zona_titulo=None, rios=8):
    """Calcula y guarda los rótulos extra. Devuelve (n_cimas, n_parajes). Requiere que ya existan data/<slug>.geojson y data_<slug>/dem.npy."""
    import common
    from shapely.geometry import shape, Point
    lf = f"{work}/data/{slug}_labels_extra.json"
    if os.path.exists(lf): os.remove(lf)
    if n_cimas <= 0 and n_parajes <= 0 and not aguas and not costa and not rios: return 0, 0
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
    gn = _geonames(work); gn_all = gn; gn = gn[(gn.lon > -72.1) & (gn.lon < -68.0) & (gn.lat > 17.3) & (gn.lat < 20.1)]
    b = zona.bounds; gn = gn[(gn.lon > b[0]) & (gn.lon < b[2]) & (gn.lat > b[1]) & (gn.lat < b[3])]
    gn = gn[[Point(a, c).within(zona) for a, c in zip(gn.lon, gn.lat)]].copy()
    # -------- espacio ocupado por lo que OSM ya dibuja --------
    occ, pts = [], []
    if zona_titulo: occ.append(tuple(zona_titulo))                       # título, subtítulo y rótulo pequeño reales (medidos como los dibuja post_tz): nada se coloca debajo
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
    def tope_y(r): return 0.03 * H                                                          # el título real va en `occ` (zona_titulo)
    def libre(r, propio):
        if r[0] < 0.01 * W or r[2] > 0.99 * W or r[1] < tope_y(r) or r[3] > 0.965 * H: return False
        if any(not (r[2] < q[0] or r[0] > q[2] or r[3] < q[1] or r[1] > q[3]) for q in occ): return False
        return not any((px, py) != propio and r[0] - 8 < px < r[2] + 8 and r[1] - 8 < py < r[3] + 8 for px, py in pts)
    out = []
    def libre_sin_pts(r):
        if r[0] < 0.01 * W or r[2] > 0.99 * W or r[1] < tope_y(r) or r[3] > 0.965 * H: return False
        return not any(not (r[2] < q[0] or r[0] > q[2] or r[3] < q[1] or r[1] > q[3]) for q in occ)
    def poner(txt, lon, lat, fs, kind, forzar=False):
        x, y = cpx(lon, lat)
        for a in ("left", "right", "top", "bottom"):
            r = rect(x, y, txt, fs, a)
            if libre(r, (x, y)):
                occ.append(r); pts.append((x, y)); out.append([txt, 0, 0, kind, 0, {"ll": [lon, lat], "anchor": a, **({"force": True} if forzar else {})}]); return True
        if forzar:                                                 # cima pedida por nombre: se tolera un poblado pequeño cerca y un roce de unos px con otro rótulo
            for t_ in (txt, txt.split("\n")[0]):                    # con altura; si no cabe, solo el nombre
                for a in ("left", "right", "top", "bottom"):
                    r = rect(x, y, t_, fs, a); rs = (r[0] + 12, r[1] + 10, r[2] - 12, r[3] - 10)
                    if libre_sin_pts(rs):
                        occ.append(r); pts.append((x, y)); out.append([t_, 0, 0, kind, 0, {"ll": [lon, lat], "anchor": a, "force": True}]); return True
        return False
    # -------- lagunas, lagos y presas (GeoNames) anclados al polígono de agua de OpenFreeMap --------
    na = 0
    if aguas:
        try:
            lagos, wn = _osm_aguas(common, cx, cy, W, H, url_base)
            for nm, x, y in wn:                                    # lo que OSM ya rotula: no repetir y reservar su sitio
                exn.add(_norm(nm)); occ.append((x - 0.31 * 36 * len(nm), y - 24, x + 0.31 * 36 * len(nm), y + 24)); pts.append((x, y))
            ya_osm = [Point(x, y) for _, x, y in wn]
            amin = (80000 / m_px ** 2)                             # mínimo ~0,08 km²
            ga = gn[((gn.fclass == "H") & gn.fcode.isin(["LK", "LKS", "LKI", "LKN", "LGN", "RSV", "MRSH", "PND", "PNDI"])
                     & gn.name.astype(str).str.contains(r"^(?:Laguna|Lago|Lagunas|Embalse|Presa|Charca|Ci[eé]naga)", case=False, regex=True))
                    | ((gn.fclass == "S") & (gn.fcode == "DAM") & gn.name.astype(str).str.contains(r"^(?:Presa|Embalse)", case=False, regex=True))]
            prio = {"LK": 0, "LKS": 0, "LGN": 0, "LKN": 0, "LKI": 1, "RSV": 1, "DAM": 2, "MRSH": 3, "PND": 3, "PNDI": 3}
            asign = {}                                             # índice de polígono -> (prioridad, distancia, nombre)
            for _, r in ga.iterrows():
                x, y = cpx(r.lon, r.lat); pt = Point(x, y); nm = str(r["name"])
                if _norm(nm) in exn: continue
                tope = (1800 if r.fcode == "DAM" else 1100) / m_px
                cand = [(pt.distance(pg), i) for i, pg in enumerate(lagos) if pg.area >= amin and pt.distance(pg) <= tope]
                if not cand: continue
                dist, i = min(cand)
                if any(lagos[i].distance(q) < 36 for q in ya_osm): continue          # OSM ya lo rotula
                clave = (0 if r.fcode == "DAM" and re.match(r"(?i)presa", nm) else 1, prio.get(r.fcode, 3), dist)
                if i not in asign or clave < asign[i][0]: asign[i] = (clave, nm)
            for i in sorted(asign, key=lambda k: -lagos[k].area):
                pg = lagos[i]; nm = asign[i][1]; txt = _linea_nombre(nm)
                fs = 36 if pg.area > 6e4 else 32; lines = txt.split("\n")
                w = 0.60 * fs * max(len(l) for l in lines) + 10; h = fs * 1.25 * len(lines)
                c0 = pg.representative_point() if not pg.centroid.within(pg) else pg.centroid
                x0_, y0_, x1_, y1_ = pg.bounds; pos = []
                if (x1_ - x0_) >= w * 1.05 and (y1_ - y0_) >= h * 1.4:   # cabe dentro
                    pos.append(("center", c0.x, c0.y, (c0.x - w / 2, c0.y - h / 2, c0.x + w / 2, c0.y + h / 2)))
                o = 8; yy = c0.y
                try:                                                   # borde real del agua a la altura del centro (no el de la caja)
                    from shapely.geometry import LineString
                    seg = pg.intersection(LineString([(x0_ - 1, yy), (x1_ + 1, yy)])); x0_h, x1_h = seg.bounds[0], seg.bounds[2]
                except Exception: x0_h, x1_h = x0_, x1_
                pos += [("left", x1_h + o, yy, (x1_h + o, yy - h / 2, x1_h + o + w, yy + h / 2)), ("right", x0_h - o, yy, (x0_h - o - w, yy - h / 2, x0_h - o, yy + h / 2)),
                        ("bottom", c0.x, y0_ - o, (c0.x - w / 2, y0_ - o - h, c0.x + w / 2, y0_ - o)), ("top", c0.x, y1_ + o, (c0.x - w / 2, y1_ + o, c0.x + w / 2, y1_ + o + h))]
                for a, x, y, r in pos:
                    if libre(r, (x, y)):
                        occ.append(r); lon, lat = common.px_world(x + cx - W / 2, y + cy - H / 2)
                        out.append([txt, 0, 0, "xagua", 0, {"ll": [lon, lat], "anchor": a, "size": fs}]); na += 1; break
                else:
                    if verbose: print("  agua sin sitio:", nm)
        except Exception as e:
            if verbose: print("aviso: rótulos de lagunas/presas omitidos:", repr(e)[:160])
    # -------- bahías, golfos, cabos, puntas e islas (GeoNames) rotulados sobre el mar, sin pisar tierra ni otros rótulos --------
    ncost = 0
    if costa and costa > 0:
        try:
            ncost = _rotulos_costa(common, gn_all, g, D, cx, cy, W, H, m_px, cpx, libre, occ, pts, exn, out, costa, verbose, _norm(slug.replace("_tz", "").replace("_", " ")))
        except Exception as e:
            if verbose: print("aviso: rótulos de bahías/cabos omitidos:", repr(e)[:160])
    # -------- nombres de ríos (a lo largo del cauce) --------
    nr = 0
    if rios and rios > 0:
        try:
            nr = _rotulos_rios(common, g, cx, cy, W, H, url_base, occ, pts, out, int(rios), verbose)
        except Exception as e:
            if verbose: print("aviso: nombres de ríos omitidos:", repr(e)[:160])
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
        forz = []                                                  # cimas forzadas (lista interna + las que pase el usuario): se ajustan al máximo local del DEM
        for nom, la, lo in list(FORZADAS) + [tuple(m[:3]) for m in (cimas_manuales or [])]:
            if not Point(lo, la).within(zona) or _norm(nom) in exn: continue
            x0f, y0f = common.world_px(lo, la); i0f = int(y0f - ty0 * common.TILE); j0f = int(x0f - tx0 * common.TILE); rr = max(2, int(500 / m_px))
            w_ = dem[max(0, i0f - rr):i0f + rr + 1, max(0, j0f - rr):j0f + rr + 1]
            if w_.size and np.isfinite(w_).any():
                a_, b_ = np.unravel_index(int(np.nanargmax(w_)), w_.shape)
                lo, la = common.px_world(tx0 * common.TILE + max(0, j0f - rr) + b_, ty0 * common.TILE + max(0, i0f - rr) + a_)
                forz.append((nom, la, lo, float(np.nanmax(w_))))
        cand = [c_ for c_ in cand if not any(math.hypot(*[(v1 - v2) * k for v1, v2, k in ((c_[3], f[2], 102000), (c_[2], f[1], 110574))]) < 800 for f in forz)]   # GeoNames ya trae esa loma con otro nombre
        for nom, la, lo, el in forz: cand.append((el + 2e4, nom, la, lo, el))
        cand.sort(key=lambda t: -t[0]); sel = [(float(p[0]), p[2], p[3]) for p in []]
        puestos = [(x, y) for x, y in pts]; sep = sep_cimas_km * 1000 / m_px
        for t in cand:
            if nc >= n_cimas: break
            e, nom, la, lo = t[0], t[1], t[2], t[3]; el = t[4] if len(t) > 4 else e
            x, y = cpx(lo, la)
            famosa = nom in CORRECCIONES or any(nom == f[0] for f in forz)
            if not famosa and any(math.hypot(x - a, y - b) < sep for a, b in puestos): continue
            if poner(f"{nom}\n{int(round(el))}", lo, la, 34, "xpeak", forzar=famosa): nc += 1; puestos.append((x, y))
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
    if verbose: print(f"rótulos extra: {nc} cimas, {nv} parajes, {na} lagunas/presas, {ncost} rasgos costeros, {nr} ríos (ya había {len(ex)} de OSM)")
    return nc, nv
