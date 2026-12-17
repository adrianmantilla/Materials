"""Tercera sonda de Capas: qué forma de mezclar capas funciona de verdad en MtoA (fase 0).

    mayapy herramientas/capas_sonda_mezcla.py <carpeta_salida>

Lección de las sondas anteriores: con la operación «over» la capa superior no se ve (el alfa
de inputNA no parece llegar a Arnold); en la primera sonda el rojo salió porque la operación
había quedado en «overwrite». Aquí se prueban, con un aiFlat visto desde arriba:
  - aiLayerRgba en «overwrite» con mix 1 / 0,5 / 0 y con mix conectado a una máscara.
  - blendColors de Maya con blender fijo y conectado.
  - aiLayerFloat con mix conectado (desconectando antes color del aiFlat).
"""

import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from capas_sonda_capas import pixel_central  # noqa: E402


def main():
    salida = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "capas_sonda3")
    os.makedirs(salida, exist_ok=True)
    import maya.standalone
    maya.standalone.initialize(name="python")
    from maya import cmds
    cmds.loadPlugin("mtoa", quiet=True)
    print("Maya", cmds.about(version=True), "MtoA", cmds.pluginInfo("mtoa", query=True, version=True))
    cmds.file(new=True, force=True)
    plano = cmds.polyPlane(width=10, height=10)[0]
    camara, _ = cmds.camera()
    cmds.setAttr(camara + ".translateY", 30)
    cmds.setAttr(camara + ".rotateX", -90)
    flat = cmds.shadingNode("aiFlat", asShader=True)
    sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True)
    cmds.connectAttr(flat + ".outColor", sg + ".surfaceShader")
    cmds.sets(plano, edit=True, forceElement=sg)
    cmds.setAttr("defaultRenderGlobals.currentRenderer", "arnold", type="string")
    import mtoa.core
    mtoa.core.createOptions()
    cmds.setAttr("defaultArnoldDriver.ai_translator", "png", type="string")
    cmds.setAttr("defaultArnoldRenderOptions.AASamples", 1)
    i_render = [0]

    def limpiar_flat():
        for a in ("color", "colorR", "colorG", "colorB"):
            for origen in cmds.listConnections(flat + "." + a, source=True, destination=False, plugs=True) or []:
                cmds.disconnectAttr(origen, flat + "." + a)
        cmds.setAttr(flat + ".color", 0, 0, 1, type="double3")  # azul = no llega nada

    def render():
        i_render[0] += 1
        prefijo = os.path.join(salida, "r{:02d}".format(i_render[0]))
        cmds.setAttr("defaultArnoldDriver.prefix", prefijo, type="string")
        cmds.arnoldRender(width=32, height=32, camera=camara, batch=True)
        hechos = sorted(glob.glob(prefijo + "*.png"))
        return pixel_central(hechos[-1]) if hechos else None

    def linea(texto, esperado):
        print("{:55s} -> {}   (esperado {})".format(texto, render(), esperado), flush=True)

    # máscaras constantes de prueba
    uno = cmds.shadingNode("aiRange", asUtility=True, name="mascara_uno")
    cmds.setAttr(uno + ".input", 1, 1, 1, type="double3")
    sv = cmds.shadingNode("aiStateVector", asUtility=True, name="normal")
    cmds.setAttr(sv + ".variable", 6)  # N (lista: Ro Rd Po P dPdx dPdy N ...)
    arriba = cmds.shadingNode("aiRange", asUtility=True, name="mascara_arriba")
    for c in "RGB":
        cmds.connectAttr(sv + ".outValueY", arriba + ".input" + c)
    cmds.setAttr(arriba + ".inputMin", 0.6)
    cmds.setAttr(arriba + ".inputMax", 0.95)

    print("\n-- control")
    limpiar_flat()
    linea("0 aiFlat sin conectar", "azul 0,0,254")

    print("\n-- aiLayerRgba en overwrite")
    capas = cmds.shadingNode("aiLayerRgba", asUtility=True)
    for i, c in ((1, (0.5, 0.5, 0.5)), (2, (1.0, 0.0, 0.0))):
        cmds.setAttr("{}.enable{}".format(capas, i), True)
        cmds.setAttr("{}.input{}".format(capas, i), *c, type="double3")
        cmds.setAttr("{}.input{}A".format(capas, i), 1.0)
        cmds.setAttr("{}.operation{}".format(capas, i), 0)  # overwrite
        cmds.setAttr("{}.mix{}".format(capas, i), 1.0)
    limpiar_flat()
    cmds.connectAttr(capas + ".outColor", flat + ".color")
    linea("1 overwrite mix2=1", "rojo 254,0,0")
    cmds.setAttr(capas + ".mix2", 0.5)
    linea("2 overwrite mix2=0.5", "191,64,64")
    cmds.setAttr(capas + ".mix2", 0.0)
    linea("3 overwrite mix2=0", "gris 127")
    cmds.connectAttr(uno + ".outColorR", capas + ".mix2", force=True)
    linea("4 overwrite mix2<-máscara 1", "rojo")
    cmds.connectAttr(arriba + ".outColorR", capas + ".mix2", force=True)
    linea("5 overwrite mix2<-máscara arriba (N.y=1)", "rojo")
    cmds.setAttr(capas + ".operation2", 26)  # over
    linea("6 over mix2<-máscara arriba", "¿?")

    print("\n-- blendColors de Maya")
    bc = cmds.shadingNode("blendColors", asUtility=True)
    cmds.setAttr(bc + ".color1", 1, 0, 0, type="double3")   # capa de encima
    cmds.setAttr(bc + ".color2", 0.5, 0.5, 0.5, type="double3")  # lo de debajo
    limpiar_flat()
    cmds.connectAttr(bc + ".output", flat + ".color")
    cmds.setAttr(bc + ".blender", 1.0)
    linea("7 blendColors blender=1", "rojo")
    cmds.setAttr(bc + ".blender", 0.5)
    linea("8 blendColors blender=0.5", "191,64,64")
    cmds.connectAttr(arriba + ".outColorR", bc + ".blender", force=True)
    linea("9 blendColors blender<-máscara arriba", "rojo")

    print("\n-- aiLayerFloat")
    lf = cmds.shadingNode("aiLayerFloat", asUtility=True)
    for i, v in ((1, 0.2), (2, 0.8)):
        cmds.setAttr("{}.enable{}".format(lf, i), True)
        cmds.setAttr("{}.input{}".format(lf, i), v)
        cmds.setAttr("{}.mix{}".format(lf, i), 1.0)
    limpiar_flat()
    for c in "RGB":
        cmds.connectAttr(lf + ".outValue", flat + ".color" + c)
    linea("10 aiLayerFloat mix2=1", "204 (0.8)")
    cmds.setAttr(lf + ".mix2", 0.5)
    linea("11 aiLayerFloat mix2=0.5", "127 (0.5)")
    cmds.connectAttr(arriba + ".outColorR", lf + ".mix2", force=True)
    linea("12 aiLayerFloat mix2<-máscara arriba", "204")

    print("\n-- horneado del caso 9 (blendColors con máscara)")
    limpiar_flat()
    cmds.connectAttr(bc + ".output", flat + ".color")
    try:
        from maya import OpenMaya as om
        carpeta = os.path.join(salida, "horneado")
        os.makedirs(carpeta, exist_ok=True)
        cmds.select(plano, replace=True)
        cmds.arnoldRenderToTexture(folder=carpeta, shader=flat, resolution=64, aa_samples=1)
        exr = sorted(glob.glob(os.path.join(carpeta, "*.exr")))[-1]
        img = om.MImage()
        img.readFromFile(exr)
        png = os.path.join(salida, "horneado.png")
        img.writeToFile(png, "png")
        print("{:55s} -> {}   (esperado rojo)".format("13 horneado blendColors", pixel_central(png)))
    except Exception as error:
        print("13 horneado falló:", error)
    print("RESULTADO: SONDA TERMINADA")
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
