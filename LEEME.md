# Cartel de relieve · panel por provincia (IGN)

`panel_cartel.mostrar()` abre un panel: elige una de las 32 provincias, título/subtítulo, cimas y parajes extra y la autoría; pulsa **Generar mapa**.
Límites siempre del IGN (`provincias.gpkg`). El control **Nombres de ríos** (0 = ninguno) rotula los ríos con nombre a lo largo del cauce (`generar(..., rios=8)`). **Resolución** (2000, 3000, nativa ≈4000, 6000 u 8000 px de lado mayor; por encima de la nativa se reescala) y **formato** (JPG o PNG) se eligen en el panel; en código: `generar(..., lado_mayor=6000)` y la extensión de `salida`. Añade a las etiquetas de OSM: cimas con altitud (GeoNames + DEM; Pico Duarte corregido, 3098 m),
parajes que OSM no trae, lagunas, lagos y presas con nombre (GeoNames sobre el agua de OSM; casilla «Rotular lagunas, lagos y presas»), bahías, golfos, ensenadas, cabos, puntas e islas rotulados sobre el mar (GeoNames; control «Bahías y cabos», 0 = ninguno), estilo de relieve a elegir en el panel (pergamino verde, hipsométrico clásico, suizo gris azulado, sepia, nieve, terracota, acuarela, grabado en grises; se definen en `estilos_relieve.py`) y créditos (autoría + fuentes) abajo a la derecha. Cada generación tarda ~4 min por provincia.

# mapa_relieve (Colab)
Cartel de relieve sombreado de una provincia dominicana (ml2drender), con los límites oficiales del IGN.

Colab: abre `mapa_relieve_colab.ipynb`, sube este zip y cambia `PROVINCIA`.
Terminal: `python mapa_provincia.py "Azua" --limites provincias.gpkg --campo-limites TOPONIMIA`

`generar(provincia, ..., limites=dict(archivo="provincias.gpkg", campo="TOPONIMIA"), titulo=None, subtitulo=None, lienzo=None, etiquetas=None, dem="terrarium", escala=None)`
- Varias unidades: `"Santo Domingo + Distrito Nacional"` (usa `titulo="Santo Domingo"` y `subtitulo=...`).
- `dem`: "terrarium" (~30 m), "gem15" (GEM-15 de Google, 15 m, CC BY 4.0), "cop30" (Copernicus GLO-30) o GeoTIFF propio.
- `etiquetas=[[texto, fx, fy, tipo, rot], ...]`: fx/fy en fracción del lienzo; tipo sea | bay | lake | range.
- `lienzo=(ancho, alto)` en px si falta memoria. Sin `limites=` usa OpenStreetMap.
- **Rótulo del mar (automático):** en provincias costeras se busca en el agua un hueco donde el texto ENTERO (con margen) no toque tierra, la losa de la provincia, otras etiquetas ni el título; prueba tamaños 68/56/46/38 px, en 2 líneas y en 1. Si no hay hueco imprime un aviso y puedes fijarlo con `etiquetas=`.
- **Escala gráfica (automática):** se coloca sola, abajo y a la izquierda si está libre; si no, sube de fila, acorta la barra (100/50/40/25/20/10/5 km) o se desplaza, hasta que barra, números y «km» no toquen la provincia, etiquetas, rótulos de mar/bahía/sierra, título ni bordes. `escala=(fx, fy)` fija el centro de la barra a mano (fracción del lienzo).
- La costa y las etiquetas de lugares siguen viniendo de OpenStreetMap/OpenFreeMap; el límite provincial viene del IGN.
