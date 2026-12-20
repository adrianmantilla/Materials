"""Genera los materiales inteligentes incluidos en scripts/materials/inteligentes/*.json.

    python3 herramientas/generar_inteligentes.py

Cada material es una pila de Capas pensada para funcionar en objetos distintos sin retocar
máscaras: solo usa generadores que se miden en fracción de superficie (bordes, huecos,
ruido, textura) o en orientación (dirección), y tamaños en cm reales. No usa «altura», que
depende de dónde esté el origen del objeto, ni «suavizado» (necesita UV sin solapes).

Fase 4b: relieve por capa (la pintura sobresale del metal, los saltados y arañazos se
hunden), texturas de grunge (saltados, arañazos, poros, chorretones) y capas «según otra
capa» (óxido alrededor de los saltados). Las miniaturas las hace herramientas/miniaturas_inteligentes.py
en Maya.
"""

import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))

from materials import capas as cp  # noqa: E402
from materials import capas_inteligentes as ci  # noqa: E402

COLOR_RUG = ["color_base", "rugosidad"]
SIN_ALTURA = ["color_base", "rugosidad", "metal"]


def m(generador, **kw):
    return cp.nueva_mascara(generador, **kw)


def capa(p, nombre, color, rug, metal=0.0, mascara=None, canales=None, opacidad=1.0, var=None, altura=0.5):
    """``var``: (color, rugosidad, escala) o un diccionario de variación (con «grunge», «altura»...).

    Una capa con máscara de huecos no toca la altura: el bump sobre la oclusión en vivo se
    evalúa por triángulo y dibujaba la malla en las miniaturas (triángulos del metal pintado,
    tachas del hierro; diagnóstico del 19-dic)."""
    if mascara and mascara["generador"] == "huecos":
        canales = [k for k in (canales or cp.ORDEN_CANALES) if k != "altura"]
        if isinstance(var, dict):
            var = {k: v for k, v in var.items() if k != "altura"}
    c = cp.nueva_capa(p, nombre, {"color_base": color, "rugosidad": rug, "metal": metal, "altura": altura},
                      mascara=mascara, canales=canales, opacidad=opacidad)
    if var:
        v = var if isinstance(var, dict) else dict(zip(("color", "rugosidad", "escala"), var))
        c["variacion"] = cp.normalizar_variacion(v)
    return c


def aranado(color=0.0, rugosidad=0.35, altura=0.25, grunge="aranazos_finos"):
    """Variación con arañazos: suben la rugosidad y son surcos en la altura."""
    return {"color": color, "rugosidad": rugosidad, "altura": altura, "grunge": grunge,
            "escala": 30.0 if grunge == "aranazos_finos" else 40.0}


def aclarar(color, f=0.25):
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return "#{:02x}{:02x}{:02x}".format(*(int(c + (255 - c) * f) for c in (r, g, b)))


def saltados(p, cantidad, color, rug, metal, altura=0.3, nombre="Saltados", oxido_alrededor=None,
             grunge="saltados", escala=40.0, canto=None, nucleo=None):
    """Saltados de la pintura (textura) que dejan ver lo de debajo y, si se pide, óxido justo
    alrededor de cada saltado. ``nucleo`` = (color, rugosidad, metal) de lo que asoma en el
    centro de cada saltado (p. ej. acero bajo la imprimación)."""
    c = capa(p, nombre, color, rug, metal, m("textura", grunge=grunge, escala=escala, cantidad=cantidad,
                                              dureza=0.95), altura=altura, var=aranado(0.1, 0.2, 0.1))
    if nucleo:
        capa(p, "Fondo de los saltados", nucleo[0], nucleo[1], nucleo[2],
             m("capa", capa=c["id"], modo="nucleo", ancho=cantidad * 0.4),
             altura=altura - 0.05, var=aranado(0.1, 0.3, 0.15))
    # canto: la pintura se levanta y se aclara en una línea fina alrededor de cada saltado
    # (``canto`` = color de la pintura levantada; sin él, solo altura). Con un ancho grande
    # (0,1) salían motas claras por toda la pintura: la textura ampliada destapa manchas nuevas
    capa(p, "Canto de los saltados", canto or color, rug, metal,
         m("capa", capa=c["id"], modo="alrededor", ancho=0.015),
         canales=["color_base", "altura"] if canto else ["altura"], altura=0.8, opacidad=1.0)
    if oxido_alrededor:
        capa(p, "Óxido alrededor de los saltados", oxido_alrededor, 0.85, 0.0,
             m("capa", capa=c["id"], modo="alrededor", ancho=0.012), canales=SIN_ALTURA, opacidad=0.5,
             var=(0.25, 0.1, 3.0))
    return c


# ---- piezas que se repiten
def oxido(p, cantidad=0.12, generador="huecos", color="#7a4a2f", opacidad=1.0, **kw):
    kw.setdefault("ruido_borde", 0.6)
    kw.setdefault("dureza", 0.4)
    if generador != "ruido":
        kw.setdefault("grunge_borde", "manchas")
        kw.setdefault("escala_ruido", 40.0)
    # el óxido come el metal: picado (poros) que hunde la altura
    return capa(p, "Óxido", color, 0.85, 0.0, m(generador, cantidad=cantidad, **kw), opacidad=opacidad,
                altura=0.42, var={"color": 0.25, "rugosidad": 0.2, "altura": 0.35, "grunge": "poros", "escala": 25.0})


def chorretones(p, color="#7a4a2f", cantidad=0.08, opacidad=0.55):
    return capa(p, "Chorretones", color, 0.8, 0.0, m("textura", grunge="chorretones", escala=80.0,
                                                     cantidad=cantidad, dureza=0.3),
                canales=COLOR_RUG, opacidad=opacidad)


def polvo(p, cantidad=0.25, color="#a89a80"):
    return capa(p, "Polvo", color, 0.92, 0.0, m("direccion", eje="+Y", cantidad=cantidad, dureza=0.5,
                                                ruido_borde=0.4, escala_ruido=30.0, grunge_borde="polvo"),
                canales=COLOR_RUG, opacidad=0.85,
                var={"color": 0.3, "rugosidad": 0.05, "grunge": "polvo", "escala": 30.0})


def mugre(p, cantidad=0.15, color="#2e2a24", opacidad=0.8):
    return capa(p, "Mugre en rincones", color, 0.9, 0.0, m("huecos", cantidad=cantidad, dureza=0.3,
                                                            ruido_borde=0.5, grunge_borde="manchas",
                                                            escala_ruido=40.0), canales=COLOR_RUG,
                opacidad=opacidad, var=(0.3, 0.1, 5.0))


def metal_pintado(nombre, pintura, descripcion):
    p = cp.nueva_pila()
    capa(p, "Acero", "#8c8c8a", 0.42, 1.0, altura=0.35, var=aranado(0.12, 0.3, 0.2))
    capa(p, "Pintura", pintura, 0.45, 0.0, m("bordes", cantidad=0.07, dureza=0.75, invertir=True,
                                            ruido_borde=0.7, escala_ruido=40.0, grunge_borde="saltados"),
         altura=0.6, var=(0.12, 0.2, 6.0))
    # dentro del saltado, imprimación gris oscura y, en el centro, el acero
    # con 0,06 casi no se veían: lo que parecían saltados era el halo ancho del canto (r4-r5)
    saltados(p, 0.11, "#55524d", 0.6, 0.0, altura=0.3, oxido_alrededor="#6e3f24", canto=aclarar(pintura, 0.2),
             nucleo=("#8c8c8a", 0.38, 1.0))
    capa(p, "Arañazos", "#9a9a98", 0.38, 1.0, m("textura", grunge="aranazos_finos", escala=30.0,
                                                cantidad=0.02, dureza=0.9), altura=0.45)
    chorretones(p, cantidad=0.08, opacidad=0.5)
    oxido(p, 0.1)
    mugre(p, 0.15, opacidad=0.7)
    polvo(p)
    p["relieve"] = 2.0   # el canto de los saltados necesita más relieve para coger luz
    return nombre, "Metal", descripcion, p


def materiales():
    lista = []
    lista.append(metal_pintado("Metal pintado viejo rojo", "#9a2a1e",
                               "Chapa pintada de rojo con acero en los cantos, óxido en las ranuras y polvo arriba."))
    lista.append(metal_pintado("Metal pintado viejo verde", "#4b5a3a",
                               "Verde militar gastado: taquillas, cajas de munición, maquinaria."))
    lista.append(metal_pintado("Metal pintado viejo azul", "#2d5683",
                               "Azul industrial gastado: bidones, armarios eléctricos, herramientas."))

    p = cp.nueva_pila()
    capa(p, "Acero", "#7d7b78", 0.5, 1.0, var=aranado(0.15, 0.3, 0.2))
    oxido(p, 0.45, "ruido", escala=18.0, dureza=0.5, ruido_borde=0.5)
    chorretones(p, "#5a2f19", 0.12, 0.6)
    capa(p, "Óxido oscuro", "#4f2a17", 0.9, 0.0, m("huecos", cantidad=0.2, dureza=0.3, ruido_borde=0.6),
         var=(0.3, 0.1, 4.0))
    polvo(p, 0.2)
    lista.append(("Acero oxidado", "Metal", "Hierro abandonado: manchas grandes de óxido y óxido oscuro en los rincones.", p))

    p = cp.nueva_pila()
    capa(p, "Hierro fundido", "#55524e", 0.55, 1.0, altura=0.4,
         var=(0.1, 0.2, 2.0))
    # la pintura negra deja ver el grano del hierro fundido (si no, negro liso)
    capa(p, "Pintura negra", "#3a3835", 0.4, 0.0, m("bordes", cantidad=0.08, dureza=0.75, invertir=True,
                                                    ruido_borde=0.6, escala_ruido=40.0, grunge_borde="saltados"),
         altura=0.6, var={"color": 0.15, "rugosidad": 0.25, "altura": 0.4, "escala": 12.0, "grunge": "grano"})
    oxido(p, 0.15, color="#5a3a28", opacidad=0.85)
    polvo(p, 0.2, "#8f877a")
    lista.append(("Hierro fundido pintado de negro", "Metal", "Farolas, rejas y bancos: pintura negra satinada gastada en los cantos.", p))

    p = cp.nueva_pila()
    capa(p, "Aluminio", "#c9cacb", 0.32, 1.0, var=aranado(0.06, 0.35, 0.15, "aranazos_direccionales"))
    capa(p, "Manchas", "#9a9690", 0.6, 0.6, m("ruido", escala=12.0, cantidad=0.25, dureza=0.3),
         opacidad=0.6, var=(0.15, 0.2, 4.0))
    mugre(p, 0.22)   # más mugre en las juntas
    lista.append(("Aluminio sucio", "Metal", "Aluminio con manchas mates y mugre en los rincones.", p))

    p = cp.nueva_pila()
    capa(p, "Galvanizado", "#a7a9a8", 0.42, 1.0, var=(0.18, 0.35, 5.0))
    capa(p, "Roces", "#b9bbba", 0.3, 1.0, m("textura", grunge="aranazos_direccionales", escala=40.0,
                                            cantidad=0.06, dureza=0.6), altura=0.45)
    capa(p, "Óxido blanco", "#c4c5c1", 0.8, 0.0, m("ruido", escala=3.0, cantidad=0.12, dureza=0.4,
                                                   ruido_borde=0.4), opacidad=0.5, var=(0.1, 0.1, 3.0))
    mugre(p, 0.12, opacidad=0.6)
    lista.append(("Acero galvanizado", "Metal", "Chapa galvanizada con flores de zinc y manchas blanquecinas.", p))

    p = cp.nueva_pila()
    capa(p, "Cobre", "#a8643e", 0.35, 1.0, var=(0.15, 0.25, 6.0))
    capa(p, "Cobre oscurecido", "#5a3220", 0.5, 1.0, m("ruido", escala=4.0, cantidad=0.45, dureza=0.2),
         opacidad=0.6)
    capa(p, "Pátina en manchas", "#7d8f80", 0.85, 0.0, m("ruido", escala=6.0, cantidad=0.08, dureza=0.5,
                                                         ruido_borde=0.5), opacidad=0.45, var=(0.25, 0.1, 3.0))
    # pátina con borde definido: con dureza 0,5 y ruido 0,8 era un halo verde difuso (r4-r5)
    capa(p, "Pátina", "#5f7466", 0.85, 0.0, m("huecos", cantidad=0.15, dureza=0.8, ruido_borde=0.5,
                                             escala_ruido=40.0, grunge_borde="manchas"), opacidad=0.5,
         var=(0.35, 0.1, 2.5))
    capa(p, "Cantos pulidos", "#e0a070", 0.18, 1.0, m("bordes", cantidad=0.05, dureza=0.6))
    lista.append(("Cobre con pátina", "Metal", "Cobre envejecido: pátina verde en los rincones y cantos brillantes.", p))

    p = cp.nueva_pila()
    capa(p, "Latón", "#c6a458", 0.32, 1.0, var=aranado(0.1, 0.25, 0.1))
    capa(p, "Latón apagado", "#6f5a2c", 0.5, 1.0, m("huecos", cantidad=0.4, dureza=0.3, ruido_borde=0.6,
                                                    grunge_borde="manchas", escala_ruido=40.0), opacidad=0.85)
    # el deslustre se queda donde no se frota: rincones y bajo los aros (con ruido salía un
    # estampado uniforme por toda la pared)
    capa(p, "Deslustre", "#4f4022", 0.55, 1.0, m("huecos", cantidad=0.3, dureza=0.1, ruido_borde=0.5,
                                                  grunge_borde="manchas", escala_ruido=30.0),
         canales=SIN_ALTURA, opacidad=0.5)
    mugre(p, 0.18, "#2a251c")
    capa(p, "Cantos pulidos", "#e8cf8a", 0.15, 1.0, m("bordes", cantidad=0.05, dureza=0.6))
    lista.append(("Latón gastado", "Metal", "Pomos, lámparas y herrajes: latón apagado con cantos frotados.", p))

    p = cp.nueva_pila()
    capa(p, "Bronce", "#8a6838", 0.4, 1.0, var=(0.15, 0.2, 8.0))
    capa(p, "Pátina oscura", "#2e2a22", 0.6, 0.3, m("huecos", cantidad=0.3, dureza=0.3, ruido_borde=0.5))
    capa(p, "Pátina que escurre", "#5b8f78", 0.85, 0.0, m("textura", grunge="chorretones", escala=80.0,
                                                          cantidad=0.12, dureza=0.3), opacidad=0.6,
         canales=SIN_ALTURA)
    capa(p, "Pátina verde", "#557563", 0.85, 0.0, m("huecos", cantidad=0.15, dureza=0.4, ruido_borde=0.7,
                                                    grunge_borde="manchas", escala_ruido=40.0),
         var=(0.2, 0.1, 4.0))
    capa(p, "Brillo en relieves", "#c09858", 0.25, 1.0, m("bordes", cantidad=0.06, dureza=0.5))
    lista.append(("Bronce de estatua", "Metal", "Bronce a la intemperie: pátina oscura y verde, relieves frotados.", p))

    p = cp.nueva_pila()
    capa(p, "Madera", "#8a5a32", 0.6, 0.0, altura=0.45, var={"color": 0.3, "rugosidad": 0.15, "altura": 0.25,
                                                             "escala": 40.0, "grunge": "veta_madera"})
    # el barniz solo da brillo y grosor: el color es el de la madera (si no, tapaba la veta)
    capa(p, "Barniz", "#7b4a22", 0.18, 0.0, m("bordes", cantidad=0.06, dureza=0.5, invertir=True,
                                             ruido_borde=0.6, escala_ruido=30.0, grunge_borde="aranazos_finos"),
         canales=["rugosidad", "altura"], altura=0.52, var=aranado(0.15, 0.3, 0.1))
    mugre(p, 0.15, "#2b1d12")
    polvo(p, 0.2)
    lista.append(("Madera barnizada gastada", "Madera", "Muebles viejos: barniz brillante que se va en los cantos.", p))

    p = cp.nueva_pila()
    capa(p, "Madera vieja", "#5f4c3a", 0.8, 0.0, altura=0.35, var={"color": 0.5, "rugosidad": 0.1, "altura": 0.3,
                                                                   "escala": 40.0, "grunge": "veta_madera"})
    capa(p, "Pintura blanca", "#a8a090", 0.55, 0.0, m("bordes", cantidad=0.2, dureza=0.85, invertir=True,
                                                      ruido_borde=0.8, escala_ruido=90.0, grunge_borde="desconchado"),
         altura=0.65, var=(0.06, 0.15, 15.0))
    saltados(p, 0.32, "#4f3f2f", 0.8, 0.0, altura=0.35, nombre="Desconchones", grunge="desconchado", escala=40.0,
             canto="#bdb6a6")
    mugre(p, 0.15, "#3d342a")
    lista.append(("Madera pintada desconchada", "Madera", "Puertas y contraventanas: pintura blanca que salta a trozos.", p))

    p = cp.nueva_pila()
    capa(p, "Plástico", "#d9b23a", 0.42, 0.0, var=(0.05, 0.15, 10.0))
    capa(p, "Roces", "#e9d38a", 0.7, 0.0, m("bordes", cantidad=0.06, dureza=0.4), altura=0.45)
    capa(p, "Arañazos", "#e3c766", 0.6, 0.0, m("textura", grunge="aranazos_finos", escala=30.0, cantidad=0.04,
                                               dureza=0.8), altura=0.42)
    mugre(p, 0.28, "#3a3328", opacidad=0.85)
    chorretones(p, "#5a5040", 0.1, 0.5)
    polvo(p, 0.25)
    lista.append(("Plástico amarillo sucio", "Plástico", "Cascos, carcasas y cajas de obra: roces claros y mugre.", p))

    p = cp.nueva_pila()
    capa(p, "Plástico negro", "#1e1e20", 0.2, 0.0, var=(0.08, 0.15, 10.0))
    capa(p, "Cantos blanqueados", "#85837e", 0.75, 0.0, m("bordes", cantidad=0.2, dureza=0.4, ruido_borde=0.6,
                                                         grunge_borde="aranazos_finos", escala_ruido=30.0))
    capa(p, "Roces", "#3a3a3b", 0.45, 0.0, m("textura", grunge="aranazos_direccionales", escala=40.0,
                                             cantidad=0.08, dureza=0.6), altura=0.46)
    polvo(p, 0.3, "#8a8378")
    lista.append(("Plástico negro gastado", "Plástico", "Mandos, aparatos y piezas de coche con los cantos gastados.", p))

    p = cp.nueva_pila()
    capa(p, "Goma", "#5a5a56", 0.95, 0.0, var=(0.08, 0.05, 4.0))
    capa(p, "Goma desgastada", "#55534e", 0.55, 0.0, m("bordes", cantidad=0.1, dureza=0.3))
    polvo(p, 0.45, "#8a8174")
    mugre(p, 0.15, "#5d5548", opacidad=0.7)
    lista.append(("Goma usada", "Plástico", "Neumáticos, mangueras y suelas: goma mate con polvo.", p))

    p = cp.nueva_pila()
    capa(p, "Piedra", "#8b877e", 0.85, 0.0, var={"color": 0.3, "rugosidad": 0.1, "altura": 0.4, "escala": 25.0,
                                                 "grunge": "poros"})
    capa(p, "Manchas oscuras", "#5d5a53", 0.9, 0.0, m("ruido", escala=20.0, cantidad=0.3, dureza=0.05),
         opacidad=0.7)
    capa(p, "Musgo", "#4d6b2a", 0.95, 0.0, m("direccion", eje="+Y", cantidad=0.3, dureza=0.5,
                                            ruido_borde=0.7, escala_ruido=5.0), altura=0.6,
         var={"color": 0.35, "rugosidad": 0.05, "altura": 0.3, "escala": 15.0, "grunge": "grano"})
    capa(p, "Musgo en rincones", "#3e5a24", 0.95, 0.0, m("huecos", cantidad=0.15, dureza=0.4, ruido_borde=0.6),
         var=(0.3, 0.05, 3.0))
    lista.append(("Piedra con musgo", "Piedra", "Muros, estatuas y rocas: musgo arriba y en los rincones.", p))

    p = cp.nueva_pila()
    capa(p, "Hormigón", "#9b988f", 0.9, 0.0, var={"color": 0.2, "rugosidad": 0.08, "altura": 0.35, "escala": 25.0,
                                                  "grunge": "poros"})
    chorretones(p, "#5f5b53", 0.1, 0.5)
    capa(p, "Humedad", "#6d6a63", 0.85, 0.0, m("ruido", escala=35.0, cantidad=0.3, dureza=0.2,
                                               ruido_borde=0.5), opacidad=0.8, var=(0.2, 0.1, 8.0))
    mugre(p, 0.2, "#3b3833")
    capa(p, "Cantos rozados", "#b9b5ac", 0.9, 0.0, m("bordes", cantidad=0.05, dureza=0.4, ruido_borde=0.6))
    lista.append(("Hormigón manchado", "Piedra", "Hormigón visto con manchas de humedad y cantos rozados.", p))

    p = cp.nueva_pila()
    capa(p, "Cuero", "#946a4c", 0.45, 0.0, var={"color": 0.2, "rugosidad": 0.25, "altura": 0.35, "escala": 30.0,
                                                "grunge": "piel"})
    capa(p, "Cuero gastado", "#b28c68", 0.4, 0.0,
         m("bordes", cantidad=0.12, dureza=0.3, ruido_borde=0.5, escala_ruido=2.0),
         var={"color": 0.15, "rugosidad": 0.2, "altura": 0.3, "escala": 30.0, "grunge": "piel"})
    mugre(p, 0.15, "#21150e")
    lista.append(("Cuero marrón usado", "Cuero", "Sillones, bolsos y cinturones: cuero aclarado en los roces.", p))

    p = cp.nueva_pila()
    capa(p, "Cuero negro", "#2b1f19", 0.45, 0.0, var={"color": 0.2, "rugosidad": 0.35, "altura": 0.35, "escala": 30.0,
                                                      "grunge": "piel"})
    capa(p, "Roces", "#7a604c", 0.65, 0.0, m("bordes", cantidad=0.12, dureza=0.3, ruido_borde=0.5,
                                            escala_ruido=2.0))
    polvo(p, 0.15, "#7e776d")
    lista.append(("Cuero negro gastado", "Cuero", "Chaquetas y asientos: cuero negro con roces grisáceos.", p))

    p = cp.nueva_pila()
    capa(p, "Óxido de fondo", "#5a3826", 0.85, 0.0, var=(0.3, 0.1, 4.0))
    capa(p, "Esmalte", "#c8c1b2", 0.25, 0.0, m("bordes", cantidad=0.12, dureza=0.85, invertir=True,
                                             ruido_borde=0.7, escala_ruido=40.0, grunge_borde="saltados"),
         altura=0.62, var=(0.04, 0.1, 20.0))
    saltados(p, 0.1, "#5a3a28", 0.75, 0.2, altura=0.32, oxido_alrededor="#6a4028", canto="#d4cebf")
    mugre(p, 0.12, "#4a3d2c", opacidad=0.6)
    lista.append(("Esmalte desconchado", "Otros", "Carteles, palanganas y cocinas de esmalte con saltados oxidados.", p))
    return lista


def main():
    destino = ci.CARPETA_INCLUIDOS
    os.makedirs(destino, exist_ok=True)
    nombres = set()
    for nombre, categoria, descripcion, pila in materiales():
        datos = ci.crear(pila, nombre, categoria, descripcion)
        ruta = ci.guardar(destino, datos, sobrescribir=True)
        nombres.add(os.path.basename(ruta))
        print("ok", os.path.relpath(ruta, RAIZ), len(pila["capas"]), "capas")
    for archivo in os.listdir(destino):
        if archivo.endswith(".json") and archivo not in nombres:
            print("sobra (no se borra):", archivo)
    print(len(nombres), "materiales inteligentes")


if __name__ == "__main__":
    main()
