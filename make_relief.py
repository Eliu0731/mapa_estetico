"""Sombreado multidireccional + tinte hipsométrico -> teselas PNG 512 px (z12) con alfa = máscara de la provincia."""
import os, sys, math, gc
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *

SUAVE = os.environ.get("SUAVE") == "1"
MEJORAS = os.environ.get("MEJORAS") == "1"   # texture shading + relieve de contexto gris-azulado        # ajustes del artículo "menos Blender-y"
import estilos_relieve
EST = estilos_relieve.parametros(os.environ.get("ESTILO_REL", "")) if os.environ.get("ESTILO") == "tz" else None   # None = estilo por defecto (pergamino verde)
if EST: print("estilo de relieve:", os.environ.get("ESTILO_REL"))
dem = np.load(f"{D}/dem.npy").astype(np.float32)
tx0, ty0, tx1, ty1 = map(int, open(f"{D}/dem_origin.txt").read().split())
H, W = dem.shape
# origen del mosaico en px de mundo (z12, 512): tx0*512, ty0*512; el mosaico tiene la misma resolución (1 px = 1 px)
ox, oy = tx0 * TILE, ty0 * TILE
print("mosaico", W, H)

# tamaño de pixel en metros (aprox. en el centro de la provincia)
lat_c = px_world(ox + W / 2, oy + H / 2)[1]
pix_m = 40075016.686 / (TILE * 2 ** ZOOM) * math.cos(math.radians(lat_c))
print("m/px", pix_m)

z_s = ndi.gaussian_filter(dem, 1.4)             # suaviza el ruido de la cuadrícula SRTM
if SUAVE:
    # "resolution bumping" (T. Patterson): 80 % DEM generalizado + 20 % del original
    z_s = 0.8 * ndi.gaussian_filter(dem, 4.5) + 0.2 * z_s
z_b = ndi.gaussian_filter(dem, 7.0)
_gy, _gx = np.gradient(ndi.gaussian_filter(dem, 3.0), pix_m)
_sl = np.degrees(np.arctan(np.hypot(_gx, _gy)))
w = np.clip(1 - _sl / 3.0, 0, 1) ** 1.5          # en llanos usa más suavizado (quita el ruido)
z = z_s * (1 - w) + z_b * w
del z_s, z_b, _gy, _gx, _sl, w; gc.collect()
ex = float(os.environ.get('EX', 0)) or ((2.0 if SUAVE else 3.4) if ESTILO == 'tz' else 2.6)               # exageración vertical
if EST: ex *= EST['ex']
gy, gx = np.gradient(z * ex, pix_m)
slope = np.arctan(np.hypot(gx, gy))
aspect = np.arctan2(-gx, gy)                      # 0 = norte, hacia donde baja la pendiente
del gx, gy; gc.collect()

def shade(az_deg, alt_deg):
    az = math.radians(az_deg); alt = math.radians(alt_deg)
    return np.clip(math.sin(alt) * np.cos(slope) + math.cos(alt) * np.sin(slope) * np.cos(az - aspect), 0, 1)

# luz principal NO (315°) + relleno suave por N y O (estilo Tanaka/Imhof)
hs = 0.55 * shade(315, 38) + 0.25 * shade(350, 45) + 0.20 * shade(270, 40)
hs = (hs - 0.5) * (EST['hs'] if EST else ((1.30 if SUAVE else 1.95) if ESTILO == 'tz' else 1.55)) + 0.5
del slope, aspect; gc.collect()

# --- luz híbrida: sombreado de Blender (Cycles) mezclado con el sombreado numérico ---
if os.environ.get("LUZ_BLENDER") == "1":
    import json, subprocess, shutil
    _zb = z.copy(); _zb[_zb < 0] = 0
    np.save(f"{D}/luz_z.npy", (_zb * ex).astype(np.float32)); del _zb
    _paso = max(1, math.ceil(math.sqrt(W * H / 3.3e6))); _ancho = W // 2
    json.dump(dict(z=f"{D}/luz_z.npy", paso=_paso, pix_m=pix_m, salida=f"{D}/luz.png", ancho=_ancho, muestras=int(os.environ.get("LUZ_MUESTRAS", 24)),
                   sol=3.0, ambiente=0.55, azimut=315, elevacion=38, angulo=5), open(f"{D}/luz.json", "w"))
    _bl = os.environ.get("BLENDER") or shutil.which("blender")
    _cmd = [_bl, "-b", "--python", os.path.join(os.path.dirname(os.path.abspath(__file__)), "render_luz.py"), "--", f"{D}/luz.json"] if _bl else \
           [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "render_luz.py"), f"{D}/luz.json"]
    _r = subprocess.run(_cmd, capture_output=True, text=True) if not (os.environ.get("LUZ_REUSAR") == "1" and os.path.exists(f"{D}/luz.png")) else subprocess.CompletedProcess(_cmd, 0, "", "")
    if _r.returncode or not os.path.exists(f"{D}/luz.png"): print(_r.stdout[-1500:], _r.stderr[-2500:]); raise SystemExit("falló render_luz.py")
    _L = np.asarray(Image.open(f"{D}/luz.png")).astype(np.float32); _L = _L / (65535.0 if _L.max() > 255 else 255.0)
    _L = ndi.zoom(_L, (H / _L.shape[0], W / _L.shape[1]), order=1)[:H, :W]
    _plano = np.abs(np.gradient(ndi.gaussian_filter(z, 3.0), pix_m)[0]) < 0.01
    _L0 = float(np.median(_L[_plano])) if _plano.sum() > 1000 else float(np.percentile(_L, 75))
    _g = (1.30 if SUAVE else 1.95) if ESTILO == "tz" else 1.55
    _hb = (0.5 + 0.145 * _g) + (_L / _L0 - 1.0) * float(os.environ.get("LUZ_GAIN", 1.1))
    _mez = float(os.environ.get("LUZ_MEZCLA", 0.6))
    if os.environ.get("LUZ_MODO", "baja") == "baja":      # Blender aporta lo de baja frecuencia (sombras, luz ambiente); el detalle sigue siendo numérico
        _s = float(os.environ.get("LUZ_SIGMA", 5))
        hs = hs + _mez * (ndi.gaussian_filter(_hb, _s) - ndi.gaussian_filter(hs, _s))
    else:
        hs = (1 - _mez) * hs + _mez * _hb
    del _L, _hb, _plano; gc.collect(); print("luz híbrida: Blender", _mez, "L0", _L0)

# oclusión ambiental barata: concavidades oscuras, crestas claras
ao = z - ndi.gaussian_filter(z, 14)
ao = np.clip(ao / (42.0 if ESTILO == 'tz' else 55.0), -1, 1)
if SUAVE:
    ao = ao * 0.35

# tinte hipsométrico (verde -> oliva -> ocre -> arena)
stops_fria = [(0, (0.50, 0.55, 0.33)), (120, (0.57, 0.58, 0.33)), (400, (0.63, 0.58, 0.34)),
         (800, (0.67, 0.57, 0.34)), (1300, (0.72, 0.60, 0.38)), (1800, (0.80, 0.70, 0.50)), (2300, (0.88, 0.81, 0.64))]
stops_calida = [(0, (0.64, 0.60, 0.40)), (120, (0.69, 0.60, 0.38)), (400, (0.73, 0.58, 0.35)),
         (800, (0.76, 0.57, 0.34)), (1300, (0.80, 0.60, 0.38)), (1800, (0.86, 0.68, 0.48)), (2300, (0.92, 0.80, 0.63))]
stops_tz = [(0, (0.80, 0.69, 0.43)), (350, (0.80, 0.67, 0.41)), (600, (0.74, 0.65, 0.37)), (800, (0.56, 0.63, 0.31)),
         (1100, (0.38, 0.57, 0.27)), (1600, (0.28, 0.49, 0.24)), (2200, (0.34, 0.47, 0.27)), (2600, (0.60, 0.58, 0.38)),
         (3100, (0.89, 0.83, 0.67))]
stops = EST['stops'] if EST else (stops_tz if ESTILO == 'tz' else (stops_calida if CALIDA else stops_fria))
_ts = float(os.environ.get('TINT_SCALE', 1.0))                       # <1 comprime la rampa de color hacia cotas bajas
stops = [(e * _ts, c) for e, c in stops]
el = np.clip(ndi.gaussian_filter(dem, 3), 0, None)
tint = np.zeros((H, W, 3), np.float32)
xs = [s[0] for s in stops]
for k in range(3):
    tint[..., k] = np.interp(el, xs, [s[1][k] for s in stops])
del el; gc.collect()

# valles húmedos más verdes y oscuros, solana más ocre (variación sutil)
valley = np.clip(-ao, 0, 1)[..., None]
_vc = np.array([0.34, 0.27, 0.12] if CALIDA else [0.20, 0.35, 0.20], np.float32)   # valles: pardo oliva (cálida) / verde (fría)
if EST: _vc = np.array(EST['valle'], np.float32)
_vk = EST['valle_k'] if EST else 0.25
tint = tint * (1 - _vk * valley) + _vc * _vk * valley

if MEJORAS:
    # Texture shading (Brandli): filtro fraccional |k|^a sobre el DEM -> realza crestas y detalle fino
    _zt = np.clip(ndi.gaussian_filter(dem, 1.2), 0, None)
    _F = np.fft.rfft2(_zt); del _zt
    _ky = np.fft.fftfreq(H).astype(np.float32); _kx = np.fft.rfftfreq(W).astype(np.float32)
    for _i in range(0, H, 512):                                   # por franjas para no duplicar memoria
        _F[_i:_i + 512] *= np.hypot(_ky[_i:_i + 512, None], _kx[None, :]) ** 0.55
    tex_sh = np.fft.irfft2(_F, s=(H, W)).astype(np.float32); del _F
    _sc = np.percentile(np.abs(tex_sh[::4, ::4]), 97) + 1e-9
    tex_sh = np.clip(tex_sh / _sc, -1, 1)
    hs = hs + (EST['tex'] if EST else 0.085) * tex_sh * (1 - np.clip(np.abs(hs - 0.5) * 1.2, 0, 0.7))   # menos efecto donde el sombreado ya es extremo
    del tex_sh; gc.collect()
lum = np.clip((EST['lum'][0] + EST['lum'][1] * hs + EST['lum'][2] * ao) if EST else (0.50 + 0.72 * hs + 0.10 * ao) if SUAVE else (0.28 + 0.98 * hs + (0.26 if ESTILO == 'tz' else 0.18) * ao), 0.05, 1.28)[..., None]
rgb = np.clip(tint * lum * 1.04, 0, 1)
del tint, lum, hs, valley; gc.collect()
g = rgb.mean(axis=2, keepdims=True)
rgb = np.clip(g + (rgb - g) * (EST['sat'] if EST else (0.88 if SUAVE else 1.0) if ESTILO == 'tz' else (0.80 if CALIDA else 0.85)), 0, 1)        # algo menos de saturación

# alfa: dentro de la provincia y por encima del nivel del mar
poly = province()
rings = poly["coordinates"] if poly["type"] == "Polygon" else [r for p in poly["coordinates"] for r in p]
SS = 3
mask = Image.new("L", (W * SS // 2, H * SS // 2), 0)   # supermuestreo ligero (la mitad de la resolución x3)
d = ImageDraw.Draw(mask)
for ring in rings:
    pts = []
    for lon, lat in ring:
        px, py = world_px(lon, lat)
        pts.append(((px - ox) * SS / 2, (py - oy) * SS / 2))
    d.polygon(pts, fill=255)
mask = mask.resize((W, H), Image.LANCZOS)
alpha = np.asarray(mask, np.float32) / 255.0
if os.path.exists(f"{D}/sea_mask.npy"):
    land = 1.0 - np.load(f"{D}/sea_mask.npy").astype(np.float32)           # costa exacta de OSM (salinas y manglares quedan como tierra)
else:
    land = np.clip((ndi.gaussian_filter(dem, 1.5) - 0.0) / 1.5, 0, 1)
prov_a = alpha.copy()
alpha = alpha * land
if MEJORAS:
    # Relieve de contexto: fuera del límite, desaturado, aclarado y azulado (separa el tema del entorno)
    os.makedirs(f"{D}/ctx/{ZOOM}", exist_ok=True)
    _cool = np.array([0.82, 0.85, 0.88], np.float32)
    _dc = ndi.distance_transform_edt(prov_a[::8, ::8] < 0.5).astype(np.float32) * 8     # distancia a la provincia (px), baja resolución
    for tx in range(tx0, tx1 + 1):
        os.makedirs(f"{D}/ctx/{ZOOM}/{tx}", exist_ok=True)
        for ty in range(ty0, ty1 + 1):
            x = (tx - tx0) * TILE; y = (ty - ty0) * TILE
            _r = rgb[y:y + TILE, x:x + TILE]
            _g = _r.mean(axis=2, keepdims=True)
            _c = _g + (_r - _g) * 0.25                              # casi sin saturación
            _c = _c * 0.34 + _cool * 0.66                           # hacia gris azulado claro (menos contraste que el tema)
            _d = np.repeat(np.repeat(_dc[y // 8:(y + TILE) // 8, x // 8:(x + TILE) // 8], 8, 0), 8, 1)[:_c.shape[0], :_c.shape[1]]
            _fade = 0.30 + 0.70 * np.exp(-_d / 650.0)                # el contexto se desvanece al alejarse del tema
            _a = (land[y:y + TILE, x:x + TILE] * np.clip(1 - prov_a[y:y + TILE, x:x + TILE], 0, 1) * 0.60 * _fade)
            _t = np.empty(_c.shape[:2] + (4,), np.uint8)
            _t[..., :3] = (np.clip(_c, 0, 1) * 255).astype(np.uint8); _t[..., 3] = (_a * 255).astype(np.uint8)
            Image.fromarray(_t, "RGBA").save(f"{D}/ctx/{ZOOM}/{tx}/{ty}.png")
    print("contexto listo")
del land, mask, dem, z, ao, prov_a; gc.collect()

if SUAVE:
    inside = ndi.distance_transform_edt(alpha > 0.5).astype(np.float32)
    rgb = rgb * (1 - 0.20 * np.exp(-inside / 14.0))[..., None]
out = np.empty((H, W, 4), np.uint8)
out[..., :3] = (rgb * 255).astype(np.uint8); out[..., 3] = (alpha * 255).astype(np.uint8)
del rgb; gc.collect()
Image.fromarray(out, "RGBA").save(f"{D}/relief_full.png")

# teselas 512 px
os.makedirs(f"{D}/relief/{ZOOM}", exist_ok=True)
n = 0
for tx in range(tx0, tx1 + 1):
    os.makedirs(f"{D}/relief/{ZOOM}/{tx}", exist_ok=True)
    for ty in range(ty0, ty1 + 1):
        x = (tx - tx0) * TILE; y = (ty - ty0) * TILE
        tile = out[y:y + TILE, x:x + TILE]
        Image.fromarray(tile, "RGBA").save(f"{D}/relief/{ZOOM}/{tx}/{ty}.png")
        n += 1
print("teselas:", n)

# ---- sombra proyectada / espesor del territorio, solo fuera de la tierra ----
land_a = alpha.copy()
shadow = np.zeros((H, W, 4), np.uint8)
if ESTILO == "tz":
    # espesor: copias desplazadas hacia SE que forman el canto de la "losa"
    T = 18
    thick = land_a.copy(); _t = np.empty_like(land_a)
    for i in range(1, T + 1):
        ndi.shift(land_a, (i * 0.95, i * 0.55), output=_t, order=1, mode="constant"); np.maximum(thick, _t, out=thick)
    edge_a = np.clip(thick - land_a, 0, 1)
    # sombra larga y difusa más lejos
    big = ndi.shift(thick, (52, 40), order=1, mode="constant")
    big = ndi.gaussian_filter(big, 34) * (0.30 if SUAVE else 0.42)
    big = big * (1 - np.clip(thick, 0, 1)); del _t; gc.collect()
    A = edge_a + big * (1 - edge_a)
    edge_col = np.array([58, 44, 30], np.float32); big_col = np.array([70, 55, 40], np.float32)
    CH = 512
    for y0_ in range(0, H, CH):
        y1_ = min(H, y0_ + CH)
        ea = edge_a[y0_:y1_]; bg = big[y0_:y1_]
        A = ea + bg * (1 - ea)
        num = edge_col * ea[..., None] + big_col * (bg * (1 - ea))[..., None]
        rgbs = num / np.maximum(A, 1e-5)[..., None]
        shadow[y0_:y1_, :, :3] = np.clip(rgbs, 0, 255).astype(np.uint8)
        shadow[y0_:y1_, :, 3] = (np.clip(A, 0, 1) * 255).astype(np.uint8)
else:
    sh = ndi.shift(land_a, (14, 11), order=1, mode="constant")            # (dy, dx) px
    sh = ndi.gaussian_filter(sh, 13) * 0.38
    sh = sh * (1 - np.clip(land_a * 1.0, 0, 1))
    shadow[..., 0] = 78 if CALIDA else 64; shadow[..., 1] = 44 if CALIDA else 42; shadow[..., 2] = 22 if CALIDA else 24
    shadow[..., 3] = (np.clip(sh, 0, 1) * 255).astype(np.uint8)
os.makedirs(f"{D}/shadow/{ZOOM}", exist_ok=True)
for tx in range(tx0, tx1 + 1):
    os.makedirs(f"{D}/shadow/{ZOOM}/{tx}", exist_ok=True)
    for ty in range(ty0, ty1 + 1):
        x = (tx - tx0) * TILE; y = (ty - ty0) * TILE
        Image.fromarray(shadow[y:y + TILE, x:x + TILE], "RGBA").save(f"{D}/shadow/{ZOOM}/{tx}/{ty}.png")
print("sombra lista")
