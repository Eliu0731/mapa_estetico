# mapa_estetico · cartel de relieve por provincia (RD)
Cartel de relieve sombreado de cada provincia de la República Dominicana (32), con los límites oficiales del IGN, relieve (ml2drender), costa, toponimia, cimas con altitud y créditos. Panel interactivo para Jupyter/Colab.

## En Google Colab
[![Abrir en Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Eliu0731/mapa_estetico/blob/main/mapa_cartel_panel_colab.ipynb)

Ejecuta las dos celdas: instala, clona este repositorio y abre el panel. Elige provincia, relieve (GEM-15 de Google a 15 m, AWS Terrarium o Copernicus), título, cimas y parajes extra, rótulos de lagunas/lagos/presas, autoría, y pulsa **Generar mapa** (~4 min por provincia).

## Desde Python
```python
from mapa_provincia import generar
generar("San Juan", limites=dict(archivo="provincias.gpkg", campo="TOPONIMIA"), dem="gem15")
```
Más opciones (`lienzo`, `etiquetas`, `escala`, uniones de unidades…) en [LEEME.md](LEEME.md).

## Relieve
- **GEM-15** (`dem="gem15"`): DTM de 15 m de Google, CC BY 4.0, alturas ortométricas EGM96. Se leen solo las ventanas de las celdas de 1° que cubren la provincia (`gem15.py`); si la lectura remota falla, se baja cada celda (~220 MB).
- **Terrarium** (por defecto): ~30 m. **Copernicus GLO-30**: 30 m.
- La rejilla del cartel es de ~18 m por píxel (zoom 12), así que GEM-15 se usa casi a su resolución nativa sin aumentar el tamaño del cartel.

## Créditos
Límites: IGN (División Político-Administrativa 2023) · Relieve: GEM-15 © Google (CC BY 4.0) / AWS Terrain Tiles / Copernicus · Toponimia: © OpenStreetMap vía OpenFreeMap · Cimas, parajes y nombres de lagunas/presas: GeoNames · Elaboración: @Elisaury Suárez
