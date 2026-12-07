"""Mar con bandas de profundidad suaves (batimetría Terrarium z10) + halo costero claro -> teselas 'sea' 512 px (z12)."""
import io, os, sys
import numpy as np, httpx
from PIL import Image
from scipy import ndimage as ndi
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *

dem = np.load(f"{D}/dem.npy").astype(np.float32)
tx0, ty0, tx1, ty1 = map(int, open(f"{D}/dem_origin.txt").read().split())
H, W = dem.shape
ox, oy = tx0 * TILE, ty0 * TILE

# ---- 1) batimetría gruesa (z10, 256 px): 1 px terrarium z10 = 8 px del mosaico ----
ZB, F = 10, 8
X0, Y0 = ox / F, oy / F
X1, Y1 = X0 + W / F, Y0 + H / F
txs = range(int(X0 // 256), int((X1 - 1) // 256) + 1)
tys = range(int(Y0 // 256), int((Y1 - 1) // 256) + 1)
mos = np.zeros((len(tys) * 256, len(txs) * 256), np.float32)
with httpx.Client(timeout=60, follow_redirects=True) as c:
    for i, x in enumerate(txs):
        for j, y in enumerate(tys):
            r = c.get(f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{ZB}/{x}/{y}.png")
            r.raise_for_status()
            a = np.asarray(Image.open(io.BytesIO(r.content)).convert("RGB"), np.float32)
            mos[j*256:(j+1)*256, i*256:(i+1)*256] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
bx = int(round(X0 - txs[0] * 256)); by = int(round(Y0 - tys[0] * 256))
crop = mos[by:by + H // F, bx:bx + W // F]
print("batimetría z10:", crop.shape, "min", crop.min())
elev_b = ndi.zoom(crop, F, order=3, mode="nearest")           # bicúbico: suaviza los pasos de 450 m
del mos, crop
elev_b = ndi.gaussian_filter(elev_b, 10)
depth = np.clip(-elev_b, 0, None, out=elev_b); del elev_b

# ---- 2) máscara de mar: mayor componente conexa de dem <= 0.5 (excluye el Lago Enriquillo) ----
if os.path.exists(f"{D}/sea_mask.npy"):
    sea = np.load(f"{D}/sea_mask.npy") > 0.5                                # costa exacta de OSM
else:
    lab, n = ndi.label(dem <= 0.5)
    sizes = ndi.sum(np.ones_like(dem), lab, range(1, n + 1))
    sea = lab == (1 + int(np.argmax(sizes)))
print("mar: %.1f%% del mosaico" % (100 * sea.mean()))
del dem

# ---- 3) color por profundidad con bandas suaves (por franjas de 2 teselas: memoria acotada) ----
xs = np.array([0, 8, 25, 60, 140, 330, 760, 1600, 3000], np.float32)
cols_fria = np.array([(216, 236, 240), (206, 231, 239), (195, 226, 237), (184, 219, 234), (173, 211, 231),
                 (162, 203, 227), (152, 195, 222), (144, 188, 218), (137, 181, 213)], np.float32)
cols_calida = np.array([(226, 240, 233), (214, 236, 232), (201, 230, 228), (188, 223, 224), (176, 215, 220),
                 (164, 207, 216), (154, 199, 211), (146, 192, 206), (138, 185, 201)], np.float32)
cols = cols_calida if CALIDA else cols_fria
luz_c = np.array([248, 246, 232] if CALIDA else [240, 248, 247], np.float32)
MARG = 256                                   # el halo (exp(-d/55)) es ~0 a 256 px
BAND = 2 * TILE
os.makedirs(f"{D}/sea/{ZOOM}", exist_ok=True)
for tx in range(tx0, tx1 + 1):
    os.makedirs(f"{D}/sea/{ZOOM}/{tx}", exist_ok=True)
prev = np.zeros((H // 4, W // 4, 4), np.uint8)
for r0 in range(0, H, BAND):
    r1 = min(H, r0 + BAND); a0 = max(0, r0 - MARG); a1 = min(H, r1 + MARG)
    sb = sea[a0:a1]; d = depth[a0:a1]
    t = np.interp(d, xs, np.arange(len(xs)))
    fl = np.floor(t); fr = t - fl
    sm = np.clip((fr - 0.50) / 0.20, 0, 1); sm = sm * sm * (3 - 2 * sm)     # escalón suave -> manchas de profundidad
    tq = fl + sm
    rgb = np.stack([np.interp(tq, np.arange(len(xs)), cols[:, k]) for k in range(3)], -1).astype(np.float32)
    dist = ndi.distance_transform_edt(sb).astype(np.float32)
    # halo costero claro (aguas someras)
    halo = np.exp(-dist / 55.0) * 0.55 + np.exp(-dist / 12.0) * 0.30
    rgb = rgb + (luz_c - rgb) * halo[..., None]
    # luz suave: más claro hacia el NO
    yy = (np.arange(a0, a1, dtype=np.float32) / max(H - 1, 1))[:, None]; xx = np.linspace(0, 1, W, dtype=np.float32)[None, :]
    rgb = np.clip(rgb * (1.035 - 0.07 * (0.6 * xx + 0.4 * yy))[..., None], 0, 255)
    alpha = ndi.gaussian_filter(sb.astype(np.float32), 1.3)
    o = np.dstack([rgb, alpha * 255]).astype(np.uint8)[r0 - a0: r1 - a0]
    for tx in range(tx0, tx1 + 1):
        x = (tx - tx0) * TILE
        for k in range((r1 - r0 + TILE - 1) // TILE):
            ty = ty0 + (r0 // TILE) + k
            Image.fromarray(o[k * TILE:(k + 1) * TILE, x:x + TILE], "RGBA").save(f"{D}/sea/{ZOOM}/{tx}/{ty}.png")
    p = np.asarray(Image.fromarray(o, "RGBA").resize((W // 4, (r1 - r0) // 4), Image.LANCZOS))
    prev[r0 // 4: r0 // 4 + p.shape[0]] = p
    del t, fl, fr, sm, tq, rgb, dist, halo, alpha, o, sb, d
Image.fromarray(prev, "RGBA").save(f"{D}/sea_preview.png")
print("mar listo")
