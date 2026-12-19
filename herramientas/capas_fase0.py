"""Fase 0 de la pestaña Capas: pruebas de viabilidad en Maya, sin interfaz.

    /Applications/Autodesk/maya2027/Maya.app/Contents/bin/mayapy herramientas/capas_fase0.py <carpeta_salida>

No usa nada del plugin: solo comprueba que las piezas de Maya y Arnold en las que se
apoyará Capas funcionan como esperamos. Con un bidón de prueba hace cinco pruebas:

  1. Red de capas: aiLayerRgba / aiLayerFloat con máscaras (aiCurvature, aiAmbientOcclusion,
     aiStateVector) conectados a un openPBRSurface. Render de Arnold «vivo».
  2. Horneado de la pila: arnoldRenderToTexture con un aiFlat de sustitución, por canal
     (color base, rugosidad, metal), sin tocar la red. Tiempos a 1K, 2K y 4K.
  3. Mapas de malla con Arnold: curvatura, oclusión y dirección horneadas.
  4. Transfer Maps (surfaceSampler): normal de alta a baja poligonización.
  5. Material horneado: openPBRSurface con las texturas horneadas. Render «horneado» y
     comparación con el vivo (lo que verá el visor tiene que parecerse al render).

Deja en la carpeta de salida los PNG para mirarlos, las texturas y ``informe.json``.
Termina con «RESULTADO: OK» o con la lista de fallos.
"""

import glob
import math
import json
import os
import struct
import sys
import time
import traceback
import zlib

fallos = []
avisos = []
informe = {"pruebas": {}, "tiempos": {}, "atributos_que_faltan": []}


def comprobar(condicion, texto):
    print(("  ok    " if condicion else "  FALLO ") + texto, flush=True)
    if not condicion:
        fallos.append(texto)
    return condicion


def avisar(texto):
    print("  aviso " + texto, flush=True)
    avisos.append(texto)


# ---------------------------------------------------------------- utilidades

def poner(cmds, nodo, atributo, *valor, **opciones):
    """setAttr que no se rompe si el atributo no existe: lo apunta en el informe."""
    if not cmds.attributeQuery(atributo, node=nodo, exists=True):
        informe["atributos_que_faltan"].append("{}.{}".format(cmds.nodeType(nodo), atributo))
        avisar("no existe {}.{}".format(cmds.nodeType(nodo), atributo))
        return False
    cmds.setAttr(nodo + "." + atributo, *valor, **opciones)
    return True


def conectar(cmds, origen, destino):
    try:
        cmds.connectAttr(origen, destino, force=True)
        return True
    except Exception as error:
        informe["atributos_que_faltan"].append("{} -> {}".format(origen, destino))
        avisar("no se pudo conectar {} -> {} ({})".format(origen, destino, error))
        return False


def enum(cmds, nodo, atributo, texto):
    """Pone un enum por su nombre (los índices cambian entre versiones de MtoA)."""
    try:
        lista = cmds.attributeQuery(atributo, node=nodo, listEnum=True)[0].split(":")
    except Exception:
        avisar("{}.{} no es un enum".format(nodo, atributo))
        return False
    nombres = [n.split("=")[0] for n in lista]
    if texto not in nombres:
        avisar("{}.{} no tiene «{}» (tiene {})".format(cmds.nodeType(nodo), atributo, texto, nombres))
        return False
    cmds.setAttr(nodo + "." + atributo, nombres.index(texto))
    return True


def pixeles_png(ruta):
    """(r, g, b) medios y lista de rojos de un PNG de 8 bits, sin Pillow."""
    with open(ruta, "rb") as f:
        datos = f.read()
    pos, idat, ancho, alto, canales = 8, b"", 0, 0, 4
    while pos < len(datos):
        largo, tipo = struct.unpack(">I4s", datos[pos:pos + 8])
        cuerpo = datos[pos + 8:pos + 8 + largo]
        if tipo == b"IHDR":
            ancho, alto, bits, color = struct.unpack(">IIBB", cuerpo[:10])
            if bits != 8:
                raise ValueError("PNG de {} bits".format(bits))
            canales = {0: 1, 2: 3, 4: 2, 6: 4}[color]
        elif tipo == b"IDAT":
            idat += cuerpo
        pos += 12 + largo
    crudo = zlib.decompress(idat)
    fila = ancho * canales
    anterior = bytearray(fila)
    filas = []
    for y in range(alto):
        filtro = crudo[y * (fila + 1)]
        linea = bytearray(crudo[y * (fila + 1) + 1:(y + 1) * (fila + 1)])
        for x in range(fila):
            a = linea[x - canales] if x >= canales else 0
            b = anterior[x]
            c = anterior[x - canales] if x >= canales else 0
            if filtro == 1:
                linea[x] = (linea[x] + a) & 255
            elif filtro == 2:
                linea[x] = (linea[x] + b) & 255
            elif filtro == 3:
                linea[x] = (linea[x] + (a + b) // 2) & 255
            elif filtro == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                linea[x] = (linea[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        filas.append(bytes(linea))
        anterior = linea
    rgb = []
    for linea in filas:
        for x in range(0, fila, canales):
            rgb.append(tuple(linea[x:x + 3]) if canales >= 3 else (linea[x],) * 3)
    return rgb, ancho, alto


def diferencia_media(ruta_a, ruta_b, caja=None):
    """Diferencia media por canal (0-255). ``caja`` = (x, y, ancho, alto) para medir solo
    una zona (el objeto ocupa poco cuadro y el fondo diluye la diferencia)."""
    a, ancho, _ = pixeles_png(ruta_a)
    b, _, _ = pixeles_png(ruta_b)
    if caja:
        x0, y0, w, h = caja
        indices = [y * ancho + x for y in range(y0, y0 + h) for x in range(x0, x0 + w)]
        a = [a[i] for i in indices]
        b = [b[i] for i in indices]
    total = sum(abs(x - y) for pa, pb in zip(a, b) for x, y in zip(pa, pb))
    return total / float(len(a) * 3)


def desviacion(ruta):
    rgb, _, _ = pixeles_png(ruta)
    valores = [sum(p) / 3.0 for p in rgb]
    media = sum(valores) / len(valores)
    return (sum((v - media) ** 2 for v in valores) / len(valores)) ** 0.5, media


def exr_a_png(ruta_exr, ruta_png):
    """Copia visible de una textura horneada (sin Pillow, con MImage de Maya)."""
    try:
        from maya import OpenMaya as om
        imagen = om.MImage()
        imagen.readFromFile(ruta_exr)
        imagen.writeToFile(ruta_png, "png")
        return os.path.exists(ruta_png)
    except Exception as error:
        avisar("no se pudo pasar {} a PNG ({})".format(os.path.basename(ruta_exr), error))
        return False


# ---------------------------------------------------------------- escena

def crear_bidon(cmds):
    """Bidón de 60 x 90 cm con dos aros en relieve y borde de tapa (bordes y huecos claros)."""
    bidon = cmds.polyCylinder(name="bidon", radius=30, height=90, subdivisionsX=64,
                              subdivisionsY=45, subdivisionsZ=3)[0]
    cmds.setAttr(bidon + ".translateY", 45)
    cmds.makeIdentity(bidon, apply=True, translate=True)
    vertices = cmds.ls(bidon + ".vtx[*]", flatten=True)
    for v in vertices:
        x, y, z = cmds.pointPosition(v, world=True)
        radio = (x * x + z * z) ** 0.5
        if radio < 29.0:
            continue  # tapas
        aro = any(abs(y - altura) < 1.5 for altura in (30.0, 60.0))
        borde = y > 88.5 or y < 1.5
        if aro or borde:
            factor = 1.06 if aro else 1.03
            cmds.xform(v, worldSpace=True, translation=(x * factor, y, z * factor))
    cmds.polySoftEdge(bidon, angle=20)  # aros con arista dura: la curvatura los tiene que ver
    cmds.delete(bidon, constructionHistory=True)
    return bidon


def _uv_sin_solapes(cmds, t):
    """UV automáticas repartidas sin solaparse (hornear y calibrar las necesitan así)."""
    cmds.polyAutoProjection(t + ".f[*]", layoutMethod=0, projectBothDirections=False, insertBeforeDeformers=True,
                            createNewMap=False, layout=2, scaleMode=1, optimize=1, planes=6, percentageSpace=0.4,
                            worldSpace=False, constructionHistory=False)


def crear_taquilla(cmds, x=0.0):
    """Taquilla de 50 x 180 x 45 cm con la puerta rehundida en un marco."""
    t = cmds.polyCube(name="taquilla", width=50, height=180, depth=45, subdivisionsX=1, subdivisionsY=1,
                      subdivisionsZ=1)[0]
    cmds.setAttr(t + ".translateY", 90)
    cmds.makeIdentity(t, apply=True, translate=True)
    # cara delantera (+Z): marco de 3 cm, puerta 1 cm hacia dentro y su hoja 0,6 cm hacia
    # fuera con un canto de 1 cm (bordes y ranuras de verdad para las máscaras)
    frente = [f for f in cmds.ls(t + ".f[*]", flatten=True)
              if float(cmds.polyInfo(f, faceNormals=True)[0].split()[-1]) > 0.99]
    cmds.polyExtrudeFacet(frente, offset=3.0, constructionHistory=False)
    cmds.polyExtrudeFacet(frente, localTranslateZ=-1.0, constructionHistory=False)
    cmds.polyExtrudeFacet(frente, offset=1.0, constructionHistory=False)
    cmds.polyExtrudeFacet(frente, localTranslateZ=0.6, constructionHistory=False)
    cmds.polySoftEdge(t, angle=20)
    cmds.delete(t, constructionHistory=True)
    _uv_sin_solapes(cmds, t)
    cmds.delete(t, constructionHistory=True)
    cmds.setAttr(t + ".translateX", x)
    return t


def crear_farola(cmds, x=0.0):
    """Farola de 4 m: base con moldura, fuste, anillos y farol arriba (una sola malla)."""
    piezas = []
    base = cmds.polyCylinder(radius=18, height=30, subdivisionsX=32, subdivisionsY=3, subdivisionsZ=1)[0]
    cmds.move(0, 15, 0, base)
    piezas.append(base)
    moldura = cmds.polyTorus(radius=16, sectionRadius=3, subdivisionsX=32, subdivisionsY=12)[0]
    cmds.move(0, 30, 0, moldura)
    piezas.append(moldura)
    fuste = cmds.polyCylinder(radius=7, height=320, subdivisionsX=24, subdivisionsY=8, subdivisionsZ=1)[0]
    cmds.move(0, 190, 0, fuste)
    piezas.append(fuste)
    for altura in (120.0, 300.0):
        anillo = cmds.polyTorus(radius=7.5, sectionRadius=1.5, subdivisionsX=24, subdivisionsY=8)[0]
        cmds.move(0, altura, 0, anillo)
        piezas.append(anillo)
    farol = cmds.polyCylinder(radius=22, height=40, subdivisionsX=6, subdivisionsY=1, subdivisionsZ=1)[0]
    cmds.move(0, 370, 0, farol)
    piezas.append(farol)
    tejado = cmds.polyCone(radius=30, height=25, subdivisionsX=6)[0]
    cmds.move(0, 402, 0, tejado)
    piezas.append(tejado)
    t = cmds.polyUnite(piezas, name="farola", constructionHistory=False)[0]
    cmds.polySoftEdge(t, angle=20)
    cmds.delete(t, constructionHistory=True)
    _uv_sin_solapes(cmds, t)
    cmds.delete(t, constructionHistory=True)
    cmds.setAttr(t + ".translateX", x)
    return t


def crear_alta(cmds, bidon):
    """Versión de alta poligonización con abolladuras, para Transfer Maps."""
    alta = cmds.duplicate(bidon, name="bidon_alta")[0]
    cmds.polySmooth(alta, divisions=2)
    cmds.delete(alta, constructionHistory=True)
    vertices = cmds.ls(alta + ".vtx[*]", flatten=True)
    for i, v in enumerate(vertices):
        x, y, z = cmds.pointPosition(v, world=True)
        radio = (x * x + z * z) ** 0.5
        if radio < 29.0 or radio > 30.5:
            continue
        # abolladuras: dos huecos suaves deterministas
        for (cy, ang) in ((20.0, 0.6), (70.0, 2.4)):
            a = math.atan2(z, x)
            d = ((y - cy) / 8.0) ** 2 + ((a - ang) / 0.25) ** 2
            if d < 1.0:
                hundir = 1.0 - 0.04 * (1.0 - d)
                cmds.xform(v, worldSpace=True, translation=(x * hundir, y, z * hundir))
    cmds.setAttr(alta + ".visibility", 0)
    return alta


def preparar_render(cmds, carpeta):
    cmds.setAttr("defaultRenderGlobals.currentRenderer", "arnold", type="string")
    import mtoa.core
    mtoa.core.createOptions()
    cmds.setAttr("defaultArnoldDriver.ai_translator", "png", type="string")
    cmds.setAttr("defaultArnoldRenderOptions.AASamples", 3)
    cmds.setAttr("defaultResolution.width", 480)
    cmds.setAttr("defaultResolution.height", 480)
    cmds.setAttr("defaultResolution.deviceAspectRatio", 1.0)
    camara, forma = cmds.camera(name="cam_bidon")
    cmds.setAttr(camara + ".translate", 140, 110, 160, type="double3")
    cmds.setAttr(camara + ".rotate", -20, 41, 0, type="double3")
    cmds.setAttr(forma + ".focalLength", 50)
    cielo = cmds.shadingNode("aiSkyDomeLight", asLight=True, name="cielo")
    cmds.setAttr(cielo + ".intensity", 0.6)
    luz = cmds.directionalLight(name="sol")
    sol = cmds.listRelatives(luz, parent=True)[0]
    cmds.setAttr(sol + ".rotate", -40, 30, 0, type="double3")
    cmds.setAttr(luz + ".intensity", 2.5)
    suelo = cmds.polyPlane(name="suelo", width=600, height=600)[0]
    gris = cmds.shadingNode("openPBRSurface", asShader=True, name="suelo_mat")
    poner(cmds, gris, "baseColor", 0.35, 0.35, 0.35, type="double3")
    asignar(cmds, suelo, gris)
    return camara


def render(cmds, camara, carpeta, nombre):
    prefijo = os.path.join(carpeta, nombre)
    for viejo in glob.glob(prefijo + "*.png"):
        os.remove(viejo)
    cmds.setAttr("defaultArnoldDriver.prefix", prefijo, type="string")
    inicio = time.time()
    cmds.arnoldRender(width=480, height=480, camera=camara, batch=True)
    informe["tiempos"]["render_" + nombre] = round(time.time() - inicio, 2)
    hechos = sorted(glob.glob(prefijo + "*.png"))
    if not hechos:
        return None
    final = os.path.join(carpeta, nombre + ".png")
    if hechos[-1] != final:
        os.replace(hechos[-1], final)
    return final


def asignar(cmds, objeto, material):
    grupo = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=material + "SG")
    cmds.connectAttr(material + ".outColor", grupo + ".surfaceShader", force=True)
    cmds.sets(objeto, edit=True, forceElement=grupo)
    return grupo


# ---------------------------------------------------------------- 1. red de capas

def acotar(cmds, origen, nombre):
    """Máscara entre 0 y 1. aiRange no acota: con mix > 1 las capas se extrapolan (sonda 3, caso 12)."""
    c = cmds.shadingNode("aiClamp", asUtility=True, name=nombre)
    enum(cmds, c, "mode", "scalar")
    poner(cmds, c, "min", 0.0)
    poner(cmds, c, "max", 1.0)
    conectar(cmds, origen, c + ".input")
    return c


def crear_mascaras(cmds):
    """Los tres generadores de máscara del bidón, cada uno pasando por un aiRange."""
    m = {}
    curv = cmds.shadingNode("aiCurvature", asUtility=True, name="gen_bordes")
    enum(cmds, curv, "output", "convex")
    poner(cmds, curv, "radius", 2.5)
    poner(cmds, curv, "samples", 6)
    bordes = cmds.shadingNode("aiRange", asUtility=True, name="filtro_bordes")
    conectar(cmds, curv + ".outColor", bordes + ".input")
    poner(cmds, bordes, "inputMin", 0.15)
    poner(cmds, bordes, "inputMax", 0.45)
    m["bordes"] = (curv, acotar(cmds, bordes + ".outColor", "acotar_bordes"))

    ao = cmds.shadingNode("aiAmbientOcclusion", asUtility=True, name="gen_huecos")
    poner(cmds, ao, "falloff", 0.6)
    poner(cmds, ao, "farClip", 12.0)
    poner(cmds, ao, "samples", 6)
    huecos = cmds.shadingNode("aiRange", asUtility=True, name="filtro_huecos")
    conectar(cmds, ao + ".outColor", huecos + ".input")
    # AO: blanco = expuesto. Invertido y apretado: 1 en los huecos.
    poner(cmds, huecos, "inputMin", 0.55)
    poner(cmds, huecos, "inputMax", 0.95)
    poner(cmds, huecos, "outputMin", 1.0)
    poner(cmds, huecos, "outputMax", 0.0)
    m["huecos"] = (ao, acotar(cmds, huecos + ".outColor", "acotar_huecos"))

    estado = cmds.shadingNode("aiStateVector", asUtility=True, name="gen_direccion")
    enum(cmds, estado, "variable", "N")
    arriba = cmds.shadingNode("aiRange", asUtility=True, name="filtro_arriba")
    conectar(cmds, estado + ".outValueY", arriba + ".inputR")
    conectar(cmds, estado + ".outValueY", arriba + ".inputG")
    conectar(cmds, estado + ".outValueY", arriba + ".inputB")
    poner(cmds, arriba, "inputMin", 0.6)
    poner(cmds, arriba, "inputMax", 0.95)
    m["arriba"] = (estado, acotar(cmds, arriba + ".outColor", "acotar_arriba"))
    return m


CAPAS = [
    # nombre, color, rugosidad, metal, máscara (None = toda la superficie)
    ("acero", (0.55, 0.56, 0.58), 0.35, 1.0, None),
    ("pintura_roja", (0.45, 0.04, 0.03), 0.45, 0.0, "pintura"),
    ("oxido", (0.30, 0.11, 0.04), 0.85, 0.0, "huecos"),
    ("polvo", (0.55, 0.50, 0.42), 0.95, 0.0, "arriba"),
]


def crear_pila(cmds, mascaras):
    """Compone por canal: un aiLayerRgba para el color y aiLayerFloat para rugosidad y metal."""
    # pintura = todo menos los bordes gastados
    pintura = cmds.shadingNode("aiRange", asUtility=True, name="filtro_pintura")
    conectar(cmds, mascaras["bordes"][1] + ".outColor", pintura + ".input")
    poner(cmds, pintura, "outputMin", 1.0)
    poner(cmds, pintura, "outputMax", 0.0)
    fuentes = {"pintura": pintura + ".outColorR",
               "huecos": mascaras["huecos"][1] + ".outColorR",
               "arriba": mascaras["arriba"][1] + ".outColorR"}
    color = cmds.shadingNode("aiLayerRgba", asUtility=True, name="CP_color_base")
    rug = cmds.shadingNode("aiLayerFloat", asUtility=True, name="CP_rugosidad")
    metal = cmds.shadingNode("aiLayerFloat", asUtility=True, name="CP_metal")
    for i, (nombre, c, r, m, mascara) in enumerate(CAPAS, start=1):
        for nodo in (color, rug, metal):
            poner(cmds, nodo, "enable{}".format(i), True)
            poner(cmds, nodo, "name{}".format(i), nombre, type="string")
        poner(cmds, color, "input{}".format(i), *c, type="double3")
        # Lección de la sonda: aunque Maya diga que inputNA vale 1, si no se pone a mano
        # MtoA no lo exporta y la operación «over» no deja ver la capa.
        poner(cmds, color, "input{}A".format(i), 1.0)
        # Sondas 1-3: «over» no deja ver la capa en MtoA 5.6; «overwrite» mezcla
        # exactamente como lerp(debajo, capa, mix), igual que aiLayerFloat.
        enum(cmds, color, "operation{}".format(i), "overwrite")
        poner(cmds, rug, "input{}".format(i), r)
        poner(cmds, metal, "input{}".format(i), m)
        if mascara:
            for nodo in (color, rug, metal):
                conectar(cmds, fuentes[mascara], "{}.mix{}".format(nodo, i))
        else:
            for nodo in (color, rug, metal):
                poner(cmds, nodo, "mix{}".format(i), 1.0)
    return {"color_base": (color, "outColor", "rgb"),
            "rugosidad": (rug, "outValue", "float"),
            "metal": (metal, "outValue", "float")}


def material_vivo(cmds, canales):
    mat = cmds.shadingNode("openPBRSurface", asShader=True, name="CP_bidon_vivo")
    conectar(cmds, canales["color_base"][0] + ".outColor", mat + ".baseColor")
    conectar(cmds, canales["rugosidad"][0] + ".outValue", mat + ".specularRoughness")
    conectar(cmds, canales["metal"][0] + ".outValue", mat + ".baseMetalness")
    return mat


# ---------------------------------------------------------------- 2-3. horneado con Arnold

def hornear(cmds, objeto, salida, origen, tipo, resolucion, nombre):
    """Hornea una salida de la red con un aiFlat de sustitución. Devuelve (exr, segundos)."""
    plano = cmds.shadingNode("aiFlat", asShader=True, name="hornear_" + nombre)
    if tipo == "rgb":
        conectar(cmds, origen, plano + ".color")
    else:
        for c in "RGB":
            conectar(cmds, origen, plano + ".color" + c)
    carpeta = os.path.join(salida, "horneado", "{}_{}".format(nombre, resolucion))
    os.makedirs(carpeta, exist_ok=True)
    for viejo in glob.glob(os.path.join(carpeta, "*")):
        os.remove(viejo)
    cmds.select(objeto, replace=True)
    inicio = time.time()
    cmds.arnoldRenderToTexture(folder=carpeta, shader=plano, resolution=resolucion,
                               aa_samples=3, normal_offset=0.1, extend_edges=True)
    segundos = round(time.time() - inicio, 2)
    cmds.delete(plano)
    hechos = sorted(glob.glob(os.path.join(carpeta, "*.exr")))
    return (hechos[-1] if hechos else None), segundos


# ---------------------------------------------------------------- pruebas

def prueba_red(cmds, bidon, camara, salida):
    print("\n1. Red de capas en vivo")
    mascaras = crear_mascaras(cmds)
    canales = crear_pila(cmds, mascaras)
    mat = material_vivo(cmds, canales)
    asignar(cmds, bidon, mat)
    ruta = render(cmds, camara, salida, "1_vivo")
    ok = comprobar(ruta is not None, "Arnold renderiza la red de capas")
    nodos = [canales[c][0] for c in ("color_base", "rugosidad", "metal")]

    def solo(capas_encendidas, nombre):
        for nodo in nodos:
            for i in range(1, len(CAPAS) + 1):
                poner(cmds, nodo, "enable{}".format(i), i in capas_encendidas)
        r = render(cmds, camara, salida, nombre)
        for nodo in nodos:
            for i in range(1, len(CAPAS) + 1):
                poner(cmds, nodo, "enable{}".format(i), True)
        return r

    ruta_acero = solo({1}, "1_solo_acero")
    ruta_pintura = solo({1, 2}, "1_acero_y_pintura")
    if ok and ruta_acero and ruta_pintura:
        d_pintura = diferencia_media(ruta_acero, ruta_pintura)
        d_resto = diferencia_media(ruta_pintura, ruta)
        informe["pruebas"]["diferencia_capas"] = {"pintura_sobre_acero": round(d_pintura, 2),
                                                  "oxido_y_polvo_sobre_pintura": round(d_resto, 2)}
        comprobar(d_pintura > 5.0, "la capa de pintura se ve sobre el acero (diferencia {:.2f})".format(d_pintura))
        comprobar(d_resto > 2.0, "el óxido y el polvo se ven sobre la pintura (diferencia {:.2f})".format(d_resto))
        rgb, _, _ = pixeles_png(ruta_pintura)
        rojos = sum(1 for r, g, b in rgb if r > g * 1.6 and r > 30) / float(len(rgb))
        comprobar(rojos > 0.05, "hay pintura roja en la imagen ({:.0%} de píxeles)".format(rojos))
    informe["pruebas"]["red"] = {"vivo": ruta, "solo_acero": ruta_acero, "acero_y_pintura": ruta_pintura}
    return mascaras, canales, mat


def prueba_horneado_pila(cmds, bidon, canales, salida):
    print("\n2. Horneado de la pila por canal (aiFlat de sustitución)")
    resultado = {}
    resoluciones = [int(r) for r in os.environ.get("CAPAS_RES", "1024,2048,4096").split(",")]
    for res in resoluciones:
        exr, seg = hornear(cmds, bidon, salida, canales["color_base"][0] + ".outColor", "rgb", res,
                           "color_base")
        informe["tiempos"]["hornear_color_{}".format(res)] = seg
        comprobar(exr is not None, "color base a {}: {} s".format(res, seg))
        resultado["color_base_{}".format(res)] = exr
    for canal in ("rugosidad", "metal"):
        nodo, salida_attr, tipo = canales[canal]
        exr, seg = hornear(cmds, bidon, salida, nodo + "." + salida_attr, tipo, 1024, canal)
        informe["tiempos"]["hornear_{}_1024".format(canal)] = seg
        comprobar(exr is not None, "{} a 1024: {} s".format(canal, seg))
        resultado["{}_1024".format(canal)] = exr
    for nombre, exr in resultado.items():
        if exr:
            exr_a_png(exr, os.path.join(salida, "2_" + nombre + ".png"))
    png = os.path.join(salida, "2_color_base_1024.png")
    if os.path.exists(png):
        d, _ = desviacion(png)
        comprobar(d > 10, "la textura de color horneada tiene las capas, no es plana (desviación {:.1f})".format(d))
    # la red sigue igual después de hornear
    conexiones = cmds.listConnections("CP_bidon_vivo.baseColor", source=True) or []
    comprobar("CP_color_base" in conexiones, "la red del material vivo no se ha tocado al hornear")
    informe["pruebas"]["horneado_pila"] = resultado
    return resultado


def prueba_mapas_malla(cmds, bidon, mascaras, salida):
    print("\n3. Mapas de malla con Arnold (curvatura, oclusión, dirección)")
    resultado = {}
    for nombre, (generador, _) in mascaras.items():
        origen = generador + (".outValueY" if nombre == "arriba" else ".outColor")
        tipo = "float" if nombre == "arriba" else "rgb"
        exr, seg = hornear(cmds, bidon, salida, origen, tipo, 1024, "malla_" + nombre)
        informe["tiempos"]["hornear_malla_{}_1024".format(nombre)] = seg
        comprobar(exr is not None, "mapa {} a 1024: {} s".format(nombre, seg))
        resultado[nombre] = exr
        if exr:
            exr_a_png(exr, os.path.join(salida, "3_malla_" + nombre + ".png"))
    informe["pruebas"]["mapas_malla"] = resultado


def prueba_transfer_maps(cmds, bidon, alta, salida):
    print("\n4. Transfer Maps (surfaceSampler): normal de alta a baja")
    forma_baja = cmds.listRelatives(bidon, shapes=True, fullPath=False)[0]
    forma_alta = cmds.listRelatives(alta, shapes=True, fullPath=False)[0]
    ruta = os.path.join(salida, "4_normal_transfer")
    inicio = time.time()
    try:
        cmds.surfaceSampler(target=forma_baja, uvSet="map1", searchOffset=0.0, maxSearchDistance=4.0,
                            searchCage="", source=forma_alta, mapOutput="normal", mapWidth=1024,
                            mapHeight=1024, max=1, mapSpace="tangent", mapMaterials=True, shadows=False,
                            filename=ruta, fileFormat="png", superSampling=1, filterType=0,
                            filterSize=3.0, overscan=2, searchMethod=0, useGeometryNormals=True,
                            ignoreMirroredFaces=False, flipU=False, flipV=False)
    except Exception as error:
        avisar("surfaceSampler falló: {}".format(error))
    seg = round(time.time() - inicio, 2)
    informe["tiempos"]["transfer_normal_1024"] = seg
    hechos = glob.glob(ruta + "*")
    comprobar(bool(hechos), "normal de alta a baja a 1024: {} s".format(seg))
    informe["pruebas"]["transfer_maps"] = hechos


def prueba_material_horneado(cmds, bidon, camara, horneado, salida):
    print("\n5. Material horneado frente a vivo")
    if not (horneado.get("color_base_1024") and horneado.get("rugosidad_1024")):
        comprobar(False, "faltan texturas horneadas para montar el material horneado")
        return
    espacio = cmds.colorManagementPrefs(query=True, renderingSpaceName=True)
    mat = cmds.shadingNode("openPBRSurface", asShader=True, name="CP_bidon_horneado")

    def archivo(ruta, nombre, crudo):
        f = cmds.shadingNode("file", asTexture=True, isColorManaged=True, name=nombre)
        cmds.setAttr(f + ".fileTextureName", ruta, type="string")
        cmds.setAttr(f + ".colorSpace", "Raw" if crudo else espacio, type="string")
        return f

    c = archivo(horneado["color_base_1024"], "tex_color_base", False)
    conectar(cmds, c + ".outColor", mat + ".baseColor")
    r = archivo(horneado["rugosidad_1024"], "tex_rugosidad", True)
    conectar(cmds, r + ".outColorR", mat + ".specularRoughness")
    if horneado.get("metal_1024"):
        m = archivo(horneado["metal_1024"], "tex_metal", True)
        conectar(cmds, m + ".outColorR", mat + ".baseMetalness")
    asignar(cmds, bidon, mat)
    ruta = render(cmds, camara, salida, "5_horneado")
    vivo = informe["pruebas"].get("red", {}).get("vivo")
    if comprobar(ruta is not None, "Arnold renderiza el material horneado") and vivo:
        dif = diferencia_media(vivo, ruta)
        informe["pruebas"]["diferencia_vivo_horneado"] = round(dif, 2)
        comprobar(dif < 6.0, "horneado parecido al vivo (diferencia media {:.2f} de 255)".format(dif))


def main():
    salida = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "capas_fase0")
    os.makedirs(salida, exist_ok=True)
    import maya.standalone
    maya.standalone.initialize(name="python")
    from maya import cmds
    version = cmds.about(version=True)
    print("Maya", version, "-", cmds.about(operatingSystem=True))
    informe["maya"] = version
    try:
        cmds.loadPlugin("mtoa", quiet=True)
        informe["mtoa"] = cmds.pluginInfo("mtoa", query=True, version=True)
        print("MtoA", informe["mtoa"])
        cmds.file(new=True, force=True)
        bidon = crear_bidon(cmds)
        alta = crear_alta(cmds, bidon)
        camara = preparar_render(cmds, salida)
        pasos = [
            ("red", lambda: prueba_red(cmds, bidon, camara, salida)),
        ]
        mascaras, canales, _ = pasos[0][1]()
        horneado = {}
        for nombre, paso in (
                ("horneado_pila", lambda: prueba_horneado_pila(cmds, bidon, canales, salida)),
                ("mapas_malla", lambda: prueba_mapas_malla(cmds, bidon, mascaras, salida)),
                ("transfer_maps", lambda: prueba_transfer_maps(cmds, bidon, alta, salida)),
        ):
            try:
                r = paso()
                if nombre == "horneado_pila":
                    horneado = r or {}
            except Exception:
                traceback.print_exc()
                fallos.append("excepción en " + nombre)
        try:
            prueba_material_horneado(cmds, bidon, camara, horneado, salida)
        except Exception:
            traceback.print_exc()
            fallos.append("excepción en material horneado")
        cmds.file(rename=os.path.join(salida, "capas_fase0.ma"))
        cmds.file(save=True, type="mayaAscii")
    except Exception:
        traceback.print_exc()
        fallos.append("excepción inesperada")
    informe["fallos"] = fallos
    informe["avisos"] = avisos
    with open(os.path.join(salida, "informe.json"), "w") as f:
        json.dump(informe, f, indent=2, ensure_ascii=False)
    print()
    if avisos:
        print("AVISOS:\n - " + "\n - ".join(avisos))
    print("TIEMPOS:", json.dumps(informe["tiempos"], ensure_ascii=False))
    print("RESULTADO: OK" if not fallos else "RESULTADO: {} FALLOS\n - ".format(len(fallos)) + "\n - ".join(fallos))
    sys.stdout.flush()
    os._exit(0 if not fallos else 1)


if __name__ == "__main__":
    main()
