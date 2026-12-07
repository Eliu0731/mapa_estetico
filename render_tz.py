"""Mapa estilo cartel (losa con espesor, relieve dramático) de un municipio, dibujado con ml2drender."""
import os, asyncio, json, math, sys, time
import httpx
from ml2drender import Renderer, View, encode_png
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *

MEJORAS = os.environ.get("MEJORAS") == "1"
CAPA = os.environ.get("CAPA", "todo")      # todo | base (sin etiquetas ni puntos) | etiquetas (solo etiquetas/puntos, fondo transparente)
OUT = sys.argv[1] if len(sys.argv) > 1 else f"{WORK}/map_raw.png"

PAPER = "#e9dfca"
INK = "#1d1812"
HALO = "rgba(240,232,208,0.80)"
BOLD, REG, ITA = ["Noto Sans Bold"], ["Noto Sans Regular"], ["Noto Sans Italic"]
NAME = ["coalesce", ["get", "name:es"], ["get", "name"]]

cx, cy, W, H = view_rect()
lon, lat = px_world(cx, cy)
m_per_px = 40075016.686 / (TILE * 2 ** ZOOM) * math.cos(math.radians(lat))
json.dump({"W": W, "H": H, "m_per_px": m_per_px, "lat": lat}, open(f"{WORK}/meta_{MUNI}.json", "w"))

g = province()
rings = g["coordinates"] if g["type"] == "Polygon" else [r for p in g["coordinates"] for r in p]
outer = [[-74.5, 16.5], [-67.5, 16.5], [-67.5, 21.0], [-74.5, 21.0], [-74.5, 16.5]]
mask_feat = {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [outer] + rings}}
EXCL = ["Loma de Castañuelas", "San Fernando"] if MUNI.startswith("montecristi") else []
within_prov = ["all", ["within", g], ["!", ["in", ["get", "name"], ["literal", EXCL]]]] if EXCL else ["within", g]

def at(fx, fy):
    return list(px_world(cx - W / 2 + fx * W, cy - H / 2 + fy * H))
def legacy_at(fx, fy):
    """Fracción de la vista antigua (bbox + margen), para reutilizar posiciones ya verificadas."""
    x0, y0, x1, y1 = bbox_px()
    x0 -= MARGIN_PX; y0 -= MARGIN_PX; x1 += MARGIN_PX; y1 += MARGIN_PX
    return list(px_world(x0 + fx * (x1 - x0), y0 + fy * (y1 - y0)))

def feat(t, coord, **props):
    return {"type": "Feature", "properties": dict(t=t, **props), "geometry": {"type": "Point", "coordinates": coord}}

if MUNI.startswith("barahona"):
    extras = {"type": "FeatureCollection", "features": [
        feat("Mar Caribe", legacy_at(0.82, 0.80), k="sea", rot=0),
        feat("Bahía\nde Neiba", legacy_at(0.885, 0.425), k="bay", rot=0),
        feat("Laguna de\nCabral", legacy_at(0.385, 0.352), k="lake", rot=0),
        feat("Sierra de Bahoruco", legacy_at(0.405, 0.735), k="range", rot=26),
        feat("Sierra Martín García", legacy_at(0.805, 0.275), k="range", rot=41),
    ]}
elif MUNI.startswith("montecristi"):
    extras = {"type": "FeatureCollection", "features": [
        feat("Océano Atlántico", at(0.80, 0.215), k="sea", rot=0),
        feat("Bahía de\nManzanillo", at(0.125, 0.42), k="bay", rot=0),
        feat("Cayos Siete\nHermanos", at(0.115, 0.27), k="bay", rot=0),
        feat("Cordillera Septentrional", at(0.575, 0.338), k="range", rot=16),
    ]}
elif MUNI.startswith("jarabacoa"):
    extras = {"type": "FeatureCollection", "features": [feat("CORDILLERA CENTRAL", at(0.505, 0.712), k="range", rot=-3)]}
else:
    extras = {"type": "FeatureCollection", "features": []}
for _lf in (f"{WORK}/data/{MUNI}_labels_auto.json", f"{WORK}/data/{MUNI}_labels_extra.json", f"{WORK}/data/{MUNI}_labels.json"):   # automáticas y manuales: [[texto, fx, fy, tipo, rot], ...]
    if os.path.exists(_lf):
        for _it in json.load(open(_lf)):
            t_, fx_, fy_, k_, rot_ = _it[:5]
            _opt = _it[5] if len(_it) > 5 else {}
            extras["features"].append(feat(t_, (_opt["ll"] if "ll" in _opt else at(fx_, fy_)), k=k_, rot=rot_, anc=_opt.get("anchor", "left"), **({"sz": _opt["size"]} if "size" in _opt else {})))

# rectángulos (px del lienzo) que ocupan los rótulos grandes: los usa post_tz para no poner la escala encima
_res = []
for _f in extras["features"]:
    _p = _f["properties"]; _k = _p.get("k")
    if _k not in TIPOS_ROTULO: continue
    _sz, _sp = TIPOS_ROTULO[_k]; _sz = _p.get("sz", _sz)
    _w, _h = texto_rect(_p["t"], _sz, _sp)
    _x, _y = world_px(*_f["geometry"]["coordinates"]); _x -= cx - W / 2; _y -= cy - H / 2
    _th = math.radians(_p.get("rot", 0) or 0)
    _bw = abs(_w * math.cos(_th)) + abs(_h * math.sin(_th)); _bh = abs(_w * math.sin(_th)) + abs(_h * math.cos(_th))
    _res.append([_x - _bw / 2, _y - _bh / 2, _x + _bw / 2, _y + _bh / 2])
json.dump(_res, open(f"{WORK}/{MUNI}_reservas.json", "w"))

def tiles(name):
    return {"type": "raster", "tiles": [f"local://{name}/{{z}}/{{x}}/{{y}}.png"], "tileSize": 512, "minzoom": ZOOM, "maxzoom": ZOOM}

def lbl(id_, flt, font, size, anchor="left", off=(0.7, 0), upper=False, spacing=0.0, color=INK, halo=3.0, extra=None):
    if CAPA == "etiquetas" and MEJORAS:
        halo = halo * 0.55                          # halo fino (tapa los puntos bajo el texto); el halo adaptativo lo completa post_tz
    layout = {"text-field": (["upcase", NAME] if upper else NAME), "text-font": font, "text-size": size,
              "text-anchor": anchor, "text-offset": list(off), "text-max-width": 8, "text-letter-spacing": spacing}
    if extra: layout.update(extra)
    return {"id": id_, "type": "symbol", "source": "omt", "source-layer": "place", "filter": ["all", flt, within_prov],
            "layout": layout, "paint": {"text-color": color, "text-halo-color": HALO, "text-halo-width": halo}}

CLS = lambda *c: ["in", ["get", "class"], ["literal", list(c)]]

style = {
    "version": 8,
    "glyphs": "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
    "sources": {
        "relief": tiles("relief"),
        "shadow": tiles("shadow"),
        "omt": {"type": "vector", "tiles": ["https://tiles.openfreemap.org/planet/20261115_080022_pt/{z}/{x}/{y}.pbf"], "minzoom": 0, "maxzoom": 14},
        "mask": {"type": "geojson", "data": mask_feat},
        **({} if NOSEA else {"sea": tiles("sea")}),
        **({"ctx": tiles("ctx")} if MEJORAS else {}),
        "extras": {"type": "geojson", "data": extras},
    },
    "layers": [
        {"id": "bg", "type": "background", "paint": {"background-color": PAPER}},
        {"id": "relief", "type": "raster", "source": "relief", "paint": {"raster-resampling": "linear"}},
        {"id": "lakes", "type": "fill", "source": "omt", "source-layer": "water", "filter": ["!=", ["get", "class"], "ocean"],
         "paint": {"fill-color": "#8fa7cd", "fill-opacity": 0.97}},
        {"id": "lakes-edge", "type": "line", "source": "omt", "source-layer": "water", "filter": ["!=", ["get", "class"], "ocean"],
         "paint": {"line-color": "#657fae", "line-width": 1.8, "line-opacity": 0.8}},
        {"id": "rivers", "type": "line", "source": "omt", "source-layer": "waterway",
         "filter": CLS("river", "stream", "canal"),
         "layout": {"line-cap": "round", "line-join": "round"},
         "paint": {"line-color": "#7d98c8", "line-opacity": 0.95,
                   "line-width": ["match", ["get", "class"], "river", 4.5, 2.2]}},
        {"id": "road-minor", "type": "line", "source": "omt", "source-layer": "transportation",
         "filter": CLS("minor", "track", "service"),
         "layout": {"line-cap": "round", "line-join": "round"},
         "paint": {"line-color": "#f2e8b8", "line-opacity": 0.45, "line-width": 1.6}},
        {"id": "road-casing", "type": "line", "source": "omt", "source-layer": "transportation",
         "filter": CLS("motorway", "trunk", "primary", "secondary", "tertiary"),
         "layout": {"line-cap": "round", "line-join": "round"},
         "paint": {"line-color": "#3a2f1a", "line-opacity": 0.35,
                   "line-width": ["match", ["get", "class"], ["motorway", "trunk", "primary"], 8.0, "secondary", 6.6, 5.4]}},
        {"id": "road", "type": "line", "source": "omt", "source-layer": "transportation",
         "filter": CLS("motorway", "trunk", "primary", "secondary", "tertiary"),
         "layout": {"line-cap": "round", "line-join": "round"},
         "paint": {"line-color": "#f6efc2",
                   "line-width": ["match", ["get", "class"], ["motorway", "trunk", "primary"], 4.6, "secondary", 3.6, 2.8]}},
        {"id": "outside", "type": "fill", "source": "mask", "paint": {"fill-color": PAPER, "fill-antialias": True}},
        *([{"id": "ctx", "type": "raster", "source": "ctx", "paint": {"raster-resampling": "linear"}}] if MEJORAS else []),
        *([] if NOSEA else [{"id": "sea", "type": "raster", "source": "sea", "paint": {"raster-resampling": "linear"}}]),
        {"id": "shadow", "type": "raster", "source": "shadow"},
        # puntos (negro con aro claro)
        {"id": "dot-city", "type": "circle", "source": "omt", "source-layer": "place",
         "filter": ["all", CLS("city", "town"), within_prov],
         "paint": {"circle-radius": 9, "circle-color": "#14110d", "circle-stroke-color": "#f4ecd2", "circle-stroke-width": 3}},
        {"id": "dot-village", "type": "circle", "source": "omt", "source-layer": "place",
         "filter": ["all", CLS("village", "hamlet"), within_prov],
         "paint": {"circle-radius": 5, "circle-color": "#14110d", "circle-stroke-color": "#f4ecd2", "circle-stroke-width": 1.8}},
        {"id": "peak-dot", "type": "circle", "source": "omt", "source-layer": "mountain_peak",
         "filter": ["all", ["has", "name"], within_prov],
         "paint": {"circle-radius": 6, "circle-color": "#14110d", "circle-stroke-color": "#f4ecd2", "circle-stroke-width": 2.4}},
        # etiquetas
        {"id": "lbl-river", "type": "symbol", "source": "omt", "source-layer": "waterway",
         "filter": ["all", CLS("river"), ["has", "name"]],
         "layout": {"symbol-placement": "line", "text-field": NAME, "text-font": ITA, "text-size": 34, "text-letter-spacing": 0.12, "symbol-spacing": 700},
         "paint": {"text-color": "#2f4c86", "text-halo-color": "rgba(236,238,236,0.75)", "text-halo-width": 3}},
        {"id": "lbl-water", "type": "symbol", "source": "omt", "source-layer": "water_name", "filter": within_prov,
         "layout": {"text-field": NAME, "text-font": ITA, "text-size": 36, "text-letter-spacing": 0.1, "text-max-width": 7},
         "paint": {"text-color": "#27427a", "text-halo-color": "rgba(236,238,236,0.7)", "text-halo-width": 3}},
        {"id": "lbl-peak", "type": "symbol", "source": "omt", "source-layer": "mountain_peak",
         "filter": ["all", ["has", "name"], within_prov],
         "layout": {"text-field": ["concat", NAME, "\n", ["to-string", ["get", "ele"]]], "text-font": ["Noto Sans Bold"],
                    "text-size": 34, "text-anchor": "left", "text-offset": [0.8, 0], "text-max-width": 9},
         "paint": {"text-color": INK, "text-halo-color": HALO, "text-halo-width": 3}},
        {"id": "range", "type": "symbol", "source": "extras", "filter": ["==", ["get", "k"], "range"],
         "layout": {"text-field": ["get", "t"], "text-font": ITA, "text-size": 62, "text-letter-spacing": 0.45, "text-allow-overlap": True, "text-max-width": 40,
                    "text-rotate": ["get", "rot"], "text-rotation-alignment": "map"},
         "paint": {"text-color": "#f4edd4", "text-halo-color": "rgba(25,45,18,0.45)", "text-halo-width": 3.5}},
        {"id": "sea-lbl", "type": "symbol", "source": "extras", "filter": ["==", ["get", "k"], "sea"],
         "layout": {"text-field": ["get", "t"], "text-font": ITA, "text-size": ["coalesce", ["get", "sz"], 68], "text-letter-spacing": 0.45, "text-allow-overlap": True, "text-max-width": 40},
         "paint": {"text-color": "#34567c"}},
        {"id": "bay-lbl", "type": "symbol", "source": "extras", "filter": ["==", ["get", "k"], "bay"],
         "layout": {"text-field": ["get", "t"], "text-font": ITA, "text-size": ["coalesce", ["get", "sz"], 48], "text-letter-spacing": 0.18, "text-allow-overlap": True, "text-max-width": 14},
         "paint": {"text-color": "#34567c"}},
        {"id": "lake-lbl", "type": "symbol", "source": "extras", "filter": ["==", ["get", "k"], "lake"],
         "layout": {"text-field": ["get", "t"], "text-font": ITA, "text-size": 36, "text-letter-spacing": 0.1, "text-allow-overlap": True},
         "paint": {"text-color": "#27427a", "text-halo-color": "rgba(236,238,236,0.7)", "text-halo-width": 3}},
        # lagunas, lagos y presas con nombre (GeoNames) sobre/junto al polígono de agua
        *[{"id": f"x-agua-{a}", "type": "symbol", "source": "extras", "filter": ["all", ["==", ["get", "k"], "xagua"], ["==", ["get", "anc"], a]],
           "layout": {"text-field": ["get", "t"], "text-font": ITA, "text-size": ["coalesce", ["get", "sz"], 34], "text-letter-spacing": 0.1, "text-anchor": a,
                      "text-offset": off, "text-max-width": 18, "text-allow-overlap": True},
           "paint": {"text-color": "#27427a", "text-halo-color": "rgba(236,238,236,0.75)", "text-halo-width": 3}}
          for a, off in (("center", [0, 0]), ("left", [0.3, 0]), ("right", [-0.3, 0]), ("top", [0, 0.3]), ("bottom", [0, -0.3]))],
        *[{"id": f"{k}-{a}", "type": "symbol", "source": "extras",
           "filter": ["all", ["==", ["get", "k"], k], ["==", ["get", "anc"], a]],
           "layout": {"text-field": ["get", "t"], "text-font": ITA, "text-size": (34 if k == "islet" else 36),
                      "text-letter-spacing": (0.06 if k == "islet" else 0.14), "text-allow-overlap": True,
                      "text-anchor": a, "text-offset": off, "text-max-width": 18, "text-rotate": ["get", "rot"]},
           "paint": {"text-color": "#2c4b79", "text-halo-color": "rgba(236,240,240,0.75)", "text-halo-width": 2.6}}
          for k in ("cape", "islet")
          for a, off in (("center", [0, 0]), ("left", [1.0, 0]), ("right", [-1.0, 0]), ("top", [0, 1.3]), ("bottom", [0, -1.3]),
                         ("top-left", [0.4, 1.1]), ("top-right", [-0.4, 1.1]), ("bottom-left", [0.4, -1.1]), ("bottom-right", [-0.4, -1.1]))],
        # cimas y parajes añadidos (lon/lat), con punto
        {"id": "x-peak-dot", "type": "circle", "source": "extras", "filter": ["==", ["get", "k"], "xpeak"],
         "paint": {"circle-radius": 6, "circle-color": "#14110d", "circle-stroke-color": "#f4ecd2", "circle-stroke-width": 2.4}},
        {"id": "x-vill-dot", "type": "circle", "source": "extras", "filter": ["==", ["get", "k"], "xvill"],
         "paint": {"circle-radius": 5, "circle-color": "#14110d", "circle-stroke-color": "#f4ecd2", "circle-stroke-width": 1.8}},
        *[{"id": f"x-peak-lbl-{a}", "type": "symbol", "source": "extras", "filter": ["all", ["==", ["get", "k"], "xpeak"], ["==", ["get", "anc"], a]],
           "layout": {"text-field": ["get", "t"], "text-font": BOLD, "text-size": 34, "text-anchor": a, "text-offset": off, "text-max-width": 12, "text-allow-overlap": True},
           "paint": {"text-color": INK, "text-halo-color": HALO, "text-halo-width": 3}}
          for a, off in (("left", [0.8, 0]), ("right", [-0.8, 0]), ("top", [0, 0.9]), ("bottom", [0, -0.9]))],
        *[{"id": f"x-vill-lbl-{a}", "type": "symbol", "source": "extras", "filter": ["all", ["==", ["get", "k"], "xvill"], ["==", ["get", "anc"], a]],
           "layout": {"text-field": ["get", "t"], "text-font": REG, "text-size": 28, "text-anchor": a, "text-offset": off, "text-max-width": 8, "text-allow-overlap": True},
           "paint": {"text-color": INK, "text-halo-color": HALO, "text-halo-width": 2.6}}
          for a, off in (("left", [0.7, 0]), ("right", [-0.7, 0]), ("top", [0, 0.8]), ("bottom", [0, -0.8]))],
        {"id": "valle-lbl", "type": "symbol", "source": "extras", "filter": ["==", ["get", "k"], "valle"],
         "layout": {"text-field": ["get", "t"], "text-font": ITA, "text-size": 56, "text-letter-spacing": 0.35, "text-allow-overlap": True, "text-max-width": 30,
                    "text-rotate": ["get", "rot"], "text-rotation-alignment": "map"},
         "paint": {"text-color": "#5b4722", "text-halo-color": "rgba(240,232,208,0.55)", "text-halo-width": 3}},
        lbl("lbl-village", CLS("village", "hamlet"), REG, 28, halo=2.6),
        lbl("lbl-town", ["==", ["get", "class"], "town"], BOLD, 44, upper=True, spacing=0.06, halo=3.2),
        lbl("lbl-city", ["==", ["get", "class"], "city"], BOLD, 62, upper=True, spacing=0.09, halo=3.6),
    ],
}

_SYM = ("symbol", "circle")
_EN_BASE = ("range", "valle-lbl", "sea-lbl", "bay-lbl") + tuple(f"{k}-{a}" for k in ("cape", "islet") for a in ("center", "left", "right", "top", "bottom", "top-left", "top-right", "bottom-left", "bottom-right"))           # rótulos grandes claros/azules: van en la base (llevan su propio halo)
if CAPA == "base":
    style["layers"] = [l for l in style["layers"] if l["type"] not in _SYM or l["id"] in _EN_BASE]
elif CAPA == "etiquetas":
    style["layers"] = [l for l in style["layers"] if l["type"] in _SYM and l["id"] not in _EN_BASE]
    if MEJORAS:                                     # sin halo propio: lo resuelve el halo adaptativo
        for l in style["layers"]:
            if l["id"] in ("lbl-river", "lbl-water", "lbl-peak", "lake-lbl") or l["id"].startswith(("x-peak-lbl", "x-vill-lbl", "x-agua")):
                l["paint"]["text-halo-width"] = 0

async def main():
    t0 = time.time()
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as c:
        async def load(url: str):
            if url.startswith("local://"):
                try:
                    return open(f"{D}/" + url[len("local://"):], "rb").read()
                except FileNotFoundError:
                    return None
            for k in range(4):
                try:
                    r = await c.get(url)
                    if r.status_code == 404:
                        return None
                    r.raise_for_status()
                    return r.content
                except Exception:
                    if k == 3:
                        raise
                    await asyncio.sleep(1 + k)
        r = Renderer(style, load=load)
        view = View(center=(lon, lat), zoom=ZOOM, width=W, height=H, pixel_ratio=1.0, margin=60)
        rgba = await r.render_view(view)
        w, h = view.pixels
        open(OUT, "wb").write(encode_png(rgba, w, h))
        print("listo", w, h, f"{time.time()-t0:.1f}s ->", OUT)

asyncio.run(main())
