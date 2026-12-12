"""Panel (ipywidgets) para generar el cartel de relieve de UNA provincia a la vez.

    import panel_cartel; panel_cartel.mostrar()
"""
import os, glob, shutil, traceback, threading, io, contextlib, sys
import ipywidgets as W
from IPython.display import display, Image as IImg, clear_output

PROVINCIAS = ["Azua", "Bahoruco", "Barahona", "Dajabón", "Distrito Nacional", "Duarte", "El Seibo", "Elías Piña", "Espaillat",
              "Hato Mayor", "Hermanas Mirabal", "Independencia", "La Altagracia", "La Romana", "La Vega", "María Trinidad Sánchez",
              "Monseñor Nouel", "Monte Cristi", "Monte Plata", "Pedernales", "Peravia", "Puerto Plata", "Samaná", "San Cristóbal",
              "San José de Ocoa", "San Juan", "San Pedro de Macorís", "Sánchez Ramírez", "Santiago", "Santiago Rodríguez",
              "Santo Domingo", "Valverde"]
AQUI = os.path.dirname(os.path.abspath(__file__))
_UI = None


# resolución de salida: lado mayor en px (0 = nativo del lienzo, ~3800-4400 px). Por encima del nativo se reescala.
RESOLUCIONES = [("Borrador · 2000 px", 2000), ("Pantalla · 3000 px", 3000), ("Nativa · ~4000 px (recomendada)", 0),
                ("Impresión · 6000 px (reescalada)", 6000), ("Gran formato · 8000 px (reescalada)", 8000)]


def generar_una(provincia, limites="IGN", titulo=None, subtitulo=None, elaboracion="Elaboración: @Elisaury Suárez",
                cimas=12, parajes=40, carpeta="salidas_cartel", progreso=None, mostrar=False, dem="terrarium", aguas=True, costa=8, estilo_relieve=None,
                lado_mayor=None, formato="jpg", rios=8):
    """Genera una provincia y devuelve la ruta del archivo. `limites`: "IGN" o "OSM"; `lado_mayor`: px del lado mayor (None = nativo); `formato`: "jpg" o "png"."""
    from mapa_provincia import generar, _slug
    os.makedirs(carpeta, exist_ok=True)
    lim = dict(archivo=os.path.join(AQUI, "provincias.gpkg"), campo="TOPONIMIA") if limites == "IGN" else None
    sufijo = "ign" if lim else "osm"
    res = f"_{int(lado_mayor)}px" if lado_mayor else ""
    salida = os.path.join(carpeta, f"cartel_{_slug(provincia)}_{sufijo}{res}.{'png' if str(formato).lower() == 'png' else 'jpg'}")
    return generar(provincia, salida=salida, trabajo=os.path.join("trabajo", f"{_slug(provincia)}_{sufijo}"), limites=lim,
                   titulo=titulo or None, subtitulo=subtitulo or None, elaboracion=elaboracion or None, cimas=int(cimas),
                   parajes=int(parajes), progreso=progreso, mostrar=mostrar, dem=dem, aguas=bool(aguas), costa=int(costa), estilo_relieve=estilo_relieve, lado_mayor=lado_mayor, rios=int(rios))


def mostrar(carpeta="salidas_cartel"):
    prov = W.Dropdown(options=PROVINCIAS, value="San Juan", description="Provincia", layout=W.Layout(width="360px"))
    lim = W.Label(value="IGN")   # los límites son siempre los oficiales del IGN
    tit = W.Text(description="Título", placeholder="(por defecto: nombre de la provincia)", layout=W.Layout(width="520px"))
    sub = W.Text(description="Subtítulo", placeholder="(por defecto: PROVINCIA · REGIÓN …)", layout=W.Layout(width="520px"))
    cim = W.IntSlider(value=12, min=0, max=30, description="Cimas extra", style={"description_width": "90px"})
    par = W.IntSlider(value=40, min=0, max=100, description="Parajes extra", style={"description_width": "90px"})
    dem = W.Dropdown(options=[("GEM-15 de Google (15 m)", "gem15"), ("AWS Terrarium (SRTM, ~30 m)", "terrarium"), ("Copernicus GLO-30 (30 m)", "cop30")],
                     value="terrarium", description="Relieve", layout=W.Layout(width="360px"))
    import estilos_relieve as _er
    est = W.Dropdown(options=_er.nombres(), value=_er.PERGAMINO, description="Estilo", layout=W.Layout(width="360px"))
    est_d = W.HTML(f"<small>{_er.descripcion(est.value)}</small>")
    est.observe(lambda c: setattr(est_d, "value", f"<small>{_er.descripcion(c['new'])}</small>"), names="value")
    res = W.Dropdown(options=RESOLUCIONES, value=0, description="Resolución", layout=W.Layout(width="360px"))
    fmt = W.Dropdown(options=[("JPG (ligero)", "jpg"), ("PNG (sin pérdida, pesa más)", "png")], value="jpg", description="Formato", layout=W.Layout(width="360px"))
    res_d = W.HTML("<small>Nativa = tamaño de trabajo del mapa. Por encima se reescala: más píxeles para imprimir, no más detalle.</small>")
    cos = W.IntSlider(value=8, min=0, max=16, description="Bahías y cabos", style={"description_width": "90px"})
    rio = W.IntSlider(value=8, min=0, max=20, description="Nombres de ríos", style={"description_width": "90px"})
    agu = W.Checkbox(value=True, description="Rotular lagunas, lagos y presas", indent=False)
    aut = W.Text(value="Elaboración: @Elisaury Suárez", description="Autoría", layout=W.Layout(width="520px"))
    ayuda = W.HTML("<small>Las fuentes (DEM, límites, toponimia) se escriben solas bajo la autoría según el origen de los límites. "
                   "Deja «Autoría» vacío para no poner créditos.</small>")
    btn = W.Button(description="Generar mapa", button_style="success", icon="map")
    barra = W.FloatProgress(value=0, min=0, max=1, description="", bar_style="info", layout=W.Layout(width="520px"))
    estado = W.HTML("")
    registro = W.HTML("", layout=W.Layout(width="760px"))
    salida = W.Output()

    def prog(f, t=""):
        barra.value = max(0, min(1, f)); estado.value = f"<b>{int(f * 100)} %</b> · {t}"

    class _Vivo(io.StringIO):
        """Guarda la salida y muestra las últimas líneas en vivo bajo la barra."""
        def write(self, t):
            n = super().write(t)
            ult = [l for l in self.getvalue().splitlines() if l.strip()][-4:]
            registro.value = "<pre style='font-size:11px;margin:2px 0'>" + "\n".join(l[:150].replace("<", "&lt;") for l in ult) + "</pre>"
            return n

    def correr(_):
        btn.disabled = True; barra.bar_style = "info"; prog(0, "iniciando"); salida.clear_output(); registro.value = ""
        buf = _Vivo()
        try:
            with contextlib.redirect_stdout(buf):
                ruta = generar_una(prov.value, lim.value, tit.value.strip() or None, sub.value.strip() or None, aut.value.strip(),
                                   cim.value, par.value, carpeta, prog, False, dem.value, agu.value, cos.value, est.value, res.value or None, fmt.value, rio.value)
            barra.bar_style = "success"; prog(1, "listo")
            with salida:
                from PIL import Image
                p = os.path.splitext(ruta)[0] + "_vista.jpg"; im = Image.open(ruta).convert("RGB"); tam = im.size; im.thumbnail((1400, 1400)); im.save(p, quality=88)
                display(IImg(filename=p)); print(f"Guardado: {ruta}  ({tam[0]}x{tam[1]} px, {os.path.getsize(ruta) / 1e6:.1f} MB)")
                try:
                    from google.colab import files; files.download(ruta)
                except Exception:
                    pass
        except Exception:
            barra.bar_style = "danger"
            with salida:
                print(buf.getvalue()[-1500:]); traceback.print_exc()
        finally:
            btn.disabled = False

    btn.on_click(correr)
    ui = W.VBox([prov, dem, est, est_d, res, fmt, res_d, tit, sub, cim, par, cos, rio, agu, aut, ayuda, btn, barra, estado, registro, salida])
    global _UI
    try:
        if _UI is not None: _UI.close()          # volver a ejecutar la celda reemplaza el panel anterior
    except Exception:
        pass
    _UI = ui
    display(ui)                                  # no se devuelve `ui`: Colab lo mostraría otra vez como resultado de la celda (panel duplicado)
