"""Segunda sonda de Capas: máscaras conectadas a las capas (fase 0).

    mayapy herramientas/capas_sonda_mascaras.py <carpeta_salida>

Un plano mirando hacia arriba (normal +Y) visto desde arriba con un aiFlat, así el píxel
central es el color tal cual, sin luces. Cada caso imprime el píxel central y lo esperado.
"""

import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from capas_sonda_capas import pixel_central  # noqa: E402


def main():
    salida = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "capas_sonda2")
    os.makedirs(salida, exist_ok=True)
    import maya.standalone
    maya.standalone.initialize(name="python")
    from maya import cmds
    cmds.loadPlugin("mtoa", quiet=True)
    print("Maya", cmds.about(version=True), "MtoA", cmds.pluginInfo("mtoa", query=True, version=True))
    for tipo in ("aiRange", "aiStateVector", "aiMixRgba", "aiMixShader", "aiCompositeRgba"):
        try:
            n = cmds.shadingNode(tipo, asUtility=True)
            print("\n==", tipo, ":", " ".join(sorted(a for a in cmds.listAttr(n, connectable=True) or []
                                                    if not a.startswith(("message", "caching", "frozen", "isHisto", "nodeState", "binMem")))))
            cmds.delete(n)
        except Exception as error:
            print("\n==", tipo, ": NO EXISTE", error)

    cmds.file(new=True, force=True)
    plano = cmds.polyPlane(width=10, height=10)[0]
    camara, forma = cmds.camera()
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

    def render(nombre):
        prefijo = os.path.join(salida, nombre)
        for viejo in glob.glob(prefijo + "*.png"):
            os.remove(viejo)
        cmds.setAttr("defaultArnoldDriver.prefix", prefijo, type="string")
        cmds.arnoldRender(width=32, height=32, camera=camara, batch=True)
        hechos = sorted(glob.glob(prefijo + "*.png"))
        return pixel_central(hechos[-1]) if hechos else None

    def capas_rgba():
        n = cmds.shadingNode("aiLayerRgba", asUtility=True)
        for i, c in ((1, (0.5, 0.5, 0.5)), (2, (1.0, 0.0, 0.0))):
            cmds.setAttr("{}.enable{}".format(n, i), True)
            cmds.setAttr("{}.input{}".format(n, i), *c, type="double3")
            cmds.setAttr("{}.input{}A".format(n, i), 1.0)
            cmds.setAttr("{}.mix{}".format(n, i), 1.0)
        cmds.connectAttr(n + ".outColor", flat + ".color", force=True)
        return n

    def caso(texto, esperado, nodo_mascara_attr=None, valor_mix=None):
        n = capas_rgba()
        if nodo_mascara_attr:
            cmds.connectAttr(nodo_mascara_attr, n + ".mix2", force=True)
        if valor_mix is not None:
            cmds.setAttr(n + ".mix2", valor_mix)
        print("{:60s} -> {}   (esperado {})".format(texto, render(texto.split()[0]), esperado))

    print()
    caso("A_mix2=1_sin_conectar", "rojo 255,0,0")
    # el mismo caso A horneado con arnoldRenderToTexture
    try:
        from maya import OpenMaya as om
        carpeta = os.path.join(salida, "horneado_A")
        os.makedirs(carpeta, exist_ok=True)
        cmds.select(plano, replace=True)
        cmds.arnoldRenderToTexture(folder=carpeta, shader=flat, resolution=64, aa_samples=1)
        exr = sorted(glob.glob(os.path.join(carpeta, "*.exr")))[-1]
        img = om.MImage()
        img.readFromFile(exr)
        png = os.path.join(salida, "horneado_A.png")
        img.writeToFile(png, "png")
        print("{:60s} -> {}   (esperado rojo)".format("A_horneado", pixel_central(png)))
    except Exception as error:
        print("A_horneado falló:", error)
    caso("B_mix2=0.5_sin_conectar", "mitad 191,64,64 aprox", valor_mix=0.5)
    caso("C_mix2=0_sin_conectar", "gris 127")

    r = cmds.shadingNode("aiRange", asUtility=True)
    cmds.setAttr(r + ".input", 1, 1, 1, type="double3")
    caso("D_mix2<-aiRange(input=1).outColorR", "rojo", r + ".outColorR")
    r0 = cmds.shadingNode("aiRange", asUtility=True)
    cmds.setAttr(r0 + ".input", 0, 0, 0, type="double3")
    caso("E_mix2<-aiRange(input=0).outColorR", "gris", r0 + ".outColorR")
    r_inv = cmds.shadingNode("aiRange", asUtility=True)
    cmds.setAttr(r_inv + ".input", 0, 0, 0, type="double3")
    cmds.setAttr(r_inv + ".outputMin", 1.0)
    cmds.setAttr(r_inv + ".outputMax", 0.0)
    caso("F_mix2<-aiRange(input=0,out 1..0).outColorR", "rojo", r_inv + ".outColorR")

    sv = cmds.shadingNode("aiStateVector", asUtility=True)
    nombres = cmds.attributeQuery("variable", node=sv, listEnum=True)[0].split(":")
    print("aiStateVector.variable:", nombres)
    cmds.setAttr(sv + ".variable", [n.split("=")[0] for n in nombres].index("N"))
    caso("G_mix2<-aiStateVector(N).outValueY", "rojo (normal Y=1)", sv + ".outValueY")
    rn = cmds.shadingNode("aiRange", asUtility=True)
    for c in "RGB":
        cmds.connectAttr(sv + ".outValueY", rn + ".input" + c, force=True)
    cmds.setAttr(rn + ".inputMin", 0.6)
    cmds.setAttr(rn + ".inputMax", 0.95)
    caso("H_mix2<-aiRange(N.y por inputR/G/B).outColorR", "rojo", rn + ".outColorR")

    # aiLayerFloat con mix conectado
    lf = cmds.shadingNode("aiLayerFloat", asUtility=True)
    for i, v in ((1, 0.2), (2, 0.8)):
        cmds.setAttr("{}.enable{}".format(lf, i), True)
        cmds.setAttr("{}.input{}".format(lf, i), v)
    cmds.setAttr(lf + ".mix1", 1.0)
    cmds.connectAttr(r + ".outColorR", lf + ".mix2", force=True)
    for c in "RGB":
        cmds.connectAttr(lf + ".outValue", flat + ".color" + c, force=True)
    print("{:60s} -> {}   (esperado 204 = 0.8)".format("I_aiLayerFloat mix2<-1", render("I")))

    # aiMixRgba, si existe
    try:
        mx = cmds.shadingNode("aiMixRgba", asUtility=True)
        cmds.setAttr(mx + ".input1", 0.5, 0.5, 0.5, type="double3")
        cmds.setAttr(mx + ".input2", 1, 0, 0, type="double3")
        cmds.connectAttr(rn + ".outColorR", mx + ".mix", force=True)
        cmds.connectAttr(mx + ".outColor", flat + ".color", force=True)
        print("{:60s} -> {}   (esperado rojo)".format("J_aiMixRgba mix<-N.y", render("J")))
    except Exception as error:
        print("J_aiMixRgba no disponible:", error)
    print("RESULTADO: SONDA TERMINADA")
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
