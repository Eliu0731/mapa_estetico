"""Descarga teselas Terrarium (z13) que cubren la vista y arma un mosaico alineado a la rejilla z12/512."""
import os, asyncio, io, math, sys
import numpy as np, httpx
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *

OUT = D
ZT = 13  # zoom Terrarium (256 px) -> 19 m/px, igual al de teselas de 512 a zoom 12

async def main():
    cx, cy, W, H = view_rect()
    # rango de teselas de relieve (512 px, z12) con un tramo extra para el sombreado en bordes
    tx0 = int((cx - W / 2) // TILE) - 1; tx1 = int((cx + W / 2) // TILE) + 1
    ty0 = int((cy - H / 2) // TILE) - 1; ty1 = int((cy + H / 2) // TILE) + 1
    print("teselas relieve z12:", tx0, tx1, ty0, ty1)
    # cada tesela 512@z12 = 2x2 teselas Terrarium z13 (256 px)
    nx = (tx1 - tx0 + 1) * 2; ny = (ty1 - ty0 + 1) * 2
    mosaic = np.zeros((ny * 256, nx * 256), np.float32)
    sem = asyncio.Semaphore(12)
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as c:
        async def get(i, j):
            x = tx0 * 2 + i; y = ty0 * 2 + j
            url = f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{ZT}/{x}/{y}.png"
            for k in range(4):
                try:
                    async with sem:
                        r = await c.get(url)
                    if r.status_code == 200:
                        a = np.asarray(Image.open(io.BytesIO(r.content)).convert("RGB"), np.float32)
                        mosaic[j*256:(j+1)*256, i*256:(i+1)*256] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
                        return
                    print("HTTP", r.status_code, url)
                except Exception as e:
                    print("retry", k, e)
                await asyncio.sleep(1 + k)
            raise RuntimeError(url)
        await asyncio.gather(*[get(i, j) for i in range(nx) for j in range(ny)])
    np.save(f"{OUT}/dem.npy", mosaic)
    open(f"{OUT}/dem_origin.txt", "w").write(f"{tx0} {ty0} {tx1} {ty1}\n")
    print("mosaico", mosaic.shape, "min/max", mosaic.min(), mosaic.max())

asyncio.run(main())
