"""Parámetros compartidos para el mapa de provincia con ml2drender."""
import json, math, os
AQUI = os.path.dirname(os.path.abspath(__file__))
WORK = os.environ.get("WORK", os.path.join(os.getcwd(), "trabajo"))   # carpeta de datos/intermedios
PALETA = os.environ.get("PALETA", "fria")   # "fria" | "calida"
CALIDA = PALETA == "calida"

MUNI = os.environ.get("MUNI", "barahona")
PROV_GEOJSON = f"{WORK}/data/{MUNI}.geojson"
D = f"{WORK}/data_{MUNI}"
os.makedirs(D, exist_ok=True); os.makedirs(f"{WORK}/data", exist_ok=True)
_cv = os.environ.get("CANVAS")                       # "ANCHOxALTO" en px; si no, bbox + margen
CANVAS = tuple(int(v) for v in _cv.lower().split("x")) if _cv else None
NOSEA = os.environ.get("NOSEA") == "1"               # municipio sin costa: sin raster de mar
ESTILO = os.environ.get("ESTILO", "clasico")         # "clasico" | "tz" (relieve con espesor, estilo cartel)
ZOOM = 12                # zoom MapLibre (teselas de 512 px) de la vista y del relieve
TILE = 512
MARGIN_PX = 90           # margen alrededor del bbox, en px de la vista

def world_px(lon, lat, z=ZOOM):
    s = TILE * 2 ** z
    x = (lon + 180.0) / 360.0 * s
    y = (0.5 - math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) / (2 * math.pi)) * s
    return x, y

def px_world(x, y, z=ZOOM):
    s = TILE * 2 ** z
    lon = x / s * 360.0 - 180.0
    lat = math.degrees(2 * math.atan(math.exp((0.5 - y / s) * 2 * math.pi)) - math.pi / 2)
    return lon, lat

def province():
    g = json.load(open(PROV_GEOJSON))["geometry"]
    return g

def bbox_px():
    g = province()
    rings = g["coordinates"] if g["type"] == "Polygon" else [r for p in g["coordinates"] for r in p]
    pts = [world_px(c[0], c[1]) for ring in rings for c in ring]
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)

def view_rect():
    x0, y0, x1, y1 = bbox_px()
    if CANVAS:
        W, H = CANVAS
        return (x0 + x1) / 2, (y0 + y1) / 2 - float(os.environ.get("CY_SHIFT", "0.02")) * H, W, H
    x0 -= MARGIN_PX; y0 -= MARGIN_PX; x1 += MARGIN_PX; y1 += MARGIN_PX
    W = int(math.ceil(x1 - x0)); H = int(math.ceil(y1 - y0))
    cx = x0 + W / 2; cy = y0 + H / 2
    return cx, cy, W, H


# ---- tamaño aproximado de los rótulos (cursiva Noto Sans del estilo); sirve para reservar sitio y evitar choques ----
TIPOS_ROTULO = {"sea": (68, 0.45), "bay": (48, 0.18), "lake": (36, 0.10), "range": (62, 0.45), "valle": (56, 0.35), "cape": (36, 0.14), "islet": (34, 0.06)}


def texto_rect(texto, size, spacing, ancho_char=0.62):
    """(ancho, alto) en px del texto de varias líneas; conservador (algo mayor que el real)."""
    lineas = str(texto).split("\n")
    return max(len(l) for l in lineas) * (ancho_char + spacing) * size, len(lineas) * 1.3 * size
