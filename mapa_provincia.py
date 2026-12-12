#!/usr/bin/env python3
"""Cartel de relieve sombreado de una provincia de la República Dominicana con ml2drender.

Uso en terminal:   python mapa_provincia.py "Monte Cristi"
Uso en Jupyter:    from mapa_provincia import generar; generar("Samaná")

Solo hay que cambiar el nombre de la provincia: el script descarga el límite (OSM/Nominatim),
el DEM (AWS Terrarium), la costa y las teselas vectoriales (OpenFreeMap), calcula el lienzo,
el tinte y la exageración vertical según el relieve, y compone el cartel final.
"""
import json, math, os, subprocess, sys, time, unicodedata
import numpy as np
import httpx

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

REGIONES = {  # regiones de desarrollo de la República Dominicana
    "CIBAO NORTE": ["Santiago", "Espaillat", "Puerto Plata"],
    "CIBAO SUR": ["La Vega", "Monseñor Nouel", "Sánchez Ramírez"],
    "CIBAO NORDESTE": ["Duarte", "Hermanas Mirabal", "María Trinidad Sánchez", "Samaná"],
    "CIBAO NOROESTE": ["Valverde", "Monte Cristi", "Dajabón", "Santiago Rodríguez"],
    "VALDESIA": ["Azua", "Peravia", "San Cristóbal", "San José de Ocoa"],
    "ENRIQUILLO": ["Barahona", "Bahoruco", "Independencia", "Pedernales"],
    "EL VALLE": ["Elías Piña", "San Juan"],
    "YUMA": ["La Altagracia", "La Romana", "El Seibo"],
    "HIGÜAMO": ["San Pedro de Macorís", "Hato Mayor", "Monte Plata"],
    "OZAMA": ["Distrito Nacional", "Santo Domingo"],
}


def _norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return "".join(c if c.isalnum() else " " for c in s).split()


def _slug(nombre):
    return "".join(_norm(nombre))


def _region(nombre):
    n = _norm(nombre)
    for reg, provs in REGIONES.items():
        if any(_norm(p) == n for p in provs):
            return reg
    return None


# ------------------------------------------------------------------ 1. límite
FUENTE_LIMITES = None   # dict(archivo=..., campo=...) -> límites propios (IGN, ONE...) en lugar de OSM


def _limite_archivo(nombre, destino):
    """Une las entidades de un shp/gpkg/geojson cuyo campo coincide con `nombre` («A + B» une varias). Guarda un Feature GeoJSON en lon/lat."""
    from pyogrio import raw as pr
    from shapely import wkb as _wkb
    import shapely
    from shapely.geometry import mapping
    from shapely.ops import unary_union
    from pyproj import Transformer
    f = FUENTE_LIMITES
    meta, _, geoms, campos = pr.read(f["archivo"], layer=f.get("capa"), force_2d=True)
    nom = list(meta["fields"]); cols = {n: campos[i] for i, n in enumerate(nom)}
    campo = f.get("campo") or next((n for n in nom if "".join(_norm(n)) in ("provincia", "prov", "nombre", "name1", "toponimia", "name")), nom[0])
    if campo not in cols:
        raise SystemExit(f"El campo «{campo}» no existe. Campos disponibles: {nom}")
    sel = []
    for parte in [p.strip() for p in nombre.split("+")]:
        c = [_wkb.loads(bytes(g)) for g, v in zip(geoms, cols[campo]) if g is not None and _norm(str(v)) == _norm(parte)]
        if not c:
            raise SystemExit(f"«{parte}» no está en el campo «{campo}». Ejemplos: {sorted(set(map(str, cols[campo])))[:40]}")
        sel += c
    g = unary_union([x.buffer(0.0) for x in sel])
    crs = meta.get("crs")
    if crs and "4326" not in str(crs):
        t = Transformer.from_crs(crs, 4326, always_xy=True)
        g = shapely.transform(g, lambda c: np.column_stack(t.transform(c[:, 0], c[:, 1])))
    json.dump({"type": "Feature", "properties": {"name": nombre}, "geometry": mapping(g)}, open(destino, "w"))
    print("límite (archivo):", nombre, "<-", os.path.basename(f["archivo"]))


def descargar_limite(nombre, destino):
    """Polígono de la provincia desde Nominatim (OSM) o, si FUENTE_LIMITES está definido, desde tu archivo. Guarda un Feature GeoJSON."""
    if FUENTE_LIMITES:
        return _limite_archivo(nombre, destino)
    H = {"User-Agent": "mapa-provincia-ml2drender/1.0"}
    intentos = [
        {"state": nombre, "country": "Dominican Republic"},
        {"state": f"Provincia {nombre}", "country": "Dominican Republic"},
        {"q": f"{nombre} Province, Dominican Republic"},
        {"q": f"Provincia {nombre}, República Dominicana"},
    ]
    for q in intentos:
        r = httpx.get("https://nominatim.openstreetmap.org/search", headers=H, timeout=60,
                      params={**q, "format": "jsonv2", "polygon_geojson": 1, "limit": 8})
        r.raise_for_status()
        time.sleep(1.1)                                      # cortesía con Nominatim
        for it in r.json():
            g = it.get("geojson") or {}
            lat, lon = float(it["lat"]), float(it["lon"])
            if (g.get("type") in ("Polygon", "MultiPolygon") and it.get("osm_type") == "relation"
                    and 17.3 < lat < 20.2 and -72.2 < lon < -68.1
                    and it.get("addresstype") in ("state", "province", "region", "city", "county")):
                json.dump({"type": "Feature", "properties": {"name": it.get("display_name", nombre)},
                           "geometry": g}, open(destino, "w"))
                print("límite:", it.get("display_name"))
                return
    raise SystemExit(f"No encontré el polígono de «{nombre}» en Nominatim. "
                     f"Comprueba la ortografía (p. ej. «Monseñor Nouel», «San Pedro de Macorís»).")


# ------------------------------------------------------------------ pasos
def _paso(script, env, *args):
    """Ejecuta un script del paquete mostrando su salida en vivo (así el panel y la consola enseñan qué está haciendo)."""
    p = subprocess.Popen([sys.executable, "-u", "-I", os.path.join(AQUI, script), *args], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    lineas = []
    for ln in p.stdout:
        ln = ln.rstrip()
        if ln: lineas.append(ln); print(ln, flush=True)
    if p.wait():
        print("\n".join(lineas[-30:]))
        raise SystemExit(f"falló {script}")
    return (lineas or [""])[-1]


def _limpiar_rotulo_auto_antiguo(lf):
    """Versiones anteriores guardaban el rótulo automático del mar en <slug>_labels.json (a veces junto a otros rótulos);
    se quita de ahí para no duplicarlo. Los demás rótulos (bahías, sierras...) se conservan."""
    try:
        d = json.load(open(lf))
        n = [e for e in d if not (e[3] == "sea" and str(e[0]).replace("\n", " ") in ("Mar Caribe", "Océano Atlántico"))]
        if len(n) != len(d):
            if n: json.dump(n, open(lf, "w"), ensure_ascii=False)
            else: os.remove(lf)
    except Exception:
        pass


def _rotulo_mar(sea, D, common, anillos_px, etiq, margen=70):
    """Busca en el mar un sitio donde el rótulo ENTERO (con `margen` px de aire) no toque tierra, la losa de la provincia, otras etiquetas
    ni los bordes/título, lo más cerca posible del centro de la provincia. Devuelve la entrada [texto, fx, fy, "sea", 0, opciones] o None."""
    from PIL import Image, ImageDraw
    from scipy import ndimage as ndi
    tx0, ty0, _, _ = map(int, open(f"{D}/dem_origin.txt").read().split())
    cx, cy, W, H = common.view_rect()
    s = 8
    sm = sea[::s, ::s] > 0.5
    gh, gw = sm.shape
    gx0, gy0 = tx0 * common.TILE, ty0 * common.TILE                       # origen de la rejilla en px de mundo
    ox, oy = cx - W / 2, cy - H / 2                                        # origen del lienzo en px de mundo
    X = gx0 - ox + np.arange(gw) * s; Y = gy0 - oy + np.arange(gh) * s    # coordenadas del lienzo de cada celda
    pm = Image.new("L", (gw, gh), 0); dd = ImageDraw.Draw(pm)
    for ring in anillos_px: dd.polygon([((x - gx0) / s, (y - gy0) / s) for x, y in ring], fill=255)
    prov = np.asarray(pm) > 0
    ocupado = ndi.binary_dilation(prov, iterations=max(1, int(round((0.014 * W + margen) / s))))     # tierra + espesor/sombra de la losa + aire
    if etiq and os.path.exists(etiq):                                      # etiquetas de lugares y aguas ya dibujadas
        a = np.asarray(Image.open(etiq).convert("RGBA"))[..., 3] > 8
        hh, ww = a.shape[0] // s * s, a.shape[1] // s * s
        blk = a[:hh, :ww].reshape(hh // s, s, ww // s, s).max((1, 3))
        yi = np.clip(np.round(Y / s).astype(int), 0, blk.shape[0] - 1); xi = np.clip(np.round(X / s).astype(int), 0, blk.shape[1] - 1)
        ocupado |= ndi.binary_dilation(blk[np.ix_(yi, xi)], iterations=max(1, int(round(margen / s))))
    libre = sm & ~ocupado
    pxc = np.array([[(x - ox), (y - oy)] for x, y in [np.mean([p for r in anillos_px for p in r], axis=0)]])[0]   # centro de la provincia (lienzo)
    XX, YY = np.meshgrid(X, Y)
    # nombre del mar según el mar MÁS CERCANO a la provincia (no según su centro: Monte Plata está al sur de 19° pero su mar es la bahía de Samaná, Atlántico)
    d_mar = np.where(sm, np.hypot(XX - pxc[0], YY - pxc[1]), np.inf)
    if not np.isfinite(d_mar).any(): return None
    jm, im_ = np.unravel_index(np.argmin(d_mar), d_mar.shape)
    lon_p, lat_p = common.px_world(X[im_] + ox, Y[jm] + oy)
    base = "Océano Atlántico" if (lat_p > 18.8 or lon_p > -68.5) else "Mar Caribe"
    # «mar abierto»: el rótulo del océano no debe caer dentro de una bahía (p. ej. Bahía de Samaná), así que se prefieren sitios con mucha agua
    # alrededor (distancia a tierra); si no hay ninguno con ese margen, se baja el listón hasta aceptar cualquier sitio de mar libre.
    lon2, lat2 = common.px_world(pxc[0] + ox + 1000, pxc[1] + oy)
    m_px = 6371000 * np.radians(abs(lon2 - lon_p)) * np.cos(np.radians(lat_p)) / 1000.0      # metros por px del lienzo
    claro_m = ndi.distance_transform_edt(np.pad(sm, 1, constant_values=True))[1:-1, 1:-1] * s * m_px   # distancia a la tierra más cercana (m)
    def cerca_abierto(umbral):
        """Celdas a menos de `umbral` m de un punto con >= `umbral` m de agua en todas direcciones (el rótulo toca mar abierto, no una bahía)."""
        if umbral <= 0: return np.ones_like(sm, bool)
        centros = claro_m >= umbral
        if not centros.any(): return np.zeros_like(sm, bool)
        return ndi.distance_transform_edt(~centros) * s * m_px <= umbral
    for size in (68, 56, 46, 38):
        for texto in (base.replace(" ", "\n", 1), base):                  # primero en 2 líneas (más compacto), luego en 1
            w, h = common.texto_rect(texto, size, 0.45)
            wc, hc = int(np.ceil((w / 2 + margen) / s)), int(np.ceil((h / 2 + margen) / s))
            if 2 * wc + 1 > gw or 2 * hc + 1 > gh: continue
            cabe = ndi.minimum_filter(libre.astype(np.uint8), size=(2 * hc + 1, 2 * wc + 1), mode="constant", cval=0) == 1
            cabe &= (XX - w / 2 >= 0.04 * W) & (XX + w / 2 <= 0.96 * W) & (YY - h / 2 >= 0.19 * H) & (YY + h / 2 <= 0.92 * H)
            if cabe.any():
                dist = np.hypot(XX - pxc[0], YY - pxc[1])
                for umbral in (14000, 11000, 9000, 7000, 5000, 0):             # primero mar muy abierto, luego menos (en una bahía no cabe un disco grande de agua)
                    ok = cabe & (cerca_abierto(umbral))
                    if ok.any(): break
                dist[~ok] = np.inf
                j, i = np.unravel_index(np.argmin(dist), dist.shape)
                if claro_m[j, i] < 3500:                                       # solo cabe en una bahía o brazo de mar estrecho: ya lo nombra su rótulo de bahía
                    print(f"rótulo del mar omitido: solo hay mar encerrado (a {claro_m[j, i] / 1000:.1f} km de tierra)"); return None
                print(f"rótulo del mar: {texto.replace(chr(10), ' ')} (tamaño {size}, a {claro_m[j, i] / 1000:.0f} km de tierra)")
                return [texto, float(X[i] / W), float(Y[j] / H), "sea", 0, {"anchor": "center", "size": size}]
    return None


def generar(provincia, salida=None, trabajo=None, region=None, subtitulo=None, lienzo=None,
            etiquetas=None, mostrar=True, mejoras=True, reusar=True, dem="terrarium", luz_blender=False, luz_mezcla=0.6, limites=None, titulo=None, escala=None,
            cimas=12, parajes=40, aguas=True, costa=8, cimas_manuales=None, estilo_relieve=None, elaboracion=None, fuentes=None, titulo_pequeno=None, progreso=None, lado_mayor=None, calidad=93, rios=8):
    """Genera el cartel de `provincia`. Devuelve la ruta del JPG.

    mejoras    True: texture shading, contexto gris-azulado, halo adaptativo y wobble sutil (consejos de somethingaboutmaps).
    dem        "terrarium" (por defecto, ~30 m SRTM), "gem15" (GEM-15 de Google, 15 m, CC BY 4.0), "cop30" (Copernicus GLO-30) o ruta(s) a GeoTIFF local separadas por ';' (p. ej. ALOS PALSAR 12,5 m).
    luz_blender True: la luz y las sombras del relieve se renderizan con Blender (Cycles) y se mezclan (luz_mezcla 0-1) con el sombreado numérico.
    reusar     True: reutiliza el DEM y la costa ya descargados en la carpeta de trabajo.
    lienzo     (ancho, alto) en px; por defecto se calcula a partir del tamaño de la provincia.
    escala     None = barra de escala colocada sola, sin chocar con provincia, rótulos ni etiquetas; (fx, fy) = posición manual (fracción del lienzo).
    cimas      n.º de cimas con altitud que se añaden a las de OSM (GeoNames + DEM); 0 = ninguna.
    parajes    n.º de poblados/parajes extra (GeoNames) que no trae OSM; 0 = ninguno.
    aguas      True: rotula lagunas, lagos y presas con nombre (GeoNames) que OSM trae sin rótulo, p. ej. Laguna Redonda y Laguna Limón.
    costa      n.º máximo de bahías, golfos, ensenadas, cabos, puntas e islas (GeoNames) que se rotulan sobre el mar; 0 = ninguno.
    cimas_manuales lomas que se rotulan sí o sí si caen en la provincia: [(nombre, lat, lon), ...]; la cima se ajusta al punto más alto del DEM a <500 m. Ya incluye «Loma Come Gente» (Valverde).
    estilo_relieve nombre de un estilo de estilos_relieve.py (rampa de color + sombreado): «Hipsométrico clásico», «Suizo gris azulado (Imhof)», «Sepia antiguo»… None = pergamino verde.
    elaboracion texto de autoría abajo a la derecha (p. ej. "Elaboración: @Elisaury Suárez"); None = sin créditos.
    fuentes    líneas de fuentes bajo la autoría; None = por defecto (DEM, OSM/OpenFreeMap, GeoNames y límites IGN u OSM según `limites`).
    progreso   función f(fraccion 0-1, texto) para barras de progreso.
    lado_mayor px del lado mayor de la imagen final (p. ej. 2000, 3000, 6000); None = tamaño nativo del lienzo (~3800-4400 px). Por encima del nativo la imagen
               se reescala (más píxeles para imprimir, no más detalle). El formato sale de la extensión de `salida`: .jpg o .png.
    calidad    calidad JPG (1-100).
    rios       n.º máximo de ríos cuyo nombre se rotula a lo largo del cauce (OpenFreeMap); 0 = ninguno.
    etiquetas  lista opcional [[texto, fx, fy, tipo, rot], ...]; fx/fy son fracciones del lienzo,
               tipo: sea | bay | lake | range; rot en grados.
    """
    global FUENTE_LIMITES
    FUENTE_LIMITES = limites      # p. ej. dict(archivo="provincias.gpkg", campo="TOPONIMIA") para usar el IGN
    t0 = time.time()
    def _p(f, t=""):
        print(f"[{int(f * 100):3d}%] {t}")
        if progreso:
            try: progreso(f, t)
            except Exception: pass
    _p(0.02, "preparando")
    slug = _slug(provincia) + "_tz"
    work = os.path.abspath(trabajo or os.environ.get("WORK") or os.path.join(os.getcwd(), "trabajo"))
    os.makedirs(f"{work}/data", exist_ok=True)
    env = {**os.environ, "WORK": work, "MUNI": slug, "ESTILO": "tz", "SUAVE": "1", "CY_SHIFT": "0.05",
           "ESTILO_REL": estilo_relieve or "", "MEJORAS": "1" if mejoras else "0", "LUZ_BLENDER": "1" if luz_blender else "0", "LUZ_MEZCLA": str(luz_mezcla)}
    for k in ("NOSEA", "PALETA", "EX", "TINT_SCALE", "CANVAS"):
        env.pop(k, None)
    for k in ("NOSEA", "PALETA", "EX", "TINT_SCALE", "CANVAS"):
        os.environ.pop(k, None)
    os.environ.update(WORK=work, MUNI=slug, ESTILO="tz", SUAVE="1", CY_SHIFT="0.05")
    import importlib, common
    importlib.reload(common)

    # 1) límite
    _p(0.05, "límite de la provincia")
    gj = f"{work}/data/{slug}.geojson"
    if not os.path.exists(gj):
        descargar_limite(provincia, gj)

    # 2) lienzo a partir del bbox (la provincia ocupa ~66 % del alto y ~82 % del ancho)
    x0, y0, x1, y1 = common.bbox_px()
    bw, bh = x1 - x0, y1 - y0
    if lienzo:
        W, H = lienzo
    else:
        H = max(bh / 0.66, bw / 0.82 / 1.75); W = max(bw / 0.82, H * 0.62)
        W, H = int(round(W, -2)), int(round(H, -2))
    if max(W, H) > 8000:
        print(f"aviso: lienzo grande {W}x{H}; si falta memoria usa lienzo=(…)")
    env["CANVAS"] = os.environ["CANVAS"] = f"{W}x{H}"
    importlib.reload(common)
    print(f"lienzo {W}x{H}")

    # 3) DEM, costa y parámetros según el relieve
    _p(0.12, "DEM y costa")
    D = f"{work}/data_{slug}"
    _dem_nombre = {"terrarium": "AWS Terrain Tiles (SRTM)", "gem15": "GEM-15 © Google (CC BY 4.0), 15 m", "cop30": "Copernicus GLO-30"}.get(dem, "DEM propio")
    _fa = f"{D}/dem_fuente.txt"
    _ant = open(_fa).read() if os.path.exists(_fa) else "terrarium"
    if not (reusar and os.path.exists(f"{D}/dem.npy") and _ant == dem):
        if dem == "terrarium":
            _paso("fetch_dem.py", env)
            open(_fa, "w").write("terrarium")
        else:
            _paso("fetch_dem_alt.py", {**env, "FUENTE_DEM": dem})
    if not (reusar and os.path.exists(f"{D}/sea_mask.npy")):
        _paso("osm_sea_mask.py", env)
    dem = np.load(f"{D}/dem.npy")
    # cota p99 solo dentro de la provincia (el mosaico incluye terreno vecino)
    from PIL import Image as _I, ImageDraw as _D
    tx0_, ty0_, _, _ = map(int, open(f"{D}/dem_origin.txt").read().split())
    q = 4
    pm = _I.new("L", (dem.shape[1] // q, dem.shape[0] // q), 0); dd = _D.Draw(pm)
    g_ = common.province()
    for ring in (g_["coordinates"] if g_["type"] == "Polygon" else [r for p_ in g_["coordinates"] for r in p_]):
        dd.polygon([((common.world_px(c[0], c[1])[0] - tx0_ * common.TILE) / q,
                     (common.world_px(c[0], c[1])[1] - ty0_ * common.TILE) / q) for c in ring], fill=255)
    en_prov = np.asarray(pm) > 0
    pos = dem[::q, ::q][:en_prov.shape[0], :en_prov.shape[1]][en_prov]
    pos = pos[pos > 5]
    p99 = float(np.percentile(pos, 99)) if pos.size else 300.0
    # provincias muy llanas: más exageración vertical y rampa de color más ceñida
    env["TINT_SCALE"] = f"{float(np.clip(p99 / 2200, 0.35, 1.0)) if p99 >= 250 else float(np.interp(p99, [60, 250], [0.14, 0.35])):.2f}"
    _ex = float(np.interp(p99, [900, 1600], [3.6, 2.0]))
    if p99 < 450:
        _ex = 3.6 * float(np.clip(450 / max(p99, 1), 1.0, 3.5))
    env["EX"] = f"{_ex:.1f}"
    sea = np.load(f"{D}/sea_mask.npy").astype(np.float32)
    hay_mar = (sea > 0.5).mean() > 0.02
    if not hay_mar:
        env["NOSEA"] = "1"
    print(f"cota p99 {p99:.0f} m -> EX {env['EX']}, TINT_SCALE {env['TINT_SCALE']}, mar: {'sí' if hay_mar else 'no'}")

    # 3b) cimas y parajes que OSM no trae
    _p(0.25, "cimas, parajes y aguas")
    try:
        import extras_auto, importlib as _il; _il.reload(extras_auto)
        _cx, _cy, _W, _H = common.view_rect()
        _zt = common.zona_titulo((titulo or provincia).upper(), subtitulo or (f"PROVINCIA · REGIÓN {region or _region(provincia)}" if (region or _region(provincia)) else "PROVINCIA"),
                                 titulo_pequeno or "REPÚBLICA DOMINICANA", _W, _H)
        extras_auto.rotulos_extra(work, slug, n_cimas=cimas, n_parajes=parajes, aguas=aguas, costa=int(costa or 0), cimas_manuales=cimas_manuales, zona_titulo=_zt, rios=int(rios or 0))
    except Exception as e:
        print("aviso: no se pudieron añadir cimas/parajes extra:", repr(e)[:200])
    # 4) relieve, mar y capa de etiquetas (primero las etiquetas: el rótulo del mar se coloca después, en un hueco libre)
    lf = f"{work}/data/{slug}_labels.json"; lfa = f"{work}/data/{slug}_labels_auto.json"
    if os.path.exists(lfa): os.remove(lfa)
    if etiquetas is not None:
        json.dump(etiquetas, open(lf, "w"))
    else:
        _limpiar_rotulo_auto_antiguo(lf)
    _p(0.32, "relieve sombreado")
    _paso("make_relief.py", env)
    if hay_mar:
        _p(0.5, "mar")
        _paso("make_sea.py", env)
    raw = f"{work}/{slug}_raw.png"
    cx, cy, W_, H_ = common.view_rect()
    g = common.province()
    anillos = g["coordinates"] if g["type"] == "Polygon" else [r for p in g["coordinates"] for r in p]
    anillos_px = [[common.world_px(c[0], c[1]) for c in r] for r in anillos]
    _p(0.58, "etiquetas")
    if mejoras:
        env["ETIQ"] = f"{work}/{slug}_etiquetas.png"
        _paso("render_tz.py", {**env, "CAPA": "etiquetas"}, env["ETIQ"])

    # 5) rótulo automático del mar (si no hay etiquetas manuales ni rótulos fijos de la provincia)
    if etiquetas is None and hay_mar and not slug.startswith(("barahona", "montecristi", "jarabacoa")):
        rot = _rotulo_mar(sea, D, common, anillos_px, env.get("ETIQ"))
        if rot:
            json.dump([rot], open(lfa, "w"))
        else:
            print("aviso: no hay un hueco de mar donde quepa el rótulo; se omite (pasa etiquetas=[...] para ponerlo a mano)")
    _p(0.72, "capa base")
    if mejoras:                                   # base sin etiquetas + capa de etiquetas ya dibujada
        _paso("render_tz.py", {**env, "CAPA": "base"}, raw)
    else:
        _paso("render_tz.py", env, raw)

    # 6) escala y composición final
    meta = json.load(open(f"{work}/meta_{slug}.json"))
    reg = region or _region(provincia)
    env.update(TITLE=(titulo or provincia).upper(),
               SUBTITLE=subtitulo or (f"PROVINCIA · REGIÓN {reg}" if reg else "PROVINCIA"))
    if escala:
        env.update(SCALE_X=str(escala[0]), SCALE_Y=str(escala[1]))
    else:                                         # la barra se coloca sola en post_tz: necesita la provincia y los rótulos reservados
        from PIL import Image as _Im, ImageDraw as _ID
        from scipy import ndimage as _ndi
        q = 4
        pm = _Im.new("L", (W_ // q + 1, H_ // q + 1), 0); dd = _ID.Draw(pm)
        for ring in anillos_px:
            dd.polygon([((x - (cx - W_ / 2)) / q, (y - (cy - H_ / 2)) / q) for x, y in ring], fill=255)
        pmk = _ndi.binary_dilation(np.asarray(pm) > 0, iterations=int(round(0.016 * W_ / q)))     # + espesor y sombra de la losa
        np.save(f"{work}/{slug}_prov_mask.npy", pmk)
        env.update(PROV_MASK=f"{work}/{slug}_prov_mask.npy", RESERVAS=f"{work}/{slug}_reservas.json")
    if elaboracion:
        env["ELABORACION"] = elaboracion
        if fuentes is None:
            _lim = "IGN (Instituto Geográfico Nacional, RD)" if limites else "© colaboradores de OpenStreetMap"
            fuentes = [f"Límites: {_lim}  ·  DEM: {_dem_nombre}",
                       "Toponimia: © OpenStreetMap vía OpenFreeMap  ·  Cimas, parajes y aguas: GeoNames"]
        env["FUENTES"] = "|".join(fuentes)
    if titulo_pequeno:
        env["TITLE_SMALL"] = titulo_pequeno
    _p(0.88, "composición final")
    final = f"{work}/{slug}_final.png"
    _paso("post_tz.py", env, raw, final)

    from PIL import Image
    salida = salida or f"mapa_{slug.replace('_tz', '')}_cartel.jpg"
    im_f = Image.open(final).convert("RGB"); nativo = max(im_f.size)
    if lado_mayor and int(lado_mayor) != nativo:
        f_ = int(lado_mayor) / nativo
        im_f = im_f.resize((max(1, round(im_f.width * f_)), max(1, round(im_f.height * f_))), Image.LANCZOS)
        print(f"salida {im_f.width}x{im_f.height} px ({'reducida' if f_ < 1 else 'reescalada'} desde {nativo} px nativos)")
    if salida.lower().endswith(".png"): im_f.save(salida, optimize=False)
    else: im_f.save(salida, quality=int(calidad), subsampling=0)
    _p(1.0, "listo")
    print(f"listo: {salida}  ({time.time() - t0:.0f} s)")
    if mostrar:
        try:
            from IPython.display import display, Image as IImg
            prev = f"{work}/{slug}_prev.jpg"
            im = Image.open(salida); im.thumbnail((1400, 1400)); im.save(prev, quality=88)
            display(IImg(filename=prev))
        except Exception:
            pass
    return salida


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("provincia")
    ap.add_argument("-o", "--salida")
    ap.add_argument("--trabajo", help="carpeta de intermedios (por defecto ./trabajo)")
    ap.add_argument("--region"); ap.add_argument("--subtitulo"); ap.add_argument("--limites"); ap.add_argument("--campo-limites"); ap.add_argument("--titulo")
    a = ap.parse_args()
    generar(a.provincia, a.salida, a.trabajo, a.region, a.subtitulo, mostrar=False,
            limites=dict(archivo=a.limites, campo=a.campo_limites) if a.limites else None, titulo=a.titulo)
