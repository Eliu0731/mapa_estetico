"""Máscara de mar exacta a partir de los polígonos de océano de OSM (teselas vectoriales OpenFreeMap), alineada al mosaico DEM."""
import os, asyncio, sys
import numpy as np, httpx
import mapbox_vector_tile as mvt
from PIL import Image, ImageDraw
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *

tx0, ty0, tx1, ty1 = map(int, open(f"{D}/dem_origin.txt").read().split())
NX, NY = tx1 - tx0 + 1, ty1 - ty0 + 1
H, W = NY * TILE, NX * TILE
URL = "https://tiles.openfreemap.org/planet/20261115_080022_pt/{z}/{x}/{y}.pbf"
Z = 12            # tesela vectorial z12 == tesela de relieve (512 px)
SS = 4            # supermuestreo
mask = Image.new("L", (W * SS // 2, H * SS // 2), 0)   # mitad de resolución x SS/… (ver escala abajo)
# trabajamos a la resolución 1 px = 1 px del mosaico x SS/2 para no gastar memoria
S = SS / 2
mask = Image.new("L", (int(W * S), int(H * S)), 0)

def rings_of(geom):
    t = geom["type"]
    polys = geom["coordinates"] if t == "MultiPolygon" else ([geom["coordinates"]] if t == "Polygon" else [])
    return polys

async def main():
    sem = asyncio.Semaphore(10)
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as c:
        async def get(tx, ty):
            async with sem:
                for k in range(4):
                    try:
                        r = await c.get(URL.format(z=Z, x=tx, y=ty))
                        if r.status_code == 404:
                            return tx, ty, None
                        r.raise_for_status()
                        return tx, ty, r.content
                    except Exception:
                        await asyncio.sleep(1 + k)
                raise RuntimeError((tx, ty))
        res = await asyncio.gather(*[get(x, y) for x in range(tx0, tx1 + 1) for y in range(ty0, ty1 + 1)])
    d = ImageDraw.Draw(mask)
    n = 0
    for tx, ty, data in res:
        if not data:
            continue
        dec = mvt.decode(data, default_options={"y_coord_down": True})
        layer = dec.get("water")
        if not layer:
            continue
        ext = layer.get("extent", 4096)
        ox = (tx - tx0) * TILE * S; oy = (ty - ty0) * TILE * S
        k = TILE * S / ext
        for f in layer["features"]:
            if f["properties"].get("class") != "ocean":
                continue
            for poly in rings_of(f["geometry"]):
                for i, ring in enumerate(poly):
                    pts = [(ox + x * k, oy + y * k) for x, y in ring]
                    if len(pts) >= 3:
                        d.polygon(pts, fill=255 if i == 0 else 0)
                n += 1
    sea = np.asarray(mask.resize((W, H), Image.LANCZOS), np.float32) / 255.0
    np.save(f"{D}/sea_mask.npy", sea.astype(np.float16))
    print("polígonos de océano:", n, "| mar: %.1f%% del mosaico" % (100 * (sea > 0.5).mean()))

asyncio.run(main())
