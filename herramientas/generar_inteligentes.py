"""Genera los materiales inteligentes incluidos en scripts/materials/inteligentes/*.json.

    python3 herramientas/generar_inteligentes.py

Cada material es una pila de Capas pensada para funcionar en objetos distintos sin retocar
máscaras: solo usa generadores que se miden en fracción de superficie (bordes, huecos,
ruido) o en orientación (dirección), y tamaños en cm reales. No usa «altura», que depende
de dónde esté el origen del objeto. Las miniaturas las hace herramientas/miniaturas_inteligentes.py
en Maya.
"""

import os
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))

from materials import capas as cp  # noqa: E402
from materials import capas_inteligentes as ci  # noqa: E402

COLOR_RUG = ["color_base", "rugosidad"]


def m(generador, **kw):
    return cp.nueva_mascara(generador, **kw)


def capa(p, nombre, color, rug, metal=0.0, mascara=None, canales=None, opacidad=1.0, var=None):
    c = cp.nueva_capa(p, nombre, {"color_base": color, "rugosidad": rug, "metal": metal},
                      mascara=mascara, canales=canales, opacidad=opacidad)
    if var:
        c["variacion"] = cp.normalizar_variacion(dict(zip(("color", "rugosidad", "escala"), var)))
    return c


# ---- piezas que se repiten
def oxido(p, cantidad=0.12, generador="huecos", color="#7a4a2f", opacidad=1.0, **kw):
    kw.setdefault("ruido_borde", 0.6)
    kw.setdefault("dureza", 0.4)
    return capa(p, "Óxido", color, 0.85, 0.0, m(generador, cantidad=cantidad, **kw), opacidad=opacidad,
                var=(0.25, 0.2, 6.0))


def polvo(p, cantidad=0.25, color="#a89a80"):
    return capa(p, "Polvo", color, 0.92, 0.0, m("direccion", eje="+Y", cantidad=cantidad, dureza=0.5,
                                                ruido_borde=0.4, escala_ruido=8.0),
                canales=COLOR_RUG, opacidad=0.85, var=(0.2, 0.0, 10.0))


def mugre(p, cantidad=0.15, color="#2e2a24", opacidad=0.8):
    return capa(p, "Mugre en rincones", color, 0.9, 0.0, m("huecos", cantidad=cantidad, dureza=0.3,
                                                            ruido_borde=0.5), canales=COLOR_RUG,
                opacidad=opacidad, var=(0.3, 0.1, 5.0))


def metal_pintado(nombre, pintura, descripcion):
    p = cp.nueva_pila()
    capa(p, "Acero", "#8c8c8a", 0.42, 1.0, var=(0.12, 0.25, 4.0))
    capa(p, "Pintura", pintura, 0.45, 0.0, m("bordes", cantidad=0.07, dureza=0.6, invertir=True,
                                            ruido_borde=0.55, escala_ruido=3.0), var=(0.12, 0.2, 25.0))
    oxido(p)
    mugre(p, 0.12, opacidad=0.6)
    polvo(p)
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
    capa(p, "Acero", "#7d7b78", 0.5, 1.0, var=(0.15, 0.3, 4.0))
    oxido(p, 0.45, "ruido", escala=18.0, dureza=0.5, ruido_borde=0.5)
    capa(p, "Óxido oscuro", "#4f2a17", 0.9, 0.0, m("huecos", cantidad=0.2, dureza=0.3, ruido_borde=0.6),
         var=(0.3, 0.1, 4.0))
    polvo(p, 0.2)
    lista.append(("Acero oxidado", "Metal", "Hierro abandonado: manchas grandes de óxido y óxido oscuro en los rincones.", p))

    p = cp.nueva_pila()
    capa(p, "Hierro fundido", "#55524e", 0.55, 1.0, var=(0.1, 0.2, 3.0))
    capa(p, "Pintura negra", "#1d1d1d", 0.35, 0.0, m("bordes", cantidad=0.05, dureza=0.7, invertir=True,
                                                    ruido_borde=0.5, escala_ruido=3.0), var=(0.1, 0.25, 20.0))
    oxido(p, 0.1, color="#5a3a28", opacidad=0.85)
    polvo(p, 0.2, "#8f877a")
    lista.append(("Hierro fundido pintado de negro", "Metal", "Farolas, rejas y bancos: pintura negra satinada gastada en los cantos.", p))

    p = cp.nueva_pila()
    capa(p, "Aluminio", "#c9cacb", 0.32, 1.0, var=(0.06, 0.3, 6.0))
    capa(p, "Manchas", "#9a9690", 0.6, 0.6, m("ruido", escala=12.0, cantidad=0.25, dureza=0.3),
         opacidad=0.6, var=(0.15, 0.2, 4.0))
    mugre(p, 0.15)
    lista.append(("Aluminio sucio", "Metal", "Aluminio con manchas mates y mugre en los rincones.", p))

    p = cp.nueva_pila()
    capa(p, "Galvanizado", "#a7a9a8", 0.42, 1.0, var=(0.18, 0.35, 5.0))
    capa(p, "Óxido blanco", "#cfd0cc", 0.8, 0.0, m("ruido", escala=8.0, cantidad=0.15, dureza=0.5,
                                                   ruido_borde=0.4), opacidad=0.8, var=(0.1, 0.1, 3.0))
    mugre(p, 0.12, opacidad=0.6)
    lista.append(("Acero galvanizado", "Metal", "Chapa galvanizada con flores de zinc y manchas blanquecinas.", p))

    p = cp.nueva_pila()
    capa(p, "Cobre", "#a8643e", 0.35, 1.0, var=(0.15, 0.25, 6.0))
    capa(p, "Cobre oscurecido", "#5a3220", 0.5, 1.0, m("ruido", escala=10.0, cantidad=0.5, dureza=0.2),
         opacidad=0.85)
    capa(p, "Pátina en manchas", "#7d8f80", 0.85, 0.0, m("ruido", escala=6.0, cantidad=0.15, dureza=0.3,
                                                         ruido_borde=0.5), opacidad=0.6, var=(0.25, 0.1, 3.0))
    capa(p, "Pátina", "#7a9484", 0.85, 0.0, m("huecos", cantidad=0.25, dureza=0.2, ruido_borde=0.8,
                                             escala_ruido=3.0), opacidad=0.8, var=(0.35, 0.1, 2.5))
    capa(p, "Cantos pulidos", "#e0a070", 0.18, 1.0, m("bordes", cantidad=0.05, dureza=0.6))
    lista.append(("Cobre con pátina", "Metal", "Cobre envejecido: pátina verde en los rincones y cantos brillantes.", p))

    p = cp.nueva_pila()
    capa(p, "Latón", "#c6a458", 0.32, 1.0, var=(0.1, 0.25, 6.0))
    capa(p, "Latón apagado", "#6f5a2c", 0.5, 1.0, m("ruido", escala=9.0, cantidad=0.35, dureza=0.3),
         opacidad=0.7)
    mugre(p, 0.18, "#2a251c")
    capa(p, "Cantos pulidos", "#e8cf8a", 0.15, 1.0, m("bordes", cantidad=0.05, dureza=0.6))
    lista.append(("Latón gastado", "Metal", "Pomos, lámparas y herrajes: latón apagado con cantos frotados.", p))

    p = cp.nueva_pila()
    capa(p, "Bronce", "#8a6838", 0.4, 1.0, var=(0.15, 0.2, 8.0))
    capa(p, "Pátina oscura", "#2e2a22", 0.6, 0.3, m("huecos", cantidad=0.3, dureza=0.3, ruido_borde=0.5))
    capa(p, "Pátina verde", "#5b8f78", 0.85, 0.0, m("ruido", escala=14.0, cantidad=0.2, dureza=0.5,
                                                    ruido_borde=0.5), var=(0.2, 0.1, 4.0))
    capa(p, "Brillo en relieves", "#c09858", 0.25, 1.0, m("bordes", cantidad=0.06, dureza=0.5))
    lista.append(("Bronce de estatua", "Metal", "Bronce a la intemperie: pátina oscura y verde, relieves frotados.", p))

    p = cp.nueva_pila()
    capa(p, "Madera", "#9b6533", 0.6, 0.0, var=(0.3, 0.2, 2.5))
    capa(p, "Barniz", "#7b4a22", 0.18, 0.0, m("bordes", cantidad=0.06, dureza=0.5, invertir=True,
                                             ruido_borde=0.6, escala_ruido=2.0), var=(0.15, 0.15, 3.0))
    mugre(p, 0.15, "#2b1d12")
    polvo(p, 0.2)
    lista.append(("Madera barnizada gastada", "Madera", "Muebles viejos: barniz brillante que se va en los cantos.", p))

    p = cp.nueva_pila()
    capa(p, "Madera vieja", "#7a6650", 0.8, 0.0, var=(0.3, 0.1, 2.0))
    capa(p, "Pintura blanca", "#ddd8cc", 0.55, 0.0, m("bordes", cantidad=0.2, dureza=0.8, invertir=True,
                                                      ruido_borde=0.8, escala_ruido=6.0), var=(0.06, 0.15, 15.0))
    capa(p, "Saltados sueltos", "#7a6650", 0.8, 0.0, m("ruido", escala=4.0, cantidad=0.03, dureza=0.9,
                                                       ruido_borde=0.4))
    mugre(p, 0.15, "#3d342a")
    lista.append(("Madera pintada desconchada", "Madera", "Puertas y contraventanas: pintura blanca que salta a trozos.", p))

    p = cp.nueva_pila()
    capa(p, "Plástico", "#d9b23a", 0.42, 0.0, var=(0.05, 0.15, 10.0))
    capa(p, "Roces", "#e9d38a", 0.7, 0.0, m("bordes", cantidad=0.06, dureza=0.4, ruido_borde=0.5))
    mugre(p, 0.2, "#3a3328")
    polvo(p, 0.25)
    lista.append(("Plástico amarillo sucio", "Plástico", "Cascos, carcasas y cajas de obra: roces claros y mugre.", p))

    p = cp.nueva_pila()
    capa(p, "Plástico negro", "#1e1e20", 0.2, 0.0, var=(0.08, 0.15, 10.0))
    capa(p, "Cantos blanqueados", "#6b6a67", 0.7, 0.0, m("bordes", cantidad=0.1, dureza=0.4, ruido_borde=0.5))
    polvo(p, 0.3, "#8a8378")
    lista.append(("Plástico negro gastado", "Plástico", "Mandos, aparatos y piezas de coche con los cantos gastados.", p))

    p = cp.nueva_pila()
    capa(p, "Goma", "#363633", 0.95, 0.0, var=(0.08, 0.05, 4.0))
    capa(p, "Goma desgastada", "#46443f", 0.8, 0.0, m("bordes", cantidad=0.08, dureza=0.3))
    polvo(p, 0.45, "#8a8174")
    mugre(p, 0.15, "#5d5548", opacidad=0.7)
    lista.append(("Goma usada", "Plástico", "Neumáticos, mangueras y suelas: goma mate con polvo.", p))

    p = cp.nueva_pila()
    capa(p, "Piedra", "#8b877e", 0.85, 0.0, var=(0.3, 0.1, 8.0))
    capa(p, "Manchas oscuras", "#5d5a53", 0.9, 0.0, m("ruido", escala=20.0, cantidad=0.3, dureza=0.3),
         opacidad=0.7)
    capa(p, "Musgo", "#4d6b2a", 0.95, 0.0, m("direccion", eje="+Y", cantidad=0.3, dureza=0.5,
                                            ruido_borde=0.7, escala_ruido=5.0), var=(0.35, 0.05, 3.0))
    capa(p, "Musgo en rincones", "#3e5a24", 0.95, 0.0, m("huecos", cantidad=0.15, dureza=0.4, ruido_borde=0.6),
         var=(0.3, 0.05, 3.0))
    lista.append(("Piedra con musgo", "Piedra", "Muros, estatuas y rocas: musgo arriba y en los rincones.", p))

    p = cp.nueva_pila()
    capa(p, "Hormigón", "#9b988f", 0.9, 0.0, var=(0.2, 0.08, 30.0))
    capa(p, "Humedad", "#6d6a63", 0.85, 0.0, m("ruido", escala=35.0, cantidad=0.3, dureza=0.2,
                                               ruido_borde=0.5), opacidad=0.8, var=(0.2, 0.1, 8.0))
    mugre(p, 0.2, "#3b3833")
    capa(p, "Cantos rozados", "#b9b5ac", 0.9, 0.0, m("bordes", cantidad=0.05, dureza=0.4, ruido_borde=0.6))
    lista.append(("Hormigón manchado", "Piedra", "Hormigón visto con manchas de humedad y cantos rozados.", p))

    p = cp.nueva_pila()
    capa(p, "Cuero", "#4e2a1c", 0.55, 0.0, var=(0.2, 0.2, 2.0))
    capa(p, "Cuero gastado", "#8c5b3a", 0.7, 0.0, m("bordes", cantidad=0.1, dureza=0.3, ruido_borde=0.5,
                                                    escala_ruido=2.0))
    mugre(p, 0.15, "#21150e")
    lista.append(("Cuero marrón usado", "Cuero", "Sillones, bolsos y cinturones: cuero aclarado en los roces.", p))

    p = cp.nueva_pila()
    capa(p, "Cuero negro", "#2b1f19", 0.5, 0.0, var=(0.15, 0.3, 2.0))
    capa(p, "Roces", "#7a604c", 0.65, 0.0, m("bordes", cantidad=0.12, dureza=0.3, ruido_borde=0.5,
                                            escala_ruido=2.0))
    polvo(p, 0.15, "#7e776d")
    lista.append(("Cuero negro gastado", "Cuero", "Chaquetas y asientos: cuero negro con roces grisáceos.", p))

    p = cp.nueva_pila()
    capa(p, "Óxido de fondo", "#5a3826", 0.85, 0.0, var=(0.3, 0.1, 4.0))
    capa(p, "Esmalte", "#d6d0c3", 0.25, 0.0, m("bordes", cantidad=0.12, dureza=0.85, invertir=True,
                                             ruido_borde=0.7, escala_ruido=3.0), var=(0.04, 0.1, 20.0))
    capa(p, "Saltados", "#4a3a30", 0.6, 0.3, m("ruido", escala=3.0, cantidad=0.07, dureza=0.9,
                                              ruido_borde=0.5), var=(0.4, 0.2, 1.5))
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
