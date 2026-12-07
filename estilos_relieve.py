"""Estilos de relieve para el cartel: rampa de color por cota + sombreado.

Cada estilo es un dict con
  stops   [(cota_m, (r, g, b)), ...]  rampa hipsométrica (0-1); se comprime con TINT_SCALE en provincias bajas
  valle   (r, g, b) tono hacia el que se oscurecen los fondos de valle, y valle_k su intensidad (0-1)
  lum     (base, luz, oclusión)       luminosidad = base + luz * sombreado + oclusión * concavidad
  hs      ganancia del contraste del sombreado (1.30 = el estilo por defecto)
  sat     saturación final (1 = la de la rampa)
  tex     peso del «texture shading» (realza crestas y detalle fino)
  ex      multiplicador de la exageración vertical
El estilo `None` / «Pergamino verde» es el de siempre (rampa tz de make_relief.py).
"""

PERGAMINO = "Pergamino verde (por defecto)"

ESTILOS = {
    PERGAMINO: dict(desc="Ocre en las llanuras, verde en la montaña y arena en las cumbres sobre papel cálido."),
    "Hipsométrico clásico": dict(
        desc="Verde en las bajuras, amarillo, marrón y blanco en lo más alto; el clásico de los atlas.",
        stops=[(0, (0.52, 0.70, 0.45)), (200, (0.72, 0.80, 0.52)), (500, (0.90, 0.86, 0.58)), (1000, (0.80, 0.63, 0.40)),
               (1700, (0.62, 0.46, 0.33)), (2500, (0.80, 0.72, 0.66)), (3100, (0.97, 0.96, 0.94))],
        valle=(0.30, 0.48, 0.28), valle_k=0.20, lum=(0.50, 0.72, 0.10), hs=1.30, sat=0.95, tex=0.085, ex=1.0),
    "Suizo gris azulado (Imhof)": dict(
        desc="Grises fríos con sombras azuladas y mucho volumen, a la manera de la cartografía suiza.",
        stops=[(0, (0.78, 0.82, 0.78)), (400, (0.82, 0.84, 0.80)), (1000, (0.86, 0.86, 0.84)), (2000, (0.92, 0.92, 0.92)), (3100, (0.99, 0.99, 1.0))],
        valle=(0.52, 0.60, 0.68), valle_k=0.35, lum=(0.36, 0.86, 0.14), hs=1.65, sat=0.55, tex=0.11, ex=1.15),
    "Sepia antiguo": dict(
        desc="Un solo tono tostado, como un grabado viejo; sin color de altitud.",
        stops=[(0, (0.78, 0.65, 0.46)), (800, (0.80, 0.66, 0.46)), (3100, (0.90, 0.78, 0.60))],
        valle=(0.36, 0.24, 0.12), valle_k=0.30, lum=(0.42, 0.84, 0.12), hs=1.50, sat=0.80, tex=0.10, ex=1.0),
    "Nieve y hielo": dict(
        desc="Casi blanco, con sombras azul pálido: relieve limpio y luminoso.",
        stops=[(0, (0.90, 0.93, 0.97)), (1000, (0.93, 0.95, 0.98)), (3100, (1.0, 1.0, 1.0))],
        valle=(0.50, 0.62, 0.78), valle_k=0.45, lum=(0.48, 0.70, 0.14), hs=1.60, sat=0.60, tex=0.09, ex=1.2),
    "Desierto terracota": dict(
        desc="Arcillas rojizas y ocres, de tierra seca y roca expuesta.",
        stops=[(0, (0.86, 0.68, 0.46)), (400, (0.84, 0.58, 0.38)), (1000, (0.72, 0.44, 0.30)), (2000, (0.60, 0.36, 0.26)), (3100, (0.86, 0.74, 0.62))],
        valle=(0.40, 0.22, 0.14), valle_k=0.30, lum=(0.45, 0.78, 0.12), hs=1.40, sat=1.05, tex=0.09, ex=1.0),
    "Acuarela pastel": dict(
        desc="Tonos suaves y mucho aire, con sombreado delicado.",
        stops=[(0, (0.80, 0.86, 0.66)), (300, (0.86, 0.86, 0.66)), (800, (0.82, 0.76, 0.62)), (1500, (0.72, 0.68, 0.60)), (3100, (0.94, 0.92, 0.90))],
        valle=(0.56, 0.72, 0.58), valle_k=0.22, lum=(0.62, 0.54, 0.08), hs=1.05, sat=0.85, tex=0.05, ex=0.85),
    "Grabado en grises": dict(
        desc="Escala de grises con mucho contraste y detalle fino de crestas.",
        stops=[(0, (0.74, 0.74, 0.74)), (3100, (0.96, 0.96, 0.96))],
        valle=(0.30, 0.30, 0.30), valle_k=0.25, lum=(0.34, 0.98, 0.16), hs=1.90, sat=0.0, tex=0.16, ex=1.1),
}


def nombres():
    return list(ESTILOS)


def descripcion(nombre):
    return ESTILOS.get(nombre, {}).get("desc", "")


def parametros(nombre):
    """None para el estilo por defecto (o un nombre desconocido); si no, el dict del estilo."""
    e = ESTILOS.get(nombre)
    return e if e and "stops" in e else None
