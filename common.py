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


def zona_titulo(titulo, subtitulo, pequeno="REPÚBLICA DOMINICANA", W=None, H=None, margen=0.012):
    """Rectángulo (x0, y0, x1, y1) en px del lienzo que ocupan el rótulo pequeño, el título y el subtítulo que dibuja post_tz.py.

    Reproduce el cálculo de post_tz.py (misma tipografía, mismo interletraje y mismo ajuste de tamaño) para que los rótulos del mapa
    (bahías, cabos, cimas…) se coloquen fuera del título real y no solo fuera de una franja fija. `margen` = holgura en fracción de W.
    """
    from PIL import Image, ImageDraw, ImageFont
    if W is None or H is None: _, _, W, H = view_rect()
    def _mpl(name):
        try:
            import matplotlib; p = os.path.join(matplotlib.get_data_path(), "fonts", "ttf", name)
            return p if os.path.exists(p) else None
        except Exception:
            return None
    ser = [os.environ.get("FUENTE_SERIF", ""), "/usr/share/fonts/truetype/google-fonts/ofl/cardo/Cardo-Regular.ttf", "/usr/share/fonts/truetype/gfs/gfsdidot/GFSDidot.otf",
           "C:/Windows/Fonts/georgia.ttf", "/Library/Fonts/Georgia.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", _mpl("DejaVuSerif.ttf")]
    serb = [os.environ.get("FUENTE_SERIF_NEGRITA", ""), "/usr/share/fonts/truetype/google-fonts/ofl/cardo/Cardo-Bold.ttf", "C:/Windows/Fonts/georgiab.ttf",
            "/Library/Fonts/Georgia Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", _mpl("DejaVuSerif-Bold.ttf")]
    S = next((f for f in ser if f and os.path.exists(f)), None); SB = next((f for f in serb if f and os.path.exists(f)), S)
    fnt = lambda p, s: ImageFont.truetype(p, s) if p else ImageFont.load_default(s)
    d = ImageDraw.Draw(Image.new("L", (8, 8)))
    def ancho(txt, f, tr): return sum(d.textlength(ch, font=f) for ch in txt) + tr * (len(txt) - 1)
    f_p = fnt(S, int(H * 0.0175)); w_p = ancho(pequeno, f_p, W * 0.0055)
    ts = 0.068
    while ts > 0.03:
        f_t = fnt(SB, int(H * ts)); tr = W * 0.026 * ts / 0.068
        if ancho(titulo, f_t, tr) < W * 0.90: break
        ts -= 0.004
    w_t = ancho(titulo, f_t, tr); ty = int(H * (0.075 + (0.068 - ts) * 0.5))
    bajo = ty + max(f_t.getbbox(ch)[3] for ch in titulo)
    f_s = fnt(S, int(H * 0.0155)); w_s = ancho(subtitulo, f_s, W * 0.0042); sy = max(int(H * 0.158), int(bajo + H * 0.014))
    m = margen * W
    x0 = W / 2 - max(w_p, w_t, w_s) / 2 - m; x1 = W / 2 + max(w_p, w_t, w_s) / 2 + m
    return (x0, int(H * 0.042) - m, x1, sy + f_s.size * 1.3 + m)
