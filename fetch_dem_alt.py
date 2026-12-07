"""DEM alternativo alineado a la rejilla z12/512: GEM-15 de Google (15 m), Copernicus GLO-30 (AWS) o un GeoTIFF local (p. ej. ALOS PALSAR RTC 12,5 m).

FUENTE_DEM=gem15            -> GEM-15 de Google (15 m, CC BY 4.0): lee solo las ventanas de las celdas de 1° que cubren la vista
FUENTE_DEM=cop30            -> descarga los COG de 1° de Copernicus GLO-30 (30 m, abierto, sin cuenta)
FUENTE_DEM=/ruta/a/*.tif    -> uno o varios GeoTIFF locales separados por ';' (cualquier CRS; se reproyecta)
"""
import os, sys, math, glob
import numpy as np, httpx
import gem15
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import reproject, Resampling
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *

FUENTE = os.environ.get("FUENTE_DEM", "cop30")
cx, cy, W, H = view_rect()
tx0 = int((cx - W / 2) // TILE) - 1; tx1 = int((cx + W / 2) // TILE) + 1
ty0 = int((cy - H / 2) // TILE) - 1; ty1 = int((cy + H / 2) // TILE) + 1
nx, ny = tx1 - tx0 + 1, ty1 - ty0 + 1
MW, MH = nx * TILE, ny * TILE
R = 6378137.0
world = TILE * 2 ** ZOOM
res = 2 * math.pi * R / world                          # m de Mercator por píxel
x0m = (tx0 * TILE / world - 0.5) * 2 * math.pi * R
y0m = (0.5 - ty0 * TILE / world) * 2 * math.pi * R
dst_tf = from_origin(x0m, y0m, res, res)

def lon_lat(px, py):
    lon = px / world * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * py / world))))
    return lon, lat

archivos = []
if FUENTE == "gem15":
    lon0, lat1 = lon_lat(tx0 * TILE, ty0 * TILE)                 # esquina NO
    lon1, lat0 = lon_lat((tx1 + 1) * TILE, (ty1 + 1) * TILE)     # esquina SE
    archivos = gem15.fuentes((lon0, lat0, lon1, lat1)); print("DEM: GEM-15 (Google) ·", ", ".join(u.split("/gem-15/")[1] for u in archivos))
elif FUENTE == "cop30":
    lon0, lat1 = lon_lat(tx0 * TILE, ty0 * TILE)                 # esquina NO
    lon1, lat0 = lon_lat((tx1 + 1) * TILE, (ty1 + 1) * TILE)     # esquina SE
    cache = f"{D}/cop30"; os.makedirs(cache, exist_ok=True)
    for la in range(math.floor(lat0), math.floor(lat1) + 1):
        for lo in range(math.floor(lon0), math.floor(lon1) + 1):
            n = f"Copernicus_DSM_COG_10_{'N' if la >= 0 else 'S'}{abs(la):02d}_00_{'E' if lo >= 0 else 'W'}{abs(lo):03d}_00_DEM"
            f = f"{cache}/{n}.tif"
            if not os.path.exists(f):
                url = f"https://copernicus-dem-30m.s3.amazonaws.com/{n}/{n}.tif"
                r = httpx.get(url, timeout=300, follow_redirects=True)
                if r.status_code == 404:
                    print("sin datos (océano):", n); continue
                r.raise_for_status(); open(f, "wb").write(r.content); print("descargado", n, len(r.content) // 1_000_000, "MB")
            archivos.append(f)
else:
    for pat in FUENTE.split(";"):
        archivos += glob.glob(pat.strip())
if not archivos:
    raise SystemExit("no hay archivos DEM para esta vista")

dem = np.full((MH, MW), np.nan, np.float32)
for f in archivos:
    with (gem15.abrir(f, D) if FUENTE == "gem15" else rasterio.open(f)) as src:
        tmp = np.full((MH, MW), np.nan, np.float32)
        reproject(rasterio.band(src, 1), tmp, dst_transform=dst_tf, dst_crs="EPSG:3857",
                  resampling=(Resampling.average if FUENTE == "gem15" else Resampling.cubic), src_nodata=(np.nan if src.nodata is None else src.nodata), dst_nodata=np.nan)
        m = np.isnan(dem) & ~np.isnan(tmp); dem[m] = tmp[m]
        print(os.path.basename(f), "res nativa ~%.1f m" % (abs(src.res[0]) * (111320 if src.crs.is_geographic else 1)))
dem = np.nan_to_num(dem, nan=0.0)                       # océano / vacíos = 0 (la costa real viene de OSM)
np.save(f"{D}/dem.npy", dem)
open(f"{D}/dem_origin.txt", "w").write(f"{tx0} {ty0} {tx1} {ty1}\n")
open(f"{D}/dem_fuente.txt", "w").write(FUENTE)
print("mosaico", dem.shape, "min/max", dem.min(), dem.max())
