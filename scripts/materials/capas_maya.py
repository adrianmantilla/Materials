"""Compilador de la pestaña Capas: pila (JSON) -> nodos de Arnold en la escena.

La pila se guarda en el transform del objeto (atributo ``materialsCapas``). Cada vez que
cambia, :func:`compilar` borra la red anterior y la vuelve a crear entera, así que nadie
tiene que editar nodos a mano y «Reconstruir» arregla cualquier red rota.

Red que se crea (prefijo ``CP_``)::

    openPBRSurface CP_<objeto>          material del objeto entero
      baseColor          <- aiLayerRgba  CP_<objeto>_color_base[_2…]
      specularRoughness  <- aiLayerFloat CP_<objeto>_rugosidad[_2…]
      baseMetalness      <- aiLayerFloat CP_<objeto>_metal[_2…]
    cada capa con máscara: generador -> aiRange -> aiClamp -> mixN de cada canal

Reglas que salieron de la fase 0 (MtoA 5.6, Arnold 7.5), no cambiarlas sin probar en Maya:
- operación «overwrite» en aiLayerRgba (= lerp por mix); con «over» la capa no se ve.
- toda máscara acaba en un aiClamp 0..1: aiRange no acota y un mix > 1 extrapola.
- se escriben siempre todos los atributos de cada hueco (enable, input, input A, mix,
  operation): por defecto vienen huecos apagados y mix a 0.

Los UUID de todos los nodos creados se guardan en el objeto (``materialsCapasRed``), para
poder borrarlos aunque se renombren y sin tocar nada más de la escena.
"""

import json

from maya import cmds

from materials import capas as cp
from materials import capas_grunge as cg

ATTR_PILA = "materialsCapas"
ATTR_RED = "materialsCapasRed"
ATTR_ANTES = "materialsCapasAntes"   # UUID del shadingEngine que tenía el objeto antes de las capas
ATTR_HORNEADO = "materialsCapasHorneado"   # JSON: nodos del material horneado, huella, archivos
PREFIJO = "CP_"
OPERACION = "overwrite"
INDICE_N = None  # se calcula la primera vez (índice de «N» en aiStateVector.variable)



# ---------------------------------------------------------------- utilidades

def _nombre(objeto):
    corto = objeto.split("|")[-1].split(":")[-1]
    return PREFIJO + corto


def _transform(objeto):
    if cmds.nodeType(objeto) == "transform":
        return objeto
    padres = cmds.listRelatives(objeto, parent=True, fullPath=True) or []
    if not padres:
        raise cp.ErrorPila("{} no es un objeto".format(objeto))
    return padres[0]


def _enum(nodo, atributo, texto):
    """Pone un enum por su nombre (los índices cambian entre versiones de MtoA)."""
    nombres = [n.split("=")[0] for n in cmds.attributeQuery(atributo, node=nodo, listEnum=True)[0].split(":")]
    if texto not in nombres:
        cmds.warning("Materials Capas: {}.{} no tiene «{}» ({})".format(cmds.nodeType(nodo), atributo, texto,
                                                                        ", ".join(nombres)))
        return False
    cmds.setAttr(nodo + "." + atributo, nombres.index(texto))
    return True


class _Red(object):
    """Crea nodos y los apunta en el set de la red del objeto."""

    def __init__(self, objeto):
        self.objeto = objeto
        self.base = _nombre(objeto)
        self.nodos = []

    def nodo(self, tipo, sufijo, **opciones):
        n = cmds.shadingNode(tipo, name=self.base + "_" + sufijo, **opciones)
        self.nodos.append(n)
        return n

    def utilidad(self, tipo, sufijo):
        return self.nodo(tipo, sufijo, asUtility=True)


# ---------------------------------------------------------------- pila en el objeto

def leer_pila(objeto):
    t = _transform(objeto)
    if not cmds.attributeQuery(ATTR_PILA, node=t, exists=True):
        return cp.nueva_pila()
    return cp.desde_json(cmds.getAttr(t + "." + ATTR_PILA) or "")


def guardar_pila(objeto, pila):
    t = _transform(objeto)
    if not cmds.attributeQuery(ATTR_PILA, node=t, exists=True):
        cmds.addAttr(t, longName=ATTR_PILA, dataType="string")
    cmds.setAttr(t + "." + ATTR_PILA, cp.a_json(pila), type="string")


def tiene_capas(objeto):
    t = _transform(objeto)
    return cmds.attributeQuery(ATTR_PILA, node=t, exists=True)


def red_de(objeto):
    """Nodos de la red de capas del objeto que siguen existiendo (lista vacía si no hay)."""
    t = _transform(objeto)
    if not cmds.attributeQuery(ATTR_RED, node=t, exists=True):
        return []
    try:
        uuids = json.loads(cmds.getAttr(t + "." + ATTR_RED) or "[]")
    except ValueError:
        return []
    return cmds.ls(uuids) if uuids else []


def material_de(objeto):
    for n in red_de(objeto):
        if cmds.nodeType(n) == "openPBRSurface":
            return n
    return None


def borrar_red(objeto):
    nodos = red_de(objeto)
    if nodos:
        cmds.delete(nodos)
    t = _transform(objeto)
    if cmds.attributeQuery(ATTR_RED, node=t, exists=True):
        cmds.setAttr(t + "." + ATTR_RED, "[]", type="string")


def _guardar_red(objeto, nodos):
    t = _transform(objeto)
    if not cmds.attributeQuery(ATTR_RED, node=t, exists=True):
        cmds.addAttr(t, longName=ATTR_RED, dataType="string")
    uuids = cmds.ls(nodos, uuid=True) or []
    cmds.setAttr(t + "." + ATTR_RED, json.dumps(uuids), type="string")


def _grupos_de(objeto):
    formas = cmds.listRelatives(objeto, shapes=True, noIntermediate=True, fullPath=True) or []
    if not formas:
        return []
    grupos = []
    for g in cmds.listConnections(formas, type="shadingEngine") or []:
        if g not in grupos:
            grupos.append(g)
    return grupos


def _recordar_material(objeto, red):
    """Guarda el material que tenía el objeto la primera vez que recibe capas."""
    t = _transform(objeto)
    if cmds.attributeQuery(ATTR_ANTES, node=t, exists=True):
        return
    propios = set(red)
    grupos = [g for g in _grupos_de(t) if g not in propios]
    cmds.addAttr(t, longName=ATTR_ANTES, dataType="string")
    uuid = (cmds.ls(grupos[0], uuid=True) or [""])[0] if grupos else ""
    cmds.setAttr(t + "." + ATTR_ANTES, uuid, type="string")


def material_anterior(objeto):
    """shadingEngine que tenía el objeto antes de las capas (si sigue existiendo)."""
    t = _transform(objeto)
    if not cmds.attributeQuery(ATTR_ANTES, node=t, exists=True):
        return None
    uuid = cmds.getAttr(t + "." + ATTR_ANTES) or ""
    nodos = cmds.ls(uuid) if uuid else []
    return nodos[0] if nodos and cmds.nodeType(nodos[0]) == "shadingEngine" else None


def quitar(objeto):
    """Borra la red y la pila del objeto y le devuelve su material de antes (o el gris de
    Maya). Un solo paso de deshacer. Devuelve True si había algo que quitar."""
    t = _transform(objeto)
    if not tiene_capas(t) and not red_de(t):
        return False
    cmds.undoInfo(openChunk=True, chunkName="Materials: quitar capas")
    try:
        antes = material_anterior(t)
        info = horneado_de(t)
        if info and info["nodos"]:
            cmds.delete(info["nodos"])
        borrar_red(t)
        cmds.sets(t, edit=True, forceElement=antes or "initialShadingGroup")
        for atributo in (ATTR_PILA, ATTR_RED, ATTR_ANTES, ATTR_HORNEADO):
            if cmds.attributeQuery(atributo, node=t, exists=True):
                cmds.deleteAttr(t + "." + atributo)
        return True
    finally:
        cmds.undoInfo(closeChunk=True)


# ---------------------------------------------------------------- máscaras

def _hay(nodo, atributo):
    return cmds.attributeQuery(atributo, node=nodo, exists=True)


def _grunge(red, sufijo, clave, escala_cm, semilla=""):
    """Textura de la biblioteca de grunge proyectada en triplanar (espacio del objeto, sin
    UV): devuelve el aiTriplanar. ``escala_cm`` = lo que mide la textura una vez. Cada capa
    (``semilla``) la desplaza a su manera para que dos capas con la misma textura no
    coincidan, y las celdas giradas del triplanar disimulan la repetición."""
    imagen = red.nodo("file", sufijo + "_grunge_imagen", asTexture=True, isColorManaged=True)
    cmds.setAttr(imagen + ".fileTextureName", cg.ruta(clave), type="string")
    cmds.setAttr(imagen + ".ignoreColorSpaceFileRules", 1)
    try:
        cmds.setAttr(imagen + ".colorSpace", "Raw", type="string")
    except RuntimeError:
        pass
    tri = red.nodo("aiTriplanar", sufijo + "_grunge", asTexture=True)
    cmds.connectAttr(imagen + ".outColor", tri + ".input")
    e = 1.0 / max(escala_cm, 0.01)
    cmds.setAttr(tri + ".scale", e, e, e, type="double3")
    if _hay(tri, "coordSpace"):
        _enum(tri, "coordSpace", "object")
    if _hay(tri, "blend"):
        cmds.setAttr(tri + ".blend", 0.15)
    k = sum(ord(ch) * (i + 1) for i, ch in enumerate(str(semilla) + clave))
    if _hay(tri, "offset"):
        cmds.setAttr(tri + ".offset", (k * 0.137) % 1.0, (k * 0.311) % 1.0, (k * 0.071) % 1.0, type="double3")
    if _hay(tri, "cell"):
        cmds.setAttr(tri + ".cell", True)
        if _hay(tri, "cellRotate"):
            # 0..1 en MtoA 5.6 (1 = giro al azar máximo); sin giro si la textura tiene dirección
            cmds.setAttr(tri + ".cellRotate", 1.0 if cg.girar(clave) else 0.0)
        if _hay(tri, "cellBlend"):
            cmds.setAttr(tri + ".cellBlend", 0.1)
    return tri


def _rango_grunge(clave):
    """(entrada mín., entrada máx.) que lleva la textura a -1..1 con su mediana en 0: lo
    habitual de la textura no mueve nada y lo que destaca (arañazo, poro) empuja."""
    p = cg.percentiles(clave) or [0.0] * 50 + [0.5] * 51
    med, alto = p[50], max(p[99], p[50] + 1.0 / 255.0)
    return med - (alto - med), alto


def _generador(red, capa_id, m):
    """Crea el nodo del generador. Devuelve (atributo float crudo, al_reves).

    ``al_reves``: la señal útil es 1 - crudo (huecos: AO vale 1 donde está expuesto) o
    -crudo (dirección hacia un eje negativo). Altura usa cm del objeto."""
    global INDICE_N
    g = m["generador"]
    suf = capa_id + "_" + g
    if g in GENERADORES_MAPA and m.get("suavizado", 0.0) > 0.0:
        # mapa de malla horneado y difuminado (fase 4b): una textura en las UV en vez de
        # lanzar rayos en cada muestra del render
        imagen = red.nodo("file", suf + "_mapa", asTexture=True, isColorManaged=True)
        cmds.setAttr(imagen + ".fileTextureName", _ruta_para_nodo(mapa_malla(red.objeto, m)), type="string")
        cmds.setAttr(imagen + ".ignoreColorSpaceFileRules", 1)
        try:
            cmds.setAttr(imagen + ".colorSpace", "Raw", type="string")
        except RuntimeError:
            pass
        return imagen + ".outColorR", None
    if g == "bordes":
        n = red.utilidad("aiCurvature", suf)
        _enum(n, "output", "convex")
        cmds.setAttr(n + ".radius", m["radio"])
        cmds.setAttr(n + ".samples", 6)
        return n + ".outColorR", None
    if g == "huecos":
        # oclusión (1 - AO: rincones grandes, tapas hundidas) + curvatura cóncava (ranuras y
        # aristas hacia dentro). Solo con AO el óxido se iba entero a la tapa del bidón y no
        # llegaba a las ranuras junto a los aros (prueba del 17-dic).
        n = red.utilidad("aiAmbientOcclusion", suf)
        cmds.setAttr(n + ".farClip", m["radio"])
        cmds.setAttr(n + ".falloff", 0.5)
        cmds.setAttr(n + ".samples", 12)   # con 6 la AO es ruidosa y la calibración coge el ruido
        oclusion = red.utilidad("aiRange", suf + "_oclusion")
        cmds.connectAttr(n + ".outColor", oclusion + ".input")
        cmds.setAttr(oclusion + ".outputMin", 1.0)
        cmds.setAttr(oclusion + ".outputMax", 0.0)
        concava = red.utilidad("aiCurvature", suf + "_concava")
        _enum(concava, "output", "concave")
        cmds.setAttr(concava + ".radius", min(max(m["radio"] * 0.5, 0.5), 5.0))
        cmds.setAttr(concava + ".samples", 6)
        suma = red.utilidad("aiAdd", suf + "_senal")
        cmds.connectAttr(oclusion + ".outColor", suma + ".input1")
        cmds.connectAttr(concava + ".outColor", suma + ".input2")
        return suma + ".outColorR", None
    if g in ("direccion", "altura"):
        n = red.utilidad("aiStateVector", suf)
        nombres = [x.split("=")[0] for x in cmds.attributeQuery("variable", node=n, listEnum=True)[0].split(":")]
        if g == "direccion":
            if INDICE_N is None:
                INDICE_N = nombres.index("N")
            cmds.setAttr(n + ".variable", INDICE_N)
            eje = m["eje"]
            return n + ".outValue" + eje[1], ("negativo" if eje[0] == "-" else None)
        cmds.setAttr(n + ".variable", nombres.index("Po"))
        return n + ".outValueY", "negativo"
    if g == "ruido":
        n = red.utilidad("aiNoise", suf)
        cmds.setAttr(n + ".octaves", 3)
        _enum(n, "coordSpace", "object")
        escala = 1.0 / max(m["escala"], 0.01)
        cmds.setAttr(n + ".scale", escala, escala, escala, type="double3")
        return n + ".outColorR", None
    if g == "textura":
        return _grunge(red, suf, m["grunge"], m["escala"], capa_id) + ".outColorR", None
    raise cp.ErrorPila("generador desconocido: {}".format(g))


# ---------------------------------------------------------------- mapas de malla (fase 4b)
#
# Con «suavizado» > 0, bordes y huecos no se calculan en vivo: la señal se hornea una vez a
# una textura (con muchas muestras: sin ruido), se rellenan los huecos entre islas UV y se
# difumina «suavizado» cm con el oiiotool de MtoA. Es lo que hace Painter con sus mapas de
# curvatura y AO: desgaste más ancho y suave, y un render mucho más barato (sobre todo con
# relieve, que evalúa la red tres veces). Los mapas se guardan en
# <proyecto>/sourceimages/capas/<objeto>/mapas y se reutilizan mientras no cambie la malla.

GENERADORES_MAPA = ("bordes", "huecos")
RESOLUCION_MAPA = 1024
VERSION_MAPA = 2   # 2: malla sola, huecos sin dilatar (20-dic); también en la cobertura
# con aa 2 (4 muestras por texel) y estas, el bidón tardaba ~6 min con 48 de AO y aa 3 (19-dic)
MUESTRAS_MAPA = {"aiAmbientOcclusion": 16, "aiCurvature": 8}


def _stats(herramienta, ruta, clave="Stats Avg:"):
    import subprocess
    try:
        texto = subprocess.run([herramienta, "--stats", ruta], capture_output=True, text=True, timeout=120).stdout
    except Exception:
        return None
    for linea in texto.splitlines():
        linea = linea.strip()
        if linea.startswith(clave):
            try:
                return [float(x) for x in linea[len(clave):].split()]
            except ValueError:
                return None
    return None


def _hornear_crudo(t, plug, resolucion, carpeta, nombre, muestras=2):
    """Hornea un float tal cual (sin acotar ni extender bordes) a EXR. Devuelve la ruta."""
    import glob
    import os
    import shutil
    plano = cmds.shadingNode("aiFlat", asShader=True, name="CP_mapa_" + nombre)
    temporal = os.path.join(carpeta, "_" + nombre)
    shutil.rmtree(temporal, ignore_errors=True)
    os.makedirs(temporal)
    try:
        for c in "RGB":
            cmds.connectAttr(plug, plano + ".color" + c)
        cmds.select(t, replace=True)
        cmds.arnoldRenderToTexture(folder=temporal, shader=plano, resolution=resolucion, aa_samples=muestras,
                                   normal_offset=0.1, extend_edges=False)
        hechos = sorted(glob.glob(os.path.join(temporal, "*.exr")))
        if not hechos:
            raise cp.ErrorPila("Arnold no ha horneado el mapa {} (¿el objeto tiene UV?)".format(nombre))
        destino = os.path.join(carpeta, nombre + ".exr")
        shutil.move(hechos[-1], destino)
        return destino
    finally:
        cmds.delete(plano)
        shutil.rmtree(temporal, ignore_errors=True)


def _ocultar_resto(t):
    """Oculta las demás geometrías visibles (para hornear un mapa de la malla sola).
    Devuelve las que ha ocultado, para :func:`_mostrar`."""
    t = (cmds.ls(t, long=True) or [t])[0]
    propias = set(cmds.listRelatives(t, allDescendents=True, fullPath=True) or []) | {t}
    ocultos = []
    for forma in cmds.ls(type=("mesh", "nurbsSurface", "subdiv"), long=True, noIntermediate=True) or []:
        if forma in propias:
            continue
        padre = (cmds.listRelatives(forma, parent=True, fullPath=True) or [None])[0]
        if not padre or padre in ocultos or t.startswith(padre + "|"):
            continue   # (un padre del objeto no se oculta: se llevaría el objeto)
        try:
            if cmds.getAttr(padre + ".visibility") and not cmds.getAttr(padre + ".visibility", lock=True) \
                    and not cmds.listConnections(padre + ".visibility", source=True, destination=False):
                cmds.setAttr(padre + ".visibility", 0)
                ocultos.append(padre)
        except Exception:
            pass
    return ocultos


def _mostrar(ocultos):
    for n in ocultos:
        try:
            cmds.setAttr(n + ".visibility", 1)
        except Exception:
            pass


def mapa_malla(objeto, m, resolucion=RESOLUCION_MAPA):
    """Ruta del mapa de malla (EXR) de la máscara ``m``: lo hornea si no existe."""
    import hashlib
    import os
    import shutil
    import subprocess
    import tempfile
    t = _transform(objeto)
    base = dict(m)
    base["suavizado"] = 0.0
    clave = "{}|{:.3f}|{}|{}".format(clave_calibracion(t, base), float(m.get("suavizado", 0.0)), resolucion,
                                     VERSION_MAPA)
    huella = hashlib.sha1(clave.encode("utf-8")).hexdigest()[:10]
    carpeta = os.path.join(carpeta_horneado(t), "mapas")
    ruta = os.path.join(carpeta, "{}_{}.exr".format(m["generador"], huella))
    if os.path.exists(ruta):
        return ruta
    herramienta = _oiiotool()
    if not herramienta:
        raise cp.ErrorPila("Falta el oiiotool de MtoA: sin él no se pueden suavizar los mapas de malla.")
    comprobar_uv(t)
    os.makedirs(carpeta, exist_ok=True)
    trabajo = tempfile.mkdtemp(prefix="materials_mapa_")
    seleccion = cmds.ls(selection=True, long=True) or []
    red = _Red(t)
    grabando = cmds.undoInfo(query=True, state=True)
    if grabando:
        cmds.undoInfo(stateWithoutFlush=False)
    try:
        try:
            import mtoa.core
            mtoa.core.createOptions()
        except Exception:
            pass
        formas = cmds.listRelatives(t, shapes=True, noIntermediate=True, fullPath=True) or []
        if formas and not cmds.listConnections(formas[0], type="shadingEngine"):
            cmds.sets(t, edit=True, forceElement="initialShadingGroup")
        # el mapa es de la malla sola (como los de Painter): con el suelo de la escena, la tapa
        # de abajo del bidón daba 0,22 de bordes y huecos y 0,3 de cobertura en toda la cara (20-dic)
        ocultos = _ocultar_resto(t)
        origen, _ = _generador(red, "mapa", base)
        for n in red.nodos:
            if cmds.nodeType(n) in MUESTRAS_MAPA and _hay(n, "samples"):
                cmds.setAttr(n + ".samples", MUESTRAS_MAPA[cmds.nodeType(n)])
        uno = red.utilidad("aiRange", "mapa_uno")
        cmds.setAttr(uno + ".input", 1, 1, 1, type="double3")
        senal = _hornear_crudo(t, origen, resolucion, trabajo, "senal")
        # la cobertura de las UV es la misma para todas las máscaras del objeto: se guarda
        malla = hashlib.sha1("{}|{}|{}".format(clave_calibracion(t, {"generador": "cobertura"}), resolucion,
                                               VERSION_MAPA)
                             .encode("utf-8")).hexdigest()[:10]
        cobertura = os.path.join(carpeta, "cobertura_{}.exr".format(malla))
        if not os.path.exists(cobertura):
            for viejo in os.listdir(carpeta):
                if viejo.startswith("cobertura_"):
                    try:
                        os.remove(os.path.join(carpeta, viejo))
                    except OSError:
                        pass
            hecho = _hornear_crudo(t, uno + ".outColorR", resolucion, trabajo, "cobertura", muestras=1)
            shutil.move(hecho, cobertura)
        # texeles por cm: resolución · √(fracción de la textura ocupada / área del objeto)
        fraccion = (_stats(herramienta, cobertura) or [0.5])[0]
        try:
            area = float(cmds.polyEvaluate(t, worldArea=True))
        except Exception:
            area = 0.0
        densidad = resolucion * (max(fraccion, 1e-4) / area) ** 0.5 if area > 0 else resolucion / 100.0
        sigma = max(float(m.get("suavizado", 0.0)) * densidad, 0.5)
        # difuminar a una resolución menor si el radio es grande (el blur de oiiotool es 2D)
        reduccion = max(1, int(sigma / 3.0))
        pequena = max(16, resolucion // reduccion)
        sigma_p = sigma * pequena / float(resolucion)
        nucleo = max(3, 2 * int(3.0 * sigma_p) + 1)
        # --fillholes trata el color como premultiplicado y lo divide por la alfa: sin --premult
        # el mapa del bidón llegaba a 477 en los bordes de las islas (19-dic)
        # la cobertura se acota (el filtro de Arnold rebota hasta 1,29) y, antes de difuminar,
        # se dilata: así un filo fino (aro del bidón) se ensancha en vez de aguarse y no pierde
        # su desgaste frente a uno ancho (tapa) al calibrar (19-dic)
        orden = [herramienta, senal, "--ch", "R,G=R,B=R", cobertura, "--ch", "A=R", "--clamp:min=0:max=1",
                 "--chappend", "--premult", "--fillholes"]
        # solo los filos (bordes) se dilatan: dilatar los huecos extendía la ranura junto a cada
        # aro sobre el filo de al lado y el óxido tapaba el acero del aro (20-dic)
        ensanchar = m["generador"] == "bordes"
        if pequena < resolucion and ensanchar:
            # reducir promedia: un filo de 1-2 px (aro del bidón) bajaba a la mitad antes de la
            # dilatación y no llegaba al umbral; se ensancha antes a resolución completa (20-dic)
            orden += ["--dilate", "{0}x{0}".format(2 * reduccion + 1)]
        if pequena < resolucion:
            orden += ["--resize", "{0}x{0}".format(pequena)]
        # dilatar tanto como mide el difuminado (en la imagen pequeña: barato); con un tope de
        # 31 px a resolución completa el pico de los aros bajaba a la mitad y la calibración se
        # quedaba con la tapa (19-dic)
        # 1,5 sigma: el pico de un filo fino sigue en ~87 % tras el difuminado; con 2 sigma la
        # franja de 4 cm bajaba un cuarto de la pared del bidón (20-dic)
        dilatar = min(63, 2 * int(round(1.5 * sigma_p)) + 1)
        if dilatar >= 3 and ensanchar:
            orden += ["--dilate", "{0}x{0}".format(dilatar)]
        orden += ["--blur", "{0}x{0}".format(nucleo)]
        if pequena < resolucion:
            orden += ["--resize", "{0}x{0}".format(resolucion)]
        temporal = ruta + ".tmp.exr"
        orden += ["--ch", "R,G,B", "--clamp:min=0:max=2", "-d", "half", "-o", temporal]
        resultado = subprocess.run(orden, capture_output=True, text=True, timeout=300)
        if resultado.returncode != 0 or not os.path.exists(temporal):
            raise cp.ErrorPila("oiiotool no pudo suavizar el mapa: {}".format((resultado.stderr or "")[-400:]))
        os.replace(temporal, ruta)
        # los mapas viejos del mismo generador sobran
        for viejo in os.listdir(carpeta):
            if viejo.startswith(m["generador"] + "_") and not viejo.startswith(os.path.basename(ruta)[:-4]):
                try:
                    os.remove(os.path.join(carpeta, viejo))
                except OSError:
                    pass
        print("Materials capas: mapa {} horneado ({} px, suavizado {:.1f} px)".format(
            os.path.basename(ruta), resolucion, sigma))
        return ruta
    finally:
        _mostrar(locals().get("ocultos") or [])
        if red.nodos:
            cmds.delete([n for n in red.nodos if cmds.objExists(n)])
        shutil.rmtree(trabajo, ignore_errors=True)
        if seleccion:
            cmds.select(seleccion, replace=True)
        else:
            cmds.select(clear=True)
        if grabando:
            cmds.undoInfo(stateWithoutFlush=True)


def preparar_mapas(objeto, pila):
    """Hornea (fuera del Ctrl+Z) los mapas de malla que pida la pila. Devuelve cuántos."""
    hechos = 0
    for capa in pila["capas"]:
        for m in (capa.get("mascara"),) + tuple(_referenciadas(capa, pila)):
            if m and m["generador"] in GENERADORES_MAPA and m.get("suavizado", 0.0) > 0.0:
                mapa_malla(objeto, m)
                hechos += 1
    return hechos


def _referenciadas(capa, pila):
    m = capa.get("mascara")
    if not m or m["generador"] != "capa":
        return []
    ref = next((c for c in pila["capas"] if c["id"] == m.get("capa")), None)
    if ref is None or not ref.get("mascara"):
        return []
    return [ref["mascara"], cp.mascara_ampliada(ref["mascara"], m.get("ancho", 0.04))]


def _umbrales_senal(m):
    """(lo, hi) en el espacio de la señal útil (1 = donde hay de aquello) y amplitud del
    ruido de borde. Con calibración, la cantidad es la fracción de superficie cubierta."""
    g = m["generador"]
    if g == "altura":
        # señal útil = -altura: 1 en «desde» (abajo) y 0 en «hasta»
        return -m["hasta"], -m["desde"], (m["hasta"] - m["desde"]) * 0.25, None
    p = cp.percentiles_validos(m)
    if p:
        lo, hi = cp.umbrales_calibrados(m.get("cantidad", 0.5), m.get("dureza", 0.5), p,
                                        piso=cp.piso_textura(p) if g == "textura" and not m.get("ampliada") else None)
        cerca = cp.cerca_del_borde(m.get("cantidad", 0.5), p, lo)
        amplitud = max(hi - cerca, 1e-3)
        return lo, hi, amplitud, cerca
    lo, hi = cp.umbrales(m.get("cantidad", 0.5), m.get("dureza", 0.5))
    return lo, hi, hi - lo + 0.2, None


def _senal(red, capa_id, m):
    """aiRange que lleva la señal del generador a máscara 0..1 (sin acotar todavía)."""
    g = m["generador"]
    suf = capa_id + "_" + g
    origen, al_reves = _generador(red, capa_id, m)
    lo, hi, amplitud, cerca = _umbrales_senal(m)
    # Pasar los umbrales de la señal útil al espacio crudo e invertir la salida
    if al_reves == "uno_menos":
        lo, hi = 1.0 - hi, 1.0 - lo
        cerca = None if cerca is None else 1.0 - cerca
    elif al_reves == "negativo":
        lo, hi = -hi, -lo
        cerca = None if cerca is None else -cerca

    # ruido de borde: suma ruido a la señal cruda antes del umbral
    if m.get("ruido_borde", 0.0) > 0.0 and g not in ("ruido", "textura"):
        f = m["ruido_borde"] * amplitud
        centrado = red.utilidad("aiRange", suf + "_ruido_centrado")
        if m.get("grunge_borde"):
            # el desgaste entra por la textura (arañazos, saltados): solo empuja hacia fuera
            tri = _grunge(red, suf + "_borde", m["grunge_borde"], m.get("escala_ruido", 4.0), capa_id)
            cmds.connectAttr(tri + ".outColor", centrado + ".input")
            a, b = _rango_grunge(m["grunge_borde"])
            cmds.setAttr(centrado + ".inputMin", a)
            cmds.setAttr(centrado + ".inputMax", b)
        else:
            ruido = red.utilidad("aiNoise", suf + "_ruido_borde")
            cmds.setAttr(ruido + ".octaves", 2)
            _enum(ruido, "coordSpace", "object")
            e = 1.0 / max(m.get("escala_ruido", 4.0), 0.01)
            cmds.setAttr(ruido + ".scale", e, e, e, type="double3")
            cmds.connectAttr(ruido + ".outColor", centrado + ".input")
        cmds.setAttr(centrado + ".outputMin", -abs(f))
        cmds.setAttr(centrado + ".outputMax", abs(f))
        termino = centrado + ".outColor"
        if cerca is not None:
            # el ruido solo actúa cerca del borde de la máscara: 0 lejos, 1 ya en el corte
            zona = red.utilidad("aiRange", suf + "_ruido_zona")
            for c in "RGB":
                cmds.connectAttr(origen, zona + ".input" + c)
            if al_reves:   # en crudo la señal útil crece hacia abajo: rango al revés
                cmds.setAttr(zona + ".inputMin", hi)
                cmds.setAttr(zona + ".inputMax", cerca)
                cmds.setAttr(zona + ".outputMin", 1.0)
                cmds.setAttr(zona + ".outputMax", 0.0)
            else:
                cmds.setAttr(zona + ".inputMin", cerca)
                cmds.setAttr(zona + ".inputMax", lo)
            zona_acotada = red.utilidad("aiClamp", suf + "_ruido_zona_acotada")
            _enum(zona_acotada, "mode", "scalar")
            cmds.setAttr(zona_acotada + ".min", 0.0)
            cmds.setAttr(zona_acotada + ".max", 1.0)
            cmds.connectAttr(zona + ".outColor", zona_acotada + ".input")
            producto = red.utilidad("aiMultiply", suf + "_ruido_por_zona")
            cmds.connectAttr(termino, producto + ".input1")
            cmds.connectAttr(zona_acotada + ".outColor", producto + ".input2")
            termino = producto + ".outColor"
        suma = red.utilidad("aiAdd", suf + "_ruido_suma")
        for c in "RGB":
            cmds.connectAttr(origen, suma + ".input1" + c)
        cmds.connectAttr(termino, suma + ".input2")
        origen = suma + ".outColorR"

    rango = red.utilidad("aiRange", suf + "_rango")
    for c in "RGB":
        cmds.connectAttr(origen, rango + ".input" + c)
    cmds.setAttr(rango + ".inputMin", lo)
    cmds.setAttr(rango + ".inputMax", hi)
    if al_reves:
        cmds.setAttr(rango + ".outputMin", 1.0)
        cmds.setAttr(rango + ".outputMax", 0.0)
    if m.get("contraste", 0.0):
        cmds.setAttr(rango + ".contrast", 1.0 + m["contraste"])
    return rango


# ---------------------------------------------------------------- calibración

def clave_calibracion(objeto, m):
    """Cambia si cambia la malla o un parámetro del generador que mueve la señal."""
    t = _transform(objeto)
    forma = (cmds.listRelatives(t, shapes=True, noIntermediate=True, fullPath=True) or [t])[0]
    try:
        n = cmds.polyEvaluate(forma, vertex=True)
    except Exception:
        n = 0
    caja = cmds.exactWorldBoundingBox(t)
    escala = cmds.getAttr(t + ".scale")[0]
    return cp.clave_calibracion(m, n, caja, escala)


def _png_valores(ruta):
    """Lista de valores del canal rojo (0..1) de un PNG de 8 bits, sin Pillow."""
    import struct
    import zlib
    with open(ruta, "rb") as f:
        datos = f.read()
    pos, idat, ancho, alto, canales = 8, b"", 0, 0, 4
    while pos < len(datos):
        largo, tipo = struct.unpack(">I4s", datos[pos:pos + 8])
        cuerpo = datos[pos + 8:pos + 8 + largo]
        if tipo == b"IHDR":
            ancho, alto, bits, color = struct.unpack(">IIBB", cuerpo[:10])
            canales = {0: 1, 2: 3, 4: 2, 6: 4}[color]
        elif tipo == b"IDAT":
            idat += cuerpo
        pos += 12 + largo
    crudo = zlib.decompress(idat)
    fila = ancho * canales
    anterior = bytearray(fila)
    valores = []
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
        valores.extend(linea[x] / 255.0 for x in range(0, fila, canales))
        anterior = linea
    return valores


def _hornear_valores(objeto, origen, resolucion, carpeta, nombre, escala=1.0, desfase=0.0):
    """Hornea un atributo float en las UV del objeto y devuelve los valores (0..1) por píxel.

    Se hornea ``origen * escala + desfase`` para que quepa en 0..1 al pasar a 8 bits."""
    from maya import OpenMaya as om
    import glob
    import os
    plano = cmds.shadingNode("aiFlat", asShader=True, name="CP_calibrar_" + nombre)
    ajuste = cmds.shadingNode("aiRange", asUtility=True, name="CP_calibrar_ajuste_" + nombre)
    try:
        for c in "RGB":
            cmds.connectAttr(origen, ajuste + ".input" + c)
        cmds.setAttr(ajuste + ".outputMin", desfase)
        cmds.setAttr(ajuste + ".outputMax", desfase + escala)
        cmds.connectAttr(ajuste + ".outColor", plano + ".color")
        destino = os.path.join(carpeta, nombre)
        os.makedirs(destino, exist_ok=True)
        cmds.select(objeto, replace=True)
        cmds.arnoldRenderToTexture(folder=destino, shader=plano, resolution=resolucion, aa_samples=2,
                                   normal_offset=0.1, extend_edges=False)
        hechos = sorted(glob.glob(os.path.join(destino, "*.exr")))
        if not hechos:
            raise cp.ErrorPila("Arnold no ha horneado {} (¿el objeto tiene UV y material?)".format(objeto))
        exr = hechos[-1]
        imagen = om.MImage()
        imagen.readFromFile(exr)
        png = os.path.join(destino, "valores.png")
        imagen.writeToFile(png, "png")
        return _png_valores(png)
    finally:
        cmds.delete([plano, ajuste])


def calibrar(objeto, m, resolucion=256):
    """Hornea a baja resolución la señal útil del generador y guarda sus percentiles.

    Así «cantidad» significa fracción de la superficie, sea cual sea el objeto. Tarda
    unos segundos; solo hace falta cuando cambia la malla, el radio o la escala."""
    import shutil
    import tempfile
    t = _transform(objeto)
    seleccion = cmds.ls(selection=True, long=True) or []
    carpeta = tempfile.mkdtemp(prefix="materials_capas_")
    red = _Red(t)
    # los nodos temporales no deben llegar a la lista de Ctrl+Z (si no, deshacer los resucita)
    grabando = cmds.undoInfo(query=True, state=True)
    if grabando:
        cmds.undoInfo(stateWithoutFlush=False)
    try:
        try:
            import mtoa.core
            mtoa.core.createOptions()
        except Exception:
            pass
        # MtoA no exporta una malla sin shadingEngine y entonces no hornea nada
        formas = cmds.listRelatives(t, shapes=True, noIntermediate=True, fullPath=True) or []
        if formas and not cmds.listConnections(formas[0], type="shadingEngine"):
            cmds.sets(t, edit=True, forceElement="initialShadingGroup")
        # con suavizado se calibra el mapa que de verdad se usa: así «cantidad» sigue siendo la
        # fracción cubierta. Calibrando la señal sin suavizar (19-dic) el corte quedaba muy bajo
        # (p50 = 0): el difuminado de las ranuras cubría los aros de óxido y a 4 cm se pelaba
        # media pared (r6, 20-dic). Los aros conservan su pico porque el mapa de bordes se
        # dilata a resolución completa antes de reducir.
        origen, al_reves = _generador(red, "calibrar", m)
        # cobertura: qué píxeles caen en las UV (constante 1 frente al fondo 0)
        uno = cmds.shadingNode("aiRange", asUtility=True, name="CP_calibrar_uno")
        red.nodos.append(uno)
        cmds.setAttr(uno + ".input", 1, 1, 1, type="double3")
        cobertura = _hornear_valores(t, uno + ".outColorR", resolucion, carpeta, "cobertura")
        # la señal cruda de curvatura y AO ya va de 0 a 1; el ruido también
        crudos = _hornear_valores(t, origen, resolucion, carpeta, "senal", escala=1.0, desfase=0.0)
        valores = []
        for v, c in zip(crudos, cobertura):
            if c > 0.5:
                valores.append(1.0 - v if al_reves == "uno_menos" else v)
        m = dict(m)
        m["calibracion"] = {"clave": clave_calibracion(t, m), "p": cp.percentiles(valores),
                            "pixeles": len(valores)}
        return m
    finally:
        if red.nodos:
            cmds.delete([n for n in red.nodos if cmds.objExists(n)])
        shutil.rmtree(carpeta, ignore_errors=True)
        if seleccion:
            cmds.select(seleccion, replace=True)
        else:
            cmds.select(clear=True)
        if grabando:
            cmds.undoInfo(stateWithoutFlush=True)


def calibrar_pila(objeto, pila, forzar=False):
    """Calibra las máscaras que lo necesitan (sin calibrar o con la clave vieja). Devuelve
    cuántas calibró."""
    hechas = 0
    for capa in pila["capas"]:
        m = capa.get("mascara")
        if not m or m["generador"] not in cp.CALIBRABLES:
            continue
        cal = m.get("calibracion") or {}
        if forzar or cal.get("clave") != clave_calibracion(objeto, m):
            capa["mascara"] = cp.normalizar_mascara(calibrar(objeto, m))
            hechas += 1
    return hechas


def _forma(red, capa_id, m):
    """Máscara de un generador con su inversión, acotada a 0..1 (sin opacidad)."""
    ultimo = _senal(red, capa_id, m) + ".outColor"
    if m.get("invertir"):
        inv = red.utilidad("aiRange", capa_id + "_ref_invertir")
        cmds.connectAttr(ultimo, inv + ".input")
        cmds.setAttr(inv + ".outputMin", 1.0)
        cmds.setAttr(inv + ".outputMax", 0.0)
        ultimo = inv + ".outColor"
    acot = red.utilidad("aiClamp", capa_id + "_ref_forma")
    _enum(acot, "mode", "scalar")
    cmds.setAttr(acot + ".min", 0.0)
    cmds.setAttr(acot + ".max", 1.0)
    cmds.connectAttr(ultimo, acot + ".input")
    return acot + ".outColor"


def _senal_capa(red, capa, m, pila):
    """Plug de color 0..1 con la máscara de otra capa (dentro), una franja junto a su
    borde, por fuera de su zona visible (alrededor), o su zona encogida (núcleo). Sin capa
    válida: 0."""
    ref = next((c for c in (pila or {}).get("capas", []) if c["id"] == m.get("capa")), None)
    if ref is None or not ref.get("mascara") or ref["mascara"]["generador"] == "capa":
        cero = red.utilidad("aiRange", capa["id"] + "_sin_capa")
        cmds.setAttr(cero + ".input", 0, 0, 0, type="double3")
        return cero + ".outColor"
    # se rehace la señal de la capa de referencia con su mismo dibujo (las semillas de
    # ruido y grunge van por el id de esa capa)
    if m.get("modo") == "nucleo":
        return _forma(red, ref["id"], cp.mascara_ampliada(ref["mascara"], m.get("ancho", 0.04), encoger=True))
    dentro = _forma(red, ref["id"], ref["mascara"])
    if m.get("modo") != "alrededor":
        return dentro
    grande = _forma(red, ref["id"], cp.mascara_ampliada(ref["mascara"], m.get("ancho", 0.04)))
    resta = red.utilidad("aiSubtract", capa["id"] + "_alrededor")
    cmds.connectAttr(grande, resta + ".input1")
    cmds.connectAttr(dentro, resta + ".input2")
    return resta + ".outColor"


def _mascara(red, capa, pila=None):
    """Atributo float 0..opacidad con la máscara final de la capa."""
    m = capa["mascara"]
    if m["generador"] == "capa":
        ultimo = _senal_capa(red, capa, m, pila)
    else:
        ultimo = _senal(red, capa["id"], m) + ".outColor"
    if m.get("invertir"):
        inv = red.utilidad("aiRange", capa["id"] + "_invertir")
        cmds.connectAttr(ultimo, inv + ".input")
        cmds.setAttr(inv + ".outputMin", 1.0)
        cmds.setAttr(inv + ".outputMax", 0.0)
        ultimo = inv + ".outColor"
    nivel = m.get("nivel", [0.0, 1.0])
    if list(nivel) != [0.0, 1.0]:
        niv = red.utilidad("aiRange", capa["id"] + "_nivel")
        cmds.connectAttr(ultimo, niv + ".input")
        cmds.setAttr(niv + ".inputMin", nivel[0])
        cmds.setAttr(niv + ".inputMax", nivel[1])
        ultimo = niv + ".outColor"
    # acotar a 0..1 (y a la opacidad de la capa): obligatorio, aiRange no acota
    acot = red.utilidad("aiClamp", capa["id"] + "_mascara")
    _enum(acot, "mode", "scalar")
    cmds.setAttr(acot + ".min", 0.0)
    cmds.setAttr(acot + ".max", capa["opacidad"])
    cmds.connectAttr(ultimo, acot + ".input")
    return acot + ".outColorR"


# ---------------------------------------------------------------- canales

def _poner_valor(nodo, hueco, tipo, valor):
    if tipo == "rgb":
        cmds.setAttr("{}.input{}".format(nodo, hueco), *valor, type="double3")
        cmds.setAttr("{}.input{}A".format(nodo, hueco), 1.0)
    else:
        cmds.setAttr("{}.input{}".format(nodo, hueco), valor)


def _hueco(nodo, hueco, tipo, nombre, encendido=True):
    cmds.setAttr("{}.enable{}".format(nodo, hueco), encendido)
    cmds.setAttr("{}.name{}".format(nodo, hueco), nombre, type="string")
    if tipo == "rgb":
        _enum(nodo, "operation{}".format(hueco), OPERACION)


def _ruido_variacion(red, capa, ruidos):
    """Manchas de la variación de una capa (uno por capa, compartido por sus canales):
    (plug de color, rango de entrada o None). Ruido de Arnold o textura de grunge."""
    if capa["id"] in ruidos:
        return ruidos[capa["id"]]
    v = capa["variacion"]
    if v.get("grunge"):
        tri = _grunge(red, capa["id"] + "_variacion", v["grunge"], v["escala"], capa["id"])
        ruidos[capa["id"]] = (tri + ".outColor", _rango_grunge(v["grunge"]))
        return ruidos[capa["id"]]
    n = red.utilidad("aiNoise", capa["id"] + "_variacion")
    cmds.setAttr(n + ".octaves", 3)
    _enum(n, "coordSpace", "object")
    e = 1.0 / max(v["escala"], 0.01)
    cmds.setAttr(n + ".scale", e, e, e, type="double3")
    # cada capa con su propio dibujo de manchas
    k = sum(ord(ch) for ch in capa["id"])
    cmds.setAttr(n + ".offset", k * 37.13, k * 11.71, k * 5.37, type="double3")
    ruidos[capa["id"]] = (n + ".outColor", None)
    return ruidos[capa["id"]]


def _entrada_variada(red, capa, canal, valor, ruidos):
    """Plug con el valor de la capa movido por su ruido de variación (acotado a 0..1)."""
    tipo = cp.CANALES[canal][0]
    v = cp.variacion_de(capa, canal)
    ruido, entrada = _ruido_variacion(red, capa, ruidos)
    suf = "{}_{}_variado".format(capa["id"], canal)
    rango = red.utilidad("aiRange", suf + "_rango")
    cmds.connectAttr(ruido, rango + ".input")
    if entrada:
        cmds.setAttr(rango + ".inputMin", entrada[0])
        cmds.setAttr(rango + ".inputMax", entrada[1])
    acot = red.utilidad("aiClamp", suf)
    _enum(acot, "mode", "scalar")
    cmds.setAttr(acot + ".min", 0.0)
    cmds.setAttr(acot + ".max", 1.0)
    if tipo == "rgb":
        # el color se aclara y oscurece: color · (1 ± v)
        cmds.setAttr(rango + ".outputMin", max(0.0, 1.0 - v))
        cmds.setAttr(rango + ".outputMax", 1.0 + v)
        mult = red.utilidad("aiMultiply", suf + "_por")
        cmds.setAttr(mult + ".input1", *valor, type="double3")
        cmds.connectAttr(rango + ".outColor", mult + ".input2")
        cmds.connectAttr(mult + ".outColor", acot + ".input")
        return acot + ".outColor"
    # flotante: valor ± v/2 (con grunge la altura baja donde destaca: arañazos y poros son hoyos)
    hundir = bool(entrada) and canal == "altura"
    cmds.setAttr(rango + ".outputMin", valor + 0.5 * v if hundir else valor - 0.5 * v)
    cmds.setAttr(rango + ".outputMax", valor - 0.5 * v if hundir else valor + 0.5 * v)
    cmds.connectAttr(rango + ".outColor", acot + ".input")
    return acot + ".outColorR"


def _canal(red, pila, canal, mascaras, ruidos=None):
    """Cadena de nodos de capas de un canal. Devuelve el atributo de salida."""
    tipo, _, fondo = cp.CANALES[canal]
    plan = cp.plan_canal(pila, canal)
    tipo_nodo = "aiLayerRgba" if tipo == "rgb" else "aiLayerFloat"
    salida_attr = "outColor" if tipo == "rgb" else "outValue"
    anterior = None
    for k, trozo in enumerate(cp.encadenar(len(plan))):
        sufijo = canal if k == 0 else "{}_{}".format(canal, k + 1)
        nodo = red.utilidad(tipo_nodo, sufijo)
        # hueco 1: fondo o salida del nodo anterior, siempre a mezcla 1
        _hueco(nodo, 1, tipo, "fondo" if anterior is None else "debajo")
        if anterior is None:
            _poner_valor(nodo, 1, tipo, cp.valor_lineal(canal, fondo))
        else:
            cmds.connectAttr(anterior, "{}.input1".format(nodo))
            if tipo == "rgb":
                cmds.setAttr(nodo + ".input1A", 1.0)
        cmds.setAttr(nodo + ".mix1", 1.0)
        for hueco in range(2, cp.HUECOS_NODO + 1):
            i = hueco - 2
            if i < len(trozo):
                capa, valor = plan[trozo[i]]
                _hueco(nodo, hueco, tipo, capa["nombre"])
                if cp.variacion_de(capa, canal) > 0.0:
                    entrada = _entrada_variada(red, capa, canal, cp.valor_lineal(canal, valor),
                                               ruidos if ruidos is not None else {})
                    cmds.connectAttr(entrada, "{}.input{}".format(nodo, hueco))
                    if tipo == "rgb":
                        cmds.setAttr("{}.input{}A".format(nodo, hueco), 1.0)
                else:
                    _poner_valor(nodo, hueco, tipo, cp.valor_lineal(canal, valor))
                if capa["mascara"]:
                    cmds.connectAttr(mascaras[capa["id"]], "{}.mix{}".format(nodo, hueco))
                else:
                    cmds.setAttr("{}.mix{}".format(nodo, hueco), capa["opacidad"])
            else:
                _hueco(nodo, hueco, tipo, "vacio", encendido=False)
                cmds.setAttr("{}.mix{}".format(nodo, hueco), 0.0)
        anterior = "{}.{}".format(nodo, salida_attr)
    return anterior


# ---------------------------------------------------------------- compilar

def compilar(objeto, pila=None, calibrar=True):
    """Borra la red de capas del objeto y la vuelve a crear desde la pila.

    Si se pasa ``pila`` se guarda antes en el objeto. Con ``calibrar`` se recalibran las
    máscaras que lo necesitan (horneado rápido a 256 px). Devuelve el material."""
    t = _transform(objeto)
    if pila is None:
        pila = leer_pila(t)
    pila = cp.normalizar(pila)
    if calibrar:
        calibrar_pila(t, pila)   # fuera del bloque de deshacer: solo crea nodos temporales
    preparar_mapas(t, pila)      # idem: mapas de malla suavizados (solo los que falten)
    cmds.undoInfo(openChunk=True, chunkName="Materials: capas")
    try:
        guardar_pila(t, pila)
        anteriores = red_de(t)
        _recordar_material(t, anteriores)
        # El material y su shadingEngine se conservan entre compilaciones: el visor (VP2) y el
        # IPR siguen enlazados al mismo material y solo cambian los nodos de capas. Borrar y
        # recrear el shadingEngine con Ctrl+Z de por medio tumbaba Maya (prueba del 17-dic).
        material = next((n for n in anteriores if cmds.nodeType(n) == "openPBRSurface"), None)
        grupo = next((n for n in anteriores if cmds.nodeType(n) == "shadingEngine"), None)
        otros = [n for n in anteriores if n not in (material, grupo)]
        if otros:
            cmds.delete(otros)
        red = _Red(t)
        if material is None:
            material = cmds.shadingNode("openPBRSurface", asShader=True, name=red.base)
        elif material.split("|")[-1] != red.base and not cmds.objExists(red.base):
            material = cmds.rename(material, red.base)   # el objeto cambió de nombre
        red.nodos.append(material)
        mascaras = {}
        for capa in pila["capas"]:
            if capa["visible"] and capa["mascara"]:
                mascaras[capa["id"]] = _mascara(red, capa, pila)
        ruidos = {}
        normal = _atributo_normal(material)
        for canal in cp.ORDEN_CANALES:
            atributo = cp.CANALES[canal][1]
            if atributo is None:   # altura: un bump de Arnold, solo si la pila tiene relieve
                if cp.tiene_relieve(pila) and normal:
                    salida = _canal(red, pila, canal, mascaras, ruidos)
                    bump = red.utilidad("aiBump2d", "relieve")
                    cmds.connectAttr(salida, bump + ".bumpMap")
                    cmds.setAttr(bump + ".bumpHeight", float(pila.get("relieve", cp.RELIEVE_DEFECTO)))
                    cmds.connectAttr(bump + ".outValue", "{}.{}".format(material, normal), force=True)
                elif normal:
                    _desconectar(material + "." + normal)
                continue
            salida = _canal(red, pila, canal, mascaras, ruidos)
            cmds.connectAttr(salida, "{}.{}".format(material, atributo), force=True)
        if grupo is None:
            grupo = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=red.base + "SG")
        elif grupo != red.base + "SG" and not cmds.objExists(red.base + "SG"):
            grupo = cmds.rename(grupo, red.base + "SG")
        red.nodos.append(grupo)
        info = horneado_de(t)
        _conectar_grupo(grupo, material, info["material"] if info else None)
        if grupo not in _grupos_de(t):
            cmds.sets(t, edit=True, forceElement=grupo)
        _guardar_red(t, red.nodos)
        return material
    finally:
        cmds.undoInfo(closeChunk=True)


# ---------------------------------------------------------------- horneado (fase 3)
#
# El visor (VP2) no sabe evaluar los nodos de Arnold de la red. Al hornear, cada canal se
# pasa a una textura EXR (con un aiFlat de sustitución, sin tocar la red) y se monta un
# segundo openPBRSurface «CP_<objeto>_horneado» con esas texturas:
#   shadingEngine.surfaceShader   <- material horneado (lo que ve el visor)
#   shadingEngine.aiSurfaceShader <- material vivo     (lo que renderiza Arnold, exacto)
# Así el render y el IPR siguen en vivo y el visor enseña el último horneado. La huella de
# la pila guardada al hornear dice si el visor está desactualizado.

def _atributo_normal(material):
    """Atributo de normal (bump) del openPBRSurface, según la versión de Maya."""
    for a in ("normalCamera", "geometryNormal"):
        if cmds.attributeQuery(a, node=material, exists=True):
            return a
    return None


def _desconectar(destino):
    for origen in cmds.listConnections(destino, source=True, destination=False, plugs=True) or []:
        cmds.disconnectAttr(origen, destino)


BUMP_VISOR = 0.12


def _bump_horneado(material, plug_altura, pila, base, nodos):
    """bump2d de Maya (el visor lo entiende) con la altura horneada, o nada sin relieve."""
    normal = _atributo_normal(material)
    if not normal:
        return nodos
    bump = _conectado(material + "." + normal)
    if bump and cmds.nodeType(bump) != "bump2d":
        bump = None
    if not cp.tiene_relieve(pila):
        if bump:
            nodos = [n for n in nodos if n != bump]
            cmds.delete(bump)
        return nodos
    if not bump:
        bump = cmds.shadingNode("bump2d", asUtility=True, name=base + "_relieve_horneado")
        nodos = list(nodos) + [bump]
    if (cmds.listConnections(bump + ".bumpValue", source=True, destination=False, plugs=True) or [None])[0] != plug_altura:
        cmds.connectAttr(plug_altura, bump + ".bumpValue", force=True)
    # el bump2d de Maya mide en el espacio de las UV: con la misma cifra que el aiBump2d salía
    # mucho más fuerte en el visor que en Arnold (19-dic), así que se escala
    cmds.setAttr(bump + ".bumpDepth", float(pila.get("relieve", cp.RELIEVE_DEFECTO)) * BUMP_VISOR)
    if _conectado(material + "." + normal) != bump:
        cmds.connectAttr(bump + ".outNormal", material + "." + normal, force=True)
    return nodos


def _conectado(destino):
    return (cmds.listConnections(destino, source=True, destination=False) or [None])[0]


def _conectar_grupo(grupo, vivo, horneado=None):
    """Conecta los materiales al shadingEngine sin tocar lo que ya está bien (cada
    reconexión hace que el visor vuelva a enlazar el material)."""
    con_arnold = cmds.attributeQuery("aiSurfaceShader", node=grupo, exists=True)
    visor = horneado if (horneado and con_arnold) else vivo
    if _conectado(grupo + ".surfaceShader") != visor:
        cmds.connectAttr(visor + ".outColor", grupo + ".surfaceShader", force=True)
    if con_arnold:
        actual = _conectado(grupo + ".aiSurfaceShader")
        if horneado and actual != vivo:
            cmds.connectAttr(vivo + ".outColor", grupo + ".aiSurfaceShader", force=True)
        elif not horneado and actual is not None:
            for origen in cmds.listConnections(grupo + ".aiSurfaceShader", source=True, destination=False,
                                               plugs=True) or []:
                cmds.disconnectAttr(origen, grupo + ".aiSurfaceShader")


def horneado_de(objeto):
    """Datos del último horneado del objeto (o None): huella, resolución, versión, fecha,
    archivos por canal, ``nodos`` que siguen existiendo y ``material``."""
    t = _transform(objeto)
    if not cmds.attributeQuery(ATTR_HORNEADO, node=t, exists=True):
        return None
    try:
        info = json.loads(cmds.getAttr(t + "." + ATTR_HORNEADO) or "{}")
    except ValueError:
        return None
    if not isinstance(info, dict) or not info.get("uuids"):
        return None
    info["nodos"] = cmds.ls(info["uuids"]) or []
    info["material"] = next((n for n in info["nodos"] if cmds.nodeType(n) == "openPBRSurface"), None)
    if info["material"] is None:
        return None
    return info


def _guardar_horneado(t, info):
    if not cmds.attributeQuery(ATTR_HORNEADO, node=t, exists=True):
        cmds.addAttr(t, longName=ATTR_HORNEADO, dataType="string")
    guardar = {k: v for k, v in info.items() if k not in ("nodos", "material")}
    cmds.setAttr(t + "." + ATTR_HORNEADO, json.dumps(guardar, ensure_ascii=False), type="string")


def carpeta_horneado(objeto):
    """<proyecto>/<sourceimages>/capas/<objeto> (regla 7: texturas fuera de git, en el proyecto)."""
    import os
    raiz = cmds.workspace(query=True, rootDirectory=True) or os.path.expanduser("~")
    imagenes = cmds.workspace(fileRuleEntry="sourceImages") or "sourceimages"
    corto = _transform(objeto).split("|")[-1].split(":")[-1]
    return os.path.join(raiz, imagenes, "capas", corto)


def _ruta_para_nodo(ruta):
    """Ruta relativa al proyecto si cae dentro (las escenas se pueden mover con el proyecto)."""
    import os
    raiz = cmds.workspace(query=True, rootDirectory=True) or ""
    if raiz and os.path.abspath(ruta).startswith(os.path.abspath(raiz) + os.sep):
        return os.path.relpath(ruta, raiz).replace(os.sep, "/")
    return ruta.replace(os.sep, "/")


def comprobar_uv(objeto):
    t = _transform(objeto)
    formas = cmds.listRelatives(t, shapes=True, noIntermediate=True, fullPath=True) or []
    if not formas or not (cmds.polyEvaluate(formas[0], uvcoord=True) or 0):
        raise cp.ErrorPila("{} no tiene UV: haz las UV antes de hornear.".format(t.split("|")[-1]))


# Cada horneado evalúa la red entera (AO y curvatura de todas las máscaras), así que se hacen
# solo dos: el color, y rugosidad (R) + metal (G) juntos en un EXR. Con aa_samples 2 (4
# muestras por texel) el bidón a 1K baja de ~160 s a menos de 1 min (prueba del 17-dic).
# El tercer canal del EXR de rugosidad y metal es la altura (B; 0,5 si la pila no tiene relieve).
ARCHIVOS_HORNEADO = (("color_base", ("color_base",)), ("rugosidad_metal", ("rugosidad", "metal", "altura")))
LETRA = {"rugosidad": "R", "metal": "G", "altura": "B"}
MUESTRAS_HORNEADO = 2
# Al hornear, AO y curvatura con menos muestras: las 4 muestras por texel ya promedian el
# ruido, y son lo que más cuesta (cada máscara lanza rayos en cada texel).
MUESTRAS_GENERADOR_HORNEADO = {"aiAmbientOcclusion": 4, "aiCurvature": 3}


def _oiiotool():
    """Ruta del oiiotool que trae MtoA (bin/ junto a plug-ins/), o None."""
    import os
    import shutil
    nombre = "oiiotool.exe" if os.name == "nt" else "oiiotool"
    candidatos = []
    try:
        plugin = cmds.pluginInfo("mtoa", query=True, path=True)
        raiz = os.path.dirname(os.path.dirname(plugin))
        candidatos.append(os.path.join(raiz, "bin", nombre))
    except Exception:
        pass
    for var in ("MTOA_PATH", "MTOA_LOCATION"):
        if os.environ.get(var):
            candidatos.append(os.path.join(os.environ[var], "bin", nombre))
    for c in candidatos:
        if os.path.isfile(c):
            return c
    return shutil.which(nombre)


def _limpiar_exr(ruta, flotantes):
    """Acota el EXR horneado a 0..1 y deja solo R, G, B (con B = 0 si son flotantes).

    El horneado de Arnold da valores sueltos por encima de 1 en aristas vivas y en el
    relleno de fuera de las UV (metal hasta 1,97 en la tapa del bidón, 17-dic) y un canal B
    que no viene del aiFlat. En el visor eso salía como aros y bordes negros."""
    import os
    import subprocess
    herramienta = _oiiotool()
    if not herramienta:
        print("Materials capas: sin oiiotool, el horneado no se acota a 0..1")
        return False
    canales = "R,G,B=0" if flotantes else "R,G,B"
    temporal = ruta + ".limpio.exr"
    orden = [herramienta, ruta, "--ch", canales, "--clamp:min=0:max=1", "-d", "half", "-o", temporal]
    try:
        subprocess.run(orden, check=True, capture_output=True, timeout=120)
        os.replace(temporal, ruta)
        return True
    except Exception as error:
        print("Materials capas: no se pudo acotar {}: {}".format(os.path.basename(ruta), error))
        try:
            os.remove(temporal)
        except OSError:
            pass
        return False


def _hornear_canal(t, plugs, resolucion, carpeta, nombre):
    """Hornea a EXR con un aiFlat de sustitución. ``plugs``: un plug de color o hasta tres
    plugs float (van a R, G y B). Devuelve la ruta."""
    import glob
    import os
    import shutil
    plano = cmds.shadingNode("aiFlat", asShader=True, name="CP_hornear_" + nombre)
    temporal = os.path.join(carpeta, "_hornear_" + nombre)
    shutil.rmtree(temporal, ignore_errors=True)
    os.makedirs(temporal)
    try:
        if isinstance(plugs, str):
            cmds.connectAttr(plugs, plano + ".color")
        else:
            for c, plug in zip("RGB", plugs):
                if isinstance(plug, (int, float)):
                    cmds.setAttr(plano + ".color" + c, float(plug))   # canal constante
                else:
                    cmds.connectAttr(plug, plano + ".color" + c)
            for c in "RGB"[len(plugs):]:
                cmds.setAttr(plano + ".color" + c, 0.0)
        cmds.select(t, replace=True)
        cmds.arnoldRenderToTexture(folder=temporal, shader=plano, resolution=resolucion,
                                   aa_samples=MUESTRAS_HORNEADO, normal_offset=0.1, extend_edges=True)
        hechos = sorted(glob.glob(os.path.join(temporal, "*.exr")))
        if not hechos:
            raise cp.ErrorPila("Arnold no ha horneado {} (¿el objeto tiene UV?)".format(nombre))
        destino = os.path.join(carpeta, nombre + ".exr")
        shutil.move(hechos[-1], destino)
        _limpiar_exr(destino, flotantes=not isinstance(plugs, str) and len(plugs) < 3)
        return destino
    finally:
        if cmds.objExists(plano):
            cmds.delete(plano)
        shutil.rmtree(temporal, ignore_errors=True)


def hornear(objeto, resolucion=1024, carpeta=None):
    """Hornea los canales de la red viva a texturas y monta (o pone al día) el material
    horneado que ve el visor. Un solo paso de deshacer para los nodos; los archivos se
    quedan en disco. Devuelve los datos del horneado."""
    import datetime
    import glob
    import os
    t = _transform(objeto)
    vivo = material_de(t)
    if not vivo:
        raise cp.ErrorPila("{} no tiene capas que hornear.".format(t.split("|")[-1]))
    comprobar_uv(t)
    try:
        import mtoa.core
        mtoa.core.createOptions()
    except Exception:
        pass
    anterior = horneado_de(t) or {}
    version = int(anterior.get("version", 0)) + 1
    carpeta = carpeta or carpeta_horneado(t)
    os.makedirs(carpeta, exist_ok=True)
    base = _nombre(t)
    seleccion = cmds.ls(selection=True, long=True) or []
    archivos = {}
    # los nodos temporales no van a la lista de Ctrl+Z
    grabando = cmds.undoInfo(query=True, state=True)
    if grabando:
        cmds.undoInfo(stateWithoutFlush=False)
    rebajadas = []
    try:
        for n in red_de(t):
            tipo = cmds.nodeType(n)
            if tipo in MUESTRAS_GENERADOR_HORNEADO:
                rebajadas.append((n, cmds.getAttr(n + ".samples")))
                cmds.setAttr(n + ".samples", min(rebajadas[-1][1], MUESTRAS_GENERADOR_HORNEADO[tipo]))
        plugs = {}
        for canal in cp.ORDEN_CANALES:
            atributo = cp.CANALES[canal][1]
            if atributo is None:   # altura: lo que entra en el bump, o constante sin relieve
                bump = next((n for n in red_de(t) if cmds.nodeType(n) == "aiBump2d"), None)
                plugs[canal] = (cmds.listConnections(bump + ".bumpMap", source=True, destination=False,
                                                     plugs=True) or [None])[0] if bump else None
                plugs[canal] = plugs[canal] or cp.CANALES[canal][2]
                continue
            plugs[canal] = (cmds.listConnections(vivo + "." + atributo, source=True, destination=False,
                                                 plugs=True) or [None])[0]
            if plugs[canal] is None:
                raise cp.ErrorPila("la red de {} está incompleta: pulsa Reconstruir".format(t.split("|")[-1]))
        for archivo, canales in ARCHIVOS_HORNEADO:
            entrada = plugs[canales[0]] if archivo == "color_base" else [plugs[c] for c in canales]
            ruta = _hornear_canal(t, entrada, int(resolucion), carpeta, "{}_{:03d}".format(archivo, version))
            for canal in canales:
                archivos[canal] = ruta
    finally:
        for n, muestras in rebajadas:
            if cmds.objExists(n):
                cmds.setAttr(n + ".samples", muestras)
        if seleccion:
            cmds.select(seleccion, replace=True)
        else:
            cmds.select(clear=True)
        if grabando:
            cmds.undoInfo(stateWithoutFlush=True)

    espacio = ""
    try:
        if cmds.colorManagementPrefs(query=True, cmEnabled=True):
            espacio = cmds.colorManagementPrefs(query=True, renderingSpaceName=True) or ""
    except Exception:
        pass
    cmds.undoInfo(openChunk=True, chunkName="Materials: hornear capas")
    try:
        nodos = list(anterior.get("nodos") or [])
        material = anterior.get("material")
        if material is None:
            material = cmds.shadingNode("openPBRSurface", asShader=True, name=base + "_horneado")
            nodos = [material]
        texturas = {}
        pila_actual = leer_pila(t)
        for archivo, canales in ARCHIVOS_HORNEADO:
            atributo = cp.CANALES[canales[0]][1]
            textura = _conectado(material + "." + atributo)
            if not textura or cmds.nodeType(textura) != "file":
                textura = cmds.shadingNode("file", asTexture=True, isColorManaged=True,
                                           name="{}_tex_{}".format(base, archivo))
                nodos.append(textura)
            texturas[archivo] = textura
            cmds.setAttr(textura + ".fileTextureName", _ruta_para_nodo(archivos[canales[0]]), type="string")
            try:
                cmds.setAttr(textura + ".ignoreColorSpaceFileRules", True)
                cmds.setAttr(textura + ".colorSpace", (espacio or "Raw") if archivo == "color_base" else "Raw",
                             type="string")
            except Exception:
                pass
            for canal in canales:
                if cp.CANALES[canal][1] is None:
                    nodos = _bump_horneado(material, textura + ".outColor" + LETRA[canal], pila_actual, base, nodos)
                    continue
                destino = material + "." + cp.CANALES[canal][1]
                salida = textura + (".outColor" if canal == "color_base" else ".outColor" + LETRA[canal])
                if (cmds.listConnections(destino, source=True, destination=False, plugs=True) or [None])[0] != salida:
                    cmds.connectAttr(salida, destino, force=True)
        grupo = next((n for n in red_de(t) if cmds.nodeType(n) == "shadingEngine"), None)
        if grupo:
            _conectar_grupo(grupo, vivo, material)
        info = {"uuids": cmds.ls(nodos, uuid=True) or [], "huella": cp.huella(pila_actual),
                "resolucion": int(resolucion), "version": version,
                "fecha": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                "archivos": {k: _ruta_para_nodo(v) for k, v in archivos.items()}}
        _guardar_horneado(t, info)
    finally:
        cmds.undoInfo(closeChunk=True)
    # versiones viejas fuera (también los .tx que crea MtoA al renderizar); se guarda la
    # anterior para que Ctrl+Z del horneado la encuentre
    for archivo, _canales in ARCHIVOS_HORNEADO:
        quedan = ("{}_{:03d}".format(archivo, version), "{}_{:03d}".format(archivo, version - 1))
        for viejo in glob.glob(os.path.join(carpeta, archivo + "_[0-9][0-9][0-9]*")):
            if not os.path.basename(viejo).startswith(quedan):
                try:
                    os.remove(viejo)
                except OSError:
                    pass
    return horneado_de(t)


def quitar_horneado(objeto):
    """Quita el material horneado: el visor vuelve a ver el material vivo. Los archivos
    se quedan en disco."""
    t = _transform(objeto)
    info = horneado_de(t)
    if not info:
        return False
    cmds.undoInfo(openChunk=True, chunkName="Materials: quitar horneado")
    try:
        vivo = material_de(t)
        grupo = next((n for n in red_de(t) if cmds.nodeType(n) == "shadingEngine"), None)
        if grupo and vivo:
            _conectar_grupo(grupo, vivo, None)
        cmds.delete(info["nodos"])
        cmds.deleteAttr(t + "." + ATTR_HORNEADO)
        return True
    finally:
        cmds.undoInfo(closeChunk=True)


# ---------------------------------------------------------------- miniaturas (fase 4)
#
# La miniatura de un material inteligente se renderiza con Arnold sobre una «muestra»
# (un cilindro con dos aros y cantos, para que se vean bordes, huecos y la cara de arriba)
# montada lejos de la escena, con su cámara y sus luces. Las luces de la escena se apagan
# mientras tanto y todo (nodos y ajustes de render) se deja como estaba, fuera de Ctrl+Z.

MUESTRA_LEJOS = (0.0, -200000.0, 0.0)


def _crear_muestra(nombre):
    """Bidón pequeño de 28 x 34 cm con dos aros en relieve y bordes de tapa, base en y = 0
    (las UV de polyCylinder no se solapan: se puede calibrar)."""
    t = cmds.polyCylinder(name=nombre, radius=14, height=34, subdivisionsX=48, subdivisionsY=17,
                          subdivisionsZ=2)[0]
    cmds.setAttr(t + ".translateY", 17)
    cmds.makeIdentity(t, apply=True, translate=True)
    for v in cmds.ls(t + ".vtx[*]", flatten=True):
        x, y, z = cmds.pointPosition(v, local=True)
        if (x * x + z * z) ** 0.5 < 13.5:
            continue   # tapas
        aro = any(abs(y - altura) < 0.5 for altura in (12.0, 22.0))
        borde = y > 33.5 or y < 0.5
        if aro or borde:
            f = 1.06 if aro else 1.03
            cmds.xform(v, objectSpace=True, translation=(x * f, y, z * f))
    cmds.polySoftEdge(t, angle=20)   # aros con arista dura: la curvatura los ve
    cmds.delete(t, constructionHistory=True)
    return t


def miniatura(pila, ruta, tamano=192, muestras=3):
    """Renderiza la pila sobre la muestra y la guarda como PNG en ``ruta``. Devuelve la ruta
    o None si Arnold no ha dado imagen. No cambia la escena ni la lista de deshacer."""
    import glob
    import os
    import shutil
    import tempfile
    cmds.loadPlugin("mtoa", quiet=True)
    try:
        import mtoa.core
        mtoa.core.createOptions()
    except Exception:
        pass
    grabando = cmds.undoInfo(query=True, state=True)
    if grabando:
        cmds.undoInfo(stateWithoutFlush=False)
    seleccion = cmds.ls(selection=True, long=True) or []
    guardados = []

    def poner(attr, valor, tipo=None):
        try:
            antes = cmds.getAttr(attr)
            guardados.append((attr, antes, tipo))
            if tipo:
                cmds.setAttr(attr, valor, type=tipo)
            else:
                cmds.setAttr(attr, valor)
        except Exception:
            pass

    creados = []
    muestra = None
    temporal = tempfile.mkdtemp(prefix="materials_miniatura_")
    try:
        # luces de la escena apagadas mientras se renderiza la muestra
        for luz in cmds.ls(lights=True, long=True) + cmds.ls(type="aiSkyDomeLight", long=True) + \
                cmds.ls(type="aiAreaLight", long=True):
            padre = (cmds.listRelatives(luz, parent=True, fullPath=True) or [luz])[0]
            if cmds.getAttr(padre + ".visibility"):
                poner(padre + ".visibility", False)
        grupo = cmds.group(empty=True, name="CP_miniatura_grp")
        creados.append(grupo)
        muestra = cmds.ls(cmds.parent(_crear_muestra("CP_muestra"), grupo), long=True)[0]
        camara, forma_camara = cmds.camera(name="CP_miniatura_cam")
        camara = cmds.ls(cmds.parent(camara, grupo), long=True)[0]
        cmds.setAttr(camara + ".translate", 58, 52, 66, type="double3")
        cmds.setAttr(camara + ".rotate", -22, 41, 0, type="double3")
        cmds.setAttr(forma_camara + ".focalLength", 60)
        cielo = cmds.shadingNode("aiSkyDomeLight", asLight=True, name="CP_miniatura_cielo")
        cmds.parent(cielo, grupo)
        cmds.setAttr(cielo + ".intensity", 1.0)
        try:
            cmds.setAttr(cielo + ".camera", 0.2)   # fondo gris medio: ni blanco quemado ni negro
        except Exception:
            pass
        sol_forma = cmds.directionalLight(name="CP_miniatura_sol", intensity=2.5)
        sol = cmds.listRelatives(sol_forma, parent=True, fullPath=True)[0]
        sol = cmds.ls(cmds.parent(sol, grupo), long=True)[0]
        cmds.setAttr(sol + ".rotate", -40, 35, 0, type="double3")
        cmds.setAttr(grupo + ".translate", *MUESTRA_LEJOS, type="double3")
        # una malla sin material no se exporta: la muestra recibe la pila y se compila
        cmds.sets(muestra, edit=True, forceElement="initialShadingGroup")
        compilar(muestra, pila, calibrar=True)
        poner("defaultRenderGlobals.currentRenderer", "arnold", "string")
        poner("defaultArnoldDriver.ai_translator", "png", "string")
        prefijo = os.path.join(temporal, "miniatura")
        poner("defaultArnoldDriver.prefix", prefijo, "string")
        poner("defaultArnoldRenderOptions.AASamples", int(muestras))
        poner("defaultResolution.width", int(tamano))
        poner("defaultResolution.height", int(tamano))
        poner("defaultResolution.deviceAspectRatio", 1.0)
        cmds.arnoldRender(width=int(tamano), height=int(tamano), camera=camara, batch=True)
        hechos = sorted(glob.glob(prefijo + "*.png"))
        if not hechos:
            return None
        os.makedirs(os.path.dirname(os.path.abspath(ruta)), exist_ok=True)
        shutil.move(hechos[-1], ruta)
        return ruta
    finally:
        try:
            if muestra and cmds.objExists(muestra):
                nodos = [n for n in red_de(muestra) if cmds.objExists(n)]
                if nodos:
                    cmds.delete(nodos)
        except Exception:
            pass
        for n in reversed(creados):
            if cmds.objExists(n):
                cmds.delete(n)
        for attr, antes, tipo in reversed(guardados):
            try:
                if tipo:
                    cmds.setAttr(attr, antes, type=tipo)
                else:
                    cmds.setAttr(attr, antes)
            except Exception:
                pass
        if seleccion:
            cmds.select(seleccion, replace=True)
        else:
            cmds.select(clear=True)
        if grabando:
            cmds.undoInfo(stateWithoutFlush=True)
        shutil.rmtree(temporal, ignore_errors=True)
