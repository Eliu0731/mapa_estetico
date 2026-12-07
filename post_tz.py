"""Acabado estilo cartel: papel moteado, viñeta, título, subtítulo y barra de escala."""
import json, os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi

src, dst = sys.argv[1], sys.argv[2]
WORK = os.environ.get("WORK", os.path.join(os.getcwd(), "trabajo"))
meta = json.load(open(f"{WORK}/meta_{os.environ['MUNI']}.json"))
rng = np.random.default_rng(11)
im = Image.open(src).convert("RGBA")
W, H = im.size
bg = Image.new("RGBA", im.size, (233, 223, 202, 255)); bg.alpha_composite(im)
img = bg.convert("RGB")

# ---------- mejoras (MEJORAS=1): wobble sutil + etiquetas con desenfoque de fondo y halo adaptativo ----------
ETIQ = os.environ.get("ETIQ")
if os.environ.get("MEJORAS") == "1":
    base = np.asarray(img, np.float32) / 255.0
    # 1) wobble: deformación suave y de poca amplitud (costa, borde, ríos y vías ganan un trazo menos mecánico)
    def _campo(sigma, amp, seed):
        r_ = np.random.default_rng(seed); q = 8
        n = ndi.gaussian_filter(r_.standard_normal((H // q + 2, W // q + 2)).astype(np.float32), sigma / q)
        n = n / (n.std() + 1e-6) * amp
        return ndi.zoom(n, q, order=1)[:H, :W]
    _gy_, _gx_ = np.mgrid[0:H, 0:W].astype(np.float32)
    _dy = _campo(16, 0.9, 1) + _campo(70, 1.8, 2); _dx = _campo(16, 0.9, 3) + _campo(70, 1.8, 4)
    _coords = [_gy_ + _dy, _gx_ + _dx]; del _gy_, _gx_, _dy, _dx
    base = np.stack([ndi.map_coordinates(base[..., k], _coords, order=1, mode="nearest") for k in range(3)], -1)
    del _coords
    if ETIQ and os.path.exists(ETIQ):
        L = np.asarray(Image.open(ETIQ).convert("RGBA"), np.float32) / 255.0
        a = L[..., 3]
        foot = ndi.maximum_filter(a, size=max(9, int(W * 0.0030)) | 1)                # huella ampliada del texto
        R = np.clip(ndi.gaussian_filter(foot, W * 0.0010) * 1.6, 0, 1)
        sig = W * 0.0011                                                                  # 2) desenfoque del fondo bajo las etiquetas
        blur = np.stack([ndi.gaussian_filter(base[..., k], sig) for k in range(3)], -1)
        base = base * (1 - 0.80 * R[..., None]) + blur * 0.80 * R[..., None]
        lum = blur @ np.array([0.30, 0.59, 0.11], np.float32)
        dark = np.clip((0.80 - lum) / 0.38, 0, 1)                                         # 3) halo adaptativo: fuerte sobre oscuro, nulo sobre claro
        G = np.clip(ndi.gaussian_filter(ndi.maximum_filter(a, size=7), W * 0.0008) * 1.8, 0, 1) * dark * 0.88
        cream = np.array([0.965, 0.935, 0.845], np.float32)
        base = base * (1 - G[..., None]) + cream * G[..., None]
        base = base * (1 - a[..., None]) + L[..., :3] * a[..., None]
        del L, blur, R, G, foot
    img = Image.fromarray((np.clip(base, 0, 1) * 255).astype(np.uint8)); del base

# ---------- tipografía ----------
def _mpl(name):
    try:
        import matplotlib; p = os.path.join(matplotlib.get_data_path(), "fonts", "ttf", name)
        return p if os.path.exists(p) else None
    except Exception:
        return None
FONTS = [os.environ.get("FUENTE_SERIF", ""), "/usr/share/fonts/truetype/google-fonts/ofl/cardo/Cardo-Regular.ttf",
         "/usr/share/fonts/truetype/gfs/gfsdidot/GFSDidot.otf", "C:/Windows/Fonts/georgia.ttf",
         "/Library/Fonts/Georgia.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", _mpl("DejaVuSerif.ttf")]
FONTS_B = [os.environ.get("FUENTE_SERIF_NEGRITA", ""), "/usr/share/fonts/truetype/google-fonts/ofl/cardo/Cardo-Bold.ttf",
           "C:/Windows/Fonts/georgiab.ttf", "/Library/Fonts/Georgia Bold.ttf",
           "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", _mpl("DejaVuSerif-Bold.ttf")]
SERIF = next((f for f in FONTS if f and os.path.exists(f)), None)
SERIF_B = next((f for f in FONTS_B if f and os.path.exists(f)), SERIF)
def font(path, size):
    return ImageFont.truetype(path, size) if path else ImageFont.load_default(size)

d = ImageDraw.Draw(img)
INK = (36, 29, 22)

def tracked(text, y, f, track, fill=INK, cx=None):
    """Texto centrado con interletraje (track en px)."""
    cx = W / 2 if cx is None else cx
    widths = [d.textlength(ch, font=f) for ch in text]
    total = sum(widths) + track * (len(text) - 1)
    x = cx - total / 2
    for ch, w in zip(text, widths):
        d.text((x, y), ch, font=f, fill=fill)
        x += w + track

small = os.environ.get("TITLE_SMALL", "REPÚBLICA DOMINICANA")
title = os.environ.get("TITLE", "JARABACOA")
sub = os.environ.get("SUBTITLE", "MUNICIPIO · PROVINCIA DE LA VEGA")
tracked(small, int(H * 0.042), font(SERIF, int(H * 0.0175)), W * 0.0055)
_ts = 0.068
while _ts > 0.03:                                   # reduce el título si no cabe en el ancho
    _f = font(SERIF_B, int(H * _ts)); _tr = W * 0.026 * _ts / 0.068
    if sum(d.textlength(ch, font=_f) for ch in title) + _tr * (len(title) - 1) < W * 0.90: break
    _ts -= 0.004
_ty = int(H * (0.075 + (0.068 - _ts) * 0.5))
tracked(title, _ty, _f, _tr)
_bajo = _ty + max(_f.getbbox(ch)[3] for ch in title)              # borde inferior real del título (incluye rabillos como la J)
tracked(sub, max(int(H * 0.158), int(_bajo + H * 0.014)), font(SERIF, int(H * 0.0155)), W * 0.0042)

# ---------- créditos (abajo a la derecha): ELABORACION y FUENTES (separadas por «|») ----------
_cred = []
if os.environ.get("ELABORACION"): _cred.append((os.environ["ELABORACION"], font(SERIF_B, int(H * 0.0105))))
for _l in [t.strip() for t in os.environ.get("FUENTES", "").split("|") if t.strip()]: _cred.append((_l, font(SERIF, int(H * 0.0085))))
CRED_RECT = None
if _cred:
    _lh = [int(f.size * 1.35) for _, f in _cred]; _wmax = max(d.textlength(t, font=f) for t, f in _cred)
    _xr = W * 0.945; _yb = H * 0.985; _yt = _yb - sum(_lh)
    for (t, f), lh in zip(_cred, _lh):
        _yb_l = _yt + lh; d.text((_xr, _yb_l), t, font=f, fill=INK, anchor="rd"); _yt = _yb_l
    CRED_RECT = (_xr - _wmax - 0.01 * W, H * 0.985 - sum(_lh) - 0.008 * H, _xr + 0.005 * W, H)

# ---------- barra de escala (doble línea con marcas) ----------
# Se coloca sola: prueba posiciones (abajo primero) y longitudes decrecientes hasta que el bloque completo (barra, números y «km»)
# no toque la provincia, las etiquetas, los rótulos de mar/bahía/sierra, el título ni los bordes. SCALE_X/SCALE_Y fijan la posición a mano.
km_px = 1000.0 / meta["m_per_px"]
f_s = font(SERIF_B, int(H * 0.0135))
NICE = [5, 10, 20, 25, 40, 50, 100]
def _paso_km(km): return km // 4 if km % 4 == 0 else km // 5
objetivo = 0.22 * W * meta["m_per_px"] / 1000
km0 = min(NICE, key=lambda v: abs(v - objetivo))
kms = [k for k in NICE if k <= km0][::-1] or [NICE[0]]
GAP = 0.55 * f_s.size                                    # aire entre el último número y «km»
def _dims(km):
    """Rectángulo (rel. a x0, y0) del bloque: izquierda, arriba, derecha, abajo (px)."""
    w_ult = d.textlength(str(km), font=f_s); w_0 = d.textlength("0", font=f_s)
    return (-w_0 / 2 - 6, -26 - 1.0 * f_s.size, km * km_px + w_ult / 2 + GAP + d.textlength("km", font=f_s) + 6, 28)

def _ocupacion(q=4):
    occ = np.zeros((H // q + 1, W // q + 1), bool)
    pm_ = os.environ.get("PROV_MASK")
    if pm_ and os.path.exists(pm_):
        m_ = np.load(pm_); occ[:m_.shape[0], :m_.shape[1]] |= m_[:occ.shape[0], :occ.shape[1]]
    if ETIQ and os.path.exists(ETIQ):                                                # etiquetas de lugares, ríos, aguas...
        a_ = np.asarray(Image.open(ETIQ).convert("RGBA"))[..., 3] > 8
        hh, ww = a_.shape[0] // q * q, a_.shape[1] // q * q
        blk = a_[:hh, :ww].reshape(hh // q, q, ww // q, q).max((1, 3))
        occ[:blk.shape[0], :blk.shape[1]] |= ndi.binary_dilation(blk, iterations=max(1, int(0.006 * W / q)))
    rs = os.environ.get("RESERVAS")
    if rs and os.path.exists(rs):                                                    # rótulos grandes de la capa base (mar, bahías, sierras)
        for x0_, y0_, x1_, y1_ in json.load(open(rs)):
            pad = 0.008 * W
            occ[max(0, int((y0_ - pad) / q)):int((y1_ + pad) / q) + 1, max(0, int((x0_ - pad) / q)):int((x1_ + pad) / q) + 1] = True
    if CRED_RECT: occ[max(0, int(CRED_RECT[1] / q)):, max(0, int(CRED_RECT[0] / q)):] = True
    occ[:int(0.19 * H / q)] = True                                                   # zona del título
    occ[int(0.965 * H / q):] = True; occ[:, :int(0.045 * W / q)] = True; occ[:, int(0.955 * W / q):] = True
    return occ

def _colocar():
    q = 4; occ = _ocupacion(q)
    S = np.zeros((occ.shape[0] + 1, occ.shape[1] + 1), np.int64); S[1:, 1:] = occ.cumsum(0).cumsum(1)
    def solape(x0_, y0_, x1_, y1_):
        i0, j0 = max(0, int(y0_ / q)), max(0, int(x0_ / q)); i1, j1 = min(occ.shape[0], int(y1_ / q) + 1), min(occ.shape[1], int(x1_ / q) + 1)
        if i1 <= i0 or j1 <= j0: return 10 ** 9
        return S[i1, j1] - S[i0, j1] - S[i1, j0] + S[i0, j0]
    filas = [0.93, 0.915, 0.90, 0.885, 0.87, 0.855, 0.84, 0.82, 0.80]
    mejor = None
    for fy in filas:
        for km in kms:
            l, t, r_, b_ = _dims(km); y0_ = H * fy
            for x0_ in np.arange(0.05 * W - l, 0.955 * W - r_, 0.01 * W):          # de izquierda a derecha: abajo-izquierda si está libre
                s_ = solape(x0_ + l, y0_ + t, x0_ + r_, y0_ + b_)
                if s_ == 0: return km, x0_, y0_, True
                if mejor is None or s_ < mejor[0]: mejor = (s_, km, x0_, y0_)
    return mejor[1], mejor[2], mejor[3], False

if "SCALE_X" in os.environ:                                                         # posición manual
    total_km = int(os.environ.get("SCALE_KM", km0)); step = int(os.environ.get("SCALE_STEP", _paso_km(total_km)))
    l_, _, r_, _ = _dims(total_km)
    x0 = W * float(os.environ["SCALE_X"]) - total_km * km_px / 2; y0 = H * float(os.environ.get("SCALE_Y", "0.93"))
else:
    total_km, x0, y0, libre = _colocar(); step = _paso_km(total_km)
    print(f"escala: {total_km} km en x={x0 / W:.2f}, y={y0 / H:.3f}" + ("" if libre else "  AVISO: no hay hueco libre; se eligió el de menor solape"))
d.line([(x0, y0), (x0 + total_km * km_px, y0)], fill=INK, width=3)
d.line([(x0, y0 + 11), (x0 + total_km * km_px, y0 + 11)], fill=INK, width=3)
for k in range(0, total_km + 1, step):
    xx = x0 + k * km_px
    d.line([(xx, y0 - 10), (xx, y0 + 22)], fill=INK, width=3)
    d.text((xx, y0 - 26), str(k), font=f_s, fill=INK, anchor="ms")
d.text((x0 + total_km * km_px + d.textlength(str(total_km), font=f_s) / 2 + GAP, y0 - 26), "km", font=f_s, fill=INK, anchor="ls")   # unidad aparte: no pisa el último número
for k in range(0, total_km, step * 2):          # tramos alternos rellenos
    d.rectangle([x0 + k * km_px, y0 + 3, x0 + (k + step) * km_px, y0 + 8], fill=INK)

arr = np.asarray(img, np.float32) / 255.0

# ---------- papel moteado ----------
def noise(sigma):
    n = ndi.gaussian_filter(rng.standard_normal((H, W)).astype(np.float32), sigma)
    return n / (n.std() + 1e-6)
stains = noise(160) * 0.016 + noise(60) * 0.012 + noise(22) * 0.007
stains += np.clip(noise(300), 0, None) * 0.010                                 # manchas anchas más claras/oscuras
grain = noise(1.0) * 0.014 + noise(3.2) * 0.010
streak = ndi.gaussian_filter(rng.standard_normal((H, W)).astype(np.float32), (0.8, 8)); streak = streak / (streak.std() + 1e-6) * 0.010
tex = 1.0 + stains + grain + streak
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
vig = 1.0 - 0.14 * np.clip(r - 0.5, 0, 1) ** 1.5
out = arr * tex[..., None] * np.stack([vig, vig * 0.985, vig * 0.955], -1)[..., :]
# motas
for _ in range(120):
    x = int(rng.integers(0, W)); y = int(rng.integers(0, H)); rad = int(rng.integers(2, 5))
    y0_, y1_, x0_, x1_ = max(0, y - rad), min(H, y + rad + 1), max(0, x - rad), min(W, x + rad + 1)
    yy2, xx2 = np.mgrid[y0_:y1_, x0_:x1_]
    a = np.clip(1 - ((yy2 - y) ** 2 + (xx2 - x) ** 2) / (rad ** 2 + 0.5), 0, 1) * rng.uniform(0.12, 0.35)
    out[y0_:y1_, x0_:x1_] *= (1 - a[..., None] * np.array([0.4, 0.55, 0.75], np.float32))
res = Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8))
res.save(dst, optimize=True)
res.resize((1200, H * 1200 // W), Image.LANCZOS).save(dst.replace(".png", "_prev.jpg"), quality=90)
print("ok", W, H, "SERIF:", SERIF)
