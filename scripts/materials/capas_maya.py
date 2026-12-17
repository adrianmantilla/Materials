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

ATTR_PILA = "materialsCapas"
ATTR_RED = "materialsCapasRed"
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


# ---------------------------------------------------------------- máscaras

def _senal(red, capa_id, m):
    """Nodo y atributo (float) con la señal del generador, ya llevada a 0..1 con la mano
    que pide (1 = donde hay de aquello). Devuelve (nodo_rango, invertir_salida)."""
    global INDICE_N
    g = m["generador"]
    suf = capa_id + "_" + g
    rango = red.utilidad("aiRange", suf + "_rango")
    lo, hi = cp.umbrales(m.get("cantidad", 0.5), m.get("dureza", 0.5))
    origen = None
    salida_invertida = False
    if g == "bordes":
        n = red.utilidad("aiCurvature", suf)
        _enum(n, "output", "convex")
        cmds.setAttr(n + ".radius", m["radio"])
        cmds.setAttr(n + ".samples", 6)
        origen = n + ".outColorR"
    elif g == "huecos":
        # señal = 1 - AO: rango sobre la AO al revés y salida invertida
        n = red.utilidad("aiAmbientOcclusion", suf)
        cmds.setAttr(n + ".farClip", m["radio"])
        cmds.setAttr(n + ".falloff", 0.5)
        cmds.setAttr(n + ".samples", 6)
        origen = n + ".outColorR"
        lo, hi = 1.0 - hi, 1.0 - lo
        salida_invertida = True
    elif g == "direccion":
        n = red.utilidad("aiStateVector", suf)
        if INDICE_N is None:
            nombres = [x.split("=")[0] for x in cmds.attributeQuery("variable", node=n, listEnum=True)[0].split(":")]
            INDICE_N = nombres.index("N")
        cmds.setAttr(n + ".variable", INDICE_N)
        eje = m["eje"]
        origen = n + ".outValue" + eje[1]
        if eje[0] == "-":
            lo, hi = -hi, -lo
            salida_invertida = True
    elif g == "altura":
        n = red.utilidad("aiStateVector", suf)
        nombres = [x.split("=")[0] for x in cmds.attributeQuery("variable", node=n, listEnum=True)[0].split(":")]
        cmds.setAttr(n + ".variable", nombres.index("Po"))
        origen = n + ".outValueY"
        # 1 abajo (desde) y 0 arriba (hasta); la dureza solo suaviza la rampa
        lo, hi = m["desde"], m["hasta"]
        salida_invertida = True
    elif g == "ruido":
        n = red.utilidad("aiNoise", suf)
        cmds.setAttr(n + ".octaves", 3)
        _enum(n, "coordSpace", "object")
        escala = 1.0 / max(m["escala"], 0.01)
        cmds.setAttr(n + ".scale", escala, escala, escala, type="double3")
        origen = n + ".outColorR"
    else:
        raise cp.ErrorPila("generador desconocido: {}".format(g))

    # ruido de borde: suma ruido a la señal antes del umbral
    if m.get("ruido_borde", 0.0) > 0.0 and g != "ruido":
        ruido = red.utilidad("aiNoise", suf + "_ruido_borde")
        cmds.setAttr(ruido + ".octaves", 2)
        _enum(ruido, "coordSpace", "object")
        e = 1.0 / max(m.get("escala_ruido", 4.0), 0.01)
        cmds.setAttr(ruido + ".scale", e, e, e, type="double3")
        f = m["ruido_borde"] * (hi - lo + 0.2)
        centrado = red.utilidad("aiRange", suf + "_ruido_centrado")
        cmds.connectAttr(ruido + ".outColor", centrado + ".input")
        cmds.setAttr(centrado + ".outputMin", -f)
        cmds.setAttr(centrado + ".outputMax", f)
        suma = red.utilidad("aiAdd", suf + "_ruido_suma")
        for c in "RGB":
            cmds.connectAttr(origen, suma + ".input1" + c)
        cmds.connectAttr(centrado + ".outColor", suma + ".input2")
        origen = suma + ".outColorR"

    for c in "RGB":
        cmds.connectAttr(origen, rango + ".input" + c)
    cmds.setAttr(rango + ".inputMin", lo)
    cmds.setAttr(rango + ".inputMax", hi)
    if salida_invertida:
        cmds.setAttr(rango + ".outputMin", 1.0)
        cmds.setAttr(rango + ".outputMax", 0.0)
    if m.get("contraste", 0.0):
        cmds.setAttr(rango + ".contrast", 1.0 + m["contraste"])
    return rango


def _mascara(red, capa):
    """Atributo float 0..opacidad con la máscara final de la capa."""
    m = capa["mascara"]
    rango = _senal(red, capa["id"], m)
    ultimo = rango + ".outColor"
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


def _canal(red, pila, canal, mascaras):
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

def compilar(objeto, pila=None):
    """Borra la red de capas del objeto y la vuelve a crear desde la pila.

    Si se pasa ``pila`` se guarda antes en el objeto. Devuelve el material."""
    t = _transform(objeto)
    cmds.undoInfo(openChunk=True, chunkName="Materials: capas")
    try:
        if pila is not None:
            guardar_pila(t, pila)
        pila = leer_pila(t)
        borrar_red(t)
        red = _Red(t)
        material = cmds.shadingNode("openPBRSurface", asShader=True, name=red.base)
        red.nodos.append(material)
        mascaras = {}
        for capa in pila["capas"]:
            if capa["visible"] and capa["mascara"]:
                mascaras[capa["id"]] = _mascara(red, capa)
        for canal in cp.ORDEN_CANALES:
            salida = _canal(red, pila, canal, mascaras)
            atributo = cp.CANALES[canal][1]
            cmds.connectAttr(salida, "{}.{}".format(material, atributo), force=True)
        grupo = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=red.base + "SG")
        red.nodos.append(grupo)
        cmds.connectAttr(material + ".outColor", grupo + ".surfaceShader", force=True)
        cmds.sets(t, edit=True, forceElement=grupo)
        _guardar_red(t, red.nodos)
        return material
    finally:
        cmds.undoInfo(closeChunk=True)
