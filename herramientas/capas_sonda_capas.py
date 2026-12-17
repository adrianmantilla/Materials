"""Sonda de aiLayerRgba / aiLayerFloat: qué atributos tienen y cómo mezclan (fase 0 de Capas).

    mayapy herramientas/capas_sonda_capas.py <carpeta_salida>

Renderiza un plano pequeño con un aiFlat cuyo color sale de un nodo de capas:
capa 1 gris (0.5), capa 2 roja (1, 0, 0) con mix 1. Prueba cada operación y con o sin
alfa a 1, e imprime el píxel central. Así sabemos qué ajuste hace que la capa 2 tape a la 1.
"""

import glob
import os
import struct
import sys
import zlib


def pixel_central(ruta):
    with open(ruta, "rb") as f:
        datos = f.read()
    pos, idat = 8, b""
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
        if y == alto // 2:
            x = (ancho // 2) * canales
            return tuple(linea[x:x + 3])
        anterior = linea


def main():
    salida = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "capas_sonda")
    os.makedirs(salida, exist_ok=True)
    import maya.standalone
    maya.standalone.initialize(name="python")
    from maya import cmds
    cmds.loadPlugin("mtoa", quiet=True)
    print("Maya", cmds.about(version=True), "MtoA", cmds.pluginInfo("mtoa", query=True, version=True))

    for tipo in ("aiLayerRgba", "aiLayerFloat"):
        n = cmds.shadingNode(tipo, asUtility=True)
        print("\n==", tipo, "atributos con 1 o 2:")
        for a in sorted(cmds.listAttr(n) or []):
            if a.endswith("1") or a.endswith("2") or a.endswith("1A") or a.endswith("2A"):
                try:
                    v = cmds.getAttr(n + "." + a)
                except Exception:
                    v = "?"
                extra = ""
                try:
                    if cmds.attributeQuery(a, node=n, enum=True):
                        extra = " enum=" + cmds.attributeQuery(a, node=n, listEnum=True)[0]
                except Exception:
                    pass
                print("   {} = {}{}".format(a, v, extra))
        cmds.delete(n)

    cmds.file(new=True, force=True)
    plano = cmds.polyPlane(width=10, height=10)[0]
    cmds.setAttr(plano + ".rotateX", 90)
    camara, forma = cmds.camera()
    cmds.setAttr(camara + ".translateZ", 30)
    flat = cmds.shadingNode("aiFlat", asShader=True)
    sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True)
    cmds.connectAttr(flat + ".outColor", sg + ".surfaceShader")
    cmds.sets(plano, edit=True, forceElement=sg)
    capas = cmds.shadingNode("aiLayerRgba", asUtility=True)
    cmds.connectAttr(capas + ".outColor", flat + ".color")
    cmds.setAttr("defaultRenderGlobals.currentRenderer", "arnold", type="string")
    import mtoa.core
    mtoa.core.createOptions()
    cmds.setAttr("defaultArnoldDriver.ai_translator", "png", type="string")
    cmds.setAttr("defaultArnoldRenderOptions.AASamples", 1)
    cmds.setAttr(capas + ".enable1", True)
    cmds.setAttr(capas + ".enable2", True)
    cmds.setAttr(capas + ".input1", 0.5, 0.5, 0.5, type="double3")
    cmds.setAttr(capas + ".input2", 1.0, 0.0, 0.0, type="double3")
    cmds.setAttr(capas + ".mix2", 1.0)
    alfas = [a for a in (cmds.listAttr(capas) or []) if a in ("input1A", "input2A", "alpha1", "alpha2")]
    print("\natributos de alfa encontrados:", alfas)

    def render(nombre):
        prefijo = os.path.join(salida, nombre)
        for viejo in glob.glob(prefijo + "*.png"):
            os.remove(viejo)
        cmds.setAttr("defaultArnoldDriver.prefix", prefijo, type="string")
        cmds.arnoldRender(width=32, height=32, camera=camara, batch=True)
        hechos = sorted(glob.glob(prefijo + "*.png"))
        return pixel_central(hechos[-1]) if hechos else None

    print("\nbase (todo por defecto):", render("base"))
    operaciones = cmds.attributeQuery("operation2", node=capas, listEnum=True)[0].split(":")
    for i, op in enumerate(operaciones):
        cmds.setAttr(capas + ".operation2", i)
        print("operation2 = {:12s} -> {}".format(op, render("op_{}".format(i))))
    cmds.setAttr(capas + ".operation2", 0)
    for a in alfas:
        try:
            cmds.setAttr(capas + "." + a, 1.0)
        except Exception as e:
            print("no se pudo poner", a, e)
    if alfas:
        print("con alfas a 1:", render("alfa1"))
    print("RESULTADO: SONDA TERMINADA")
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
