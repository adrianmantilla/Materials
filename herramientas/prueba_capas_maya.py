"""Prueba de la pestaña Capas en Maya, sin interfaz (fase 1).

    /Applications/Autodesk/maya2027/Maya.app/Contents/bin/mayapy herramientas/prueba_capas_maya.py <carpeta_salida>

Monta el bidón de la fase 0 con el código real (``materials.capas`` y ``capas_maya``) y
comprueba: la red se crea y se asigna, cada capa se VE en el render de Arnold (se compara
el render con y sin cada capa), recompilar no deja nodos sueltos, la pila se guarda en el
objeto, un solo Ctrl+Z deshace un cambio, renombrar el objeto no rompe nada, más de 7
capas se encadenan y todos los generadores y filtros se montan.

Deja en la carpeta los PNG (para mirarlos) y ``capas_fase1.ma``. Termina con
«RESULTADO: OK» o con la lista de fallos.
"""

import json
import os
import sys
import traceback
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))
sys.path.insert(0, os.path.join(RAIZ, "herramientas"))

fallos = []
datos = {}


def comprobar(condicion, texto):
    print(("  ok    " if condicion else "  FALLO ") + texto, flush=True)
    if not condicion:
        fallos.append(texto)
    return condicion


def pila_bidon(cp, oxido=0.12, con_polvo=True):
    p = cp.nueva_pila()
    cp.nueva_capa(p, "Acero", {"color_base": "#8c8f94", "rugosidad": 0.35, "metal": 1.0})
    cp.nueva_capa(p, "Pintura roja", {"color_base": "#b3241b", "rugosidad": 0.45, "metal": 0.0},
                  mascara=cp.nueva_mascara("bordes", cantidad=0.08, dureza=0.6, invertir=True, ruido_borde=0.5,
                                           escala_ruido=3.0))
    cp.nueva_capa(p, "Óxido", {"color_base": "#6b2c12", "rugosidad": 0.85, "metal": 0.0},
                  mascara=cp.nueva_mascara("huecos", radio=6.0, cantidad=oxido, dureza=0.5, ruido_borde=0.6,
                                           escala_ruido=5.0))
    if con_polvo:
        cp.nueva_capa(p, "Polvo", {"color_base": "#a39680", "rugosidad": 0.95, "metal": 0.0},
                      mascara=cp.nueva_mascara("direccion", eje="+Y", cantidad=0.25, dureza=0.8),
                      canales=["color_base", "rugosidad"])
    return p


def main():
    salida = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "capas_fase1")
    os.makedirs(salida, exist_ok=True)
    import maya.standalone
    maya.standalone.initialize(name="python")
    from maya import cmds
    print("Maya", cmds.about(version=True), "-", cmds.about(operatingSystem=True))
    try:
        cmds.loadPlugin("mtoa", quiet=True)
        print("MtoA", cmds.pluginInfo("mtoa", query=True, version=True))
        cmds.undoInfo(state=True, infinity=True)
        _pruebas(cmds, salida)
    except Exception:
        sys.stdout.flush()
        traceback.print_exc()
        fallos.append("excepción inesperada")
    with open(os.path.join(salida, "informe.json"), "w") as f:
        json.dump({"datos": datos, "fallos": fallos}, f, indent=2, ensure_ascii=False)
    print()
    print("DATOS:", json.dumps(datos, ensure_ascii=False))
    print("RESULTADO: OK" if not fallos else "RESULTADO: {} FALLOS\n - ".format(len(fallos)) + "\n - ".join(fallos))
    sys.stdout.flush()
    os._exit(0 if not fallos else 1)


def _extremos_exr(cm, ruta):
    """(mínimos, máximos) por canal de un EXR, con el oiiotool de MtoA."""
    import subprocess
    herramienta = cm._oiiotool()
    if not herramienta:
        return None
    try:
        texto = subprocess.run([herramienta, "--stats", ruta], capture_output=True, text=True,
                               timeout=60).stdout
    except Exception:
        return None
    lineas = {}
    for linea in texto.splitlines():
        linea = linea.strip()
        for clave in ("Stats Min:", "Stats Max:"):
            if linea.startswith(clave):
                numeros = []
                for trozo in linea[len(clave):].split():
                    try:
                        numeros.append(round(float(trozo), 4))
                    except ValueError:
                        pass
                lineas[clave] = numeros
    if "Stats Min:" not in lineas or "Stats Max:" not in lineas:
        return None
    return lineas["Stats Min:"], lineas["Stats Max:"]


def _pruebas(cmds, salida):
    import capas_fase0 as f0
    from materials import capas as cp
    from materials import capas_maya as cm

    cmds.file(new=True, force=True)
    bidon = f0.crear_bidon(cmds)
    camara = f0.preparar_render(cmds, salida)

    print("\n0. Señales crudas (para mirar dónde da cada generador)")
    plano = cmds.shadingNode("aiFlat", asShader=True, name="ver_senal")
    grupo = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="ver_senalSG")
    cmds.connectAttr(plano + ".outColor", grupo + ".surfaceShader")
    cmds.sets(bidon, edit=True, forceElement=grupo)
    for nombre, tipo, ajustes in (("curvatura_convexa", "aiCurvature", {"output": "convex", "radius": 2.5}),
                                  ("curvatura_concava", "aiCurvature", {"output": "concave", "radius": 2.5}),
                                  ("oclusion", "aiAmbientOcclusion", {"farClip": 6.0, "falloff": 0.5})):
        n = cmds.shadingNode(tipo, asUtility=True, name="ver_" + nombre)
        for a, v in ajustes.items():
            if isinstance(v, str):
                cm._enum(n, a, v)
            else:
                cmds.setAttr(n + "." + a, v)
        cmds.connectAttr(n + ".outColor", plano + ".color", force=True)
        ruta = f0.render(cmds, camara, salida, "fase1_senal_" + nombre)
        comprobar(ruta is not None, "render de la señal {}".format(nombre))
    cmds.delete(grupo)   # el bidón se queda sin material: calibrar tiene que arreglárselas

    print("\n1. Montar la red")
    pila = pila_bidon(cp)
    material = cm.compilar(bidon, pila)
    comprobar(cmds.objExists(material) and cmds.nodeType(material) == "openPBRSurface",
              "material creado: {}".format(material))
    forma = cmds.listRelatives(bidon, shapes=True, fullPath=True)[0]
    grupos = cmds.listConnections(forma, type="shadingEngine") or []
    comprobar(any(cmds.listConnections(g + ".surfaceShader") == [material] for g in grupos),
              "el bidón tiene asignado el material de capas")
    for canal in cp.ORDEN_CANALES:
        atributo = cp.CANALES[canal][1]
        if atributo is None:   # la altura va por el bump; se comprueba en la sección 10
            continue
        origen = cmds.listConnections(material + "." + atributo, source=True, destination=False) or []
        comprobar(bool(origen), "{} conectado ({})".format(atributo, origen))
    n_nodos = len(cm.red_de(bidon))
    datos["nodos_bidon"] = n_nodos
    guardada = cm.leer_pila(bidon)
    comprobar([c["id"] for c in guardada["capas"]] == [c["id"] for c in pila["capas"]],
              "la pila se guarda en el objeto")
    for capa in guardada["capas"]:
        m = capa["mascara"]
        if m and m["generador"] in cp.CALIBRABLES:
            cal = m.get("calibracion") or {}
            p = cal.get("p") or []
            if comprobar(len(p) == 101 and cal.get("pixeles", 0) > 1000,
                         "máscara {} calibrada ({} píxeles)".format(m["generador"], cal.get("pixeles"))):
                datos["percentiles_" + m["generador"]] = {k: round(p[k], 4) for k in (0, 5, 50, 80, 90, 95, 99, 100)}
    import time
    inicio = time.time()
    cm.compilar(bidon)
    datos["segundos_recompilar_sin_calibrar"] = round(time.time() - inicio, 2)
    inicio = time.time()
    cm.calibrar_pila(bidon, cm.leer_pila(bidon), forzar=True)
    datos["segundos_calibrar_2_mascaras"] = round(time.time() - inicio, 2)

    print("\n2. Cada capa se ve en el render")
    rutas = {}
    for n_visibles, nombre in ((1, "a_acero"), (2, "b_pintura"), (3, "c_oxido"), (4, "d_polvo")):
        p = pila_bidon(cp)
        for i, capa in enumerate(p["capas"]):
            capa["visible"] = i < n_visibles
        cm.compilar(bidon, p)
        rutas[nombre] = f0.render(cmds, camara, salida, "fase1_" + nombre)
    if comprobar(all(rutas.values()), "Arnold deja las cuatro imágenes"):
        difs = {}
        for a, b in (("a_acero", "b_pintura"), ("b_pintura", "c_oxido"), ("c_oxido", "d_polvo")):
            difs[b] = round(f0.diferencia_media(rutas[a], rutas[b]), 2)
        datos["diferencia_por_capa"] = difs
        comprobar(difs["b_pintura"] > 5.0, "la pintura se ve sobre el acero ({})".format(difs["b_pintura"]))
        a, _, _ = f0.pixeles_png(rutas["b_pintura"])
        b, _, _ = f0.pixeles_png(rutas["c_oxido"])
        cambiados = sum(1 for pa, pb in zip(a, b) if max(abs(x - y) for x, y in zip(pa, pb)) > 15) / float(len(a))
        datos["oxido_pixeles_cambiados"] = round(cambiados, 4)
        comprobar(cambiados > 0.004, "el óxido se ve en los huecos ({:.2%} de píxeles cambian claramente)".format(
            cambiados))
        comprobar(difs["d_polvo"] > 0.5, "el polvo se ve arriba ({})".format(difs["d_polvo"]))
        rgb, _, _ = f0.pixeles_png(rutas["b_pintura"])
        rojos = sum(1 for r, g, b in rgb if r > g * 1.6 and r > 30) / float(len(rgb))
        datos["pixeles_rojos"] = round(rojos, 3)
        comprobar(rojos > 0.05, "hay pintura roja ({:.0%})".format(rojos))

    print("\n3. Recompilar no deja nodos sueltos")
    cm.compilar(bidon, pila_bidon(cp))
    antes = set(cmds.ls("CP_*"))
    cm.compilar(bidon)
    cm.compilar(bidon)
    despues = set(cmds.ls("CP_*"))
    comprobar(len(antes) == len(despues), "mismos nodos CP_ tras compilar dos veces más ({} / {})".format(
        len(antes), len(despues)))
    comprobar(len(cm.red_de(bidon)) == n_nodos, "la red tiene los mismos nodos ({})".format(len(cm.red_de(bidon))))

    print("\n4. Un solo Ctrl+Z deshace un cambio")
    cmds.flushUndo()
    cm.compilar(bidon, pila_bidon(cp, con_polvo=False))
    comprobar(len(cm.leer_pila(bidon)["capas"]) == 3, "pila de 3 capas compilada")
    cmds.undo()
    capas_tras_deshacer = len(cm.leer_pila(bidon)["capas"])
    comprobar(capas_tras_deshacer == 4, "tras Ctrl+Z vuelve la pila de 4 capas ({})".format(capas_tras_deshacer))
    mat = cm.material_de(bidon)
    comprobar(bool(mat) and len(cm.red_de(bidon)) == n_nodos,
              "tras Ctrl+Z la red vuelve entera ({} nodos)".format(len(cm.red_de(bidon))))

    print("\n5. Renombrar el objeto")
    nuevo = cmds.rename(bidon, "bidon_renombrado")
    viejos = set(cm.red_de(nuevo))
    uuid_material = cmds.ls(cm.material_de(nuevo), uuid=True)
    viejos = {n for n in viejos if cmds.nodeType(n) not in ("openPBRSurface", "shadingEngine")}
    cm.compilar(nuevo)
    comprobar(not any(cmds.objExists(n) for n in viejos), "la red vieja se borra aunque el objeto cambie de nombre")
    comprobar(uuid_material == cmds.ls(cm.material_de(nuevo), uuid=True),
              "el material se conserva (mismo nodo) entre compilaciones")
    comprobar(cmds.objExists("CP_bidon_renombrado"), "la red nueva lleva el nombre nuevo")
    bidon = cmds.rename(nuevo, "bidon")
    cm.compilar(bidon)

    print("\n6. Más de 7 capas se encadenan")
    otro = cmds.polyCube(name="caja_capas", width=40, height=40, depth=40)[0]
    cmds.setAttr(otro + ".translate", 90, 20, 0, type="double3")
    p = cp.nueva_pila()
    for i in range(12):
        tono = "#{:02x}{:02x}{:02x}".format(40 + i * 15, 200 - i * 12, 80 + i * 10)
        cp.nueva_capa(p, "Mancha {}".format(i + 1), {"color_base": tono, "rugosidad": 0.3 + i * 0.05, "metal": 0.0},
                      mascara=cp.nueva_mascara("ruido", escala=8.0 + i, cantidad=0.25, dureza=0.6))
    cm.compilar(otro, p)
    comprobar(cmds.objExists("CP_caja_capas_color_base_2"), "segundo nodo de la cadena de color")
    comprobar(cmds.objExists("CP_caja_capas_rugosidad_2"), "segundo nodo de la cadena de rugosidad")
    ruta = f0.render(cmds, camara, salida, "fase1_cadena_12_capas")
    if comprobar(ruta is not None, "Arnold renderiza la cadena de 12 capas"):
        d, _ = f0.desviacion(ruta)
        comprobar(d > 8, "la caja tiene manchas (desviación {:.1f})".format(d))

    print("\n7. Todos los generadores y filtros se montan")
    esfera = cmds.polySphere(name="esfera_capas", radius=20)[0]
    cmds.setAttr(esfera + ".translate", -90, 20, 0, type="double3")
    p = cp.nueva_pila()
    cp.nueva_capa(p, "Base", {"color_base": "#cccccc"})
    for g, extra in (("bordes", {}), ("huecos", {}), ("direccion", {"eje": "-Y"}), ("direccion", {"eje": "+X"}),
                     ("altura", {"desde": 0, "hasta": 15}), ("ruido", {"contraste": 0.5}),
                     ("bordes", {"nivel": [0.2, 0.8], "invertir": True, "ruido_borde": 0.5})):
        cp.nueva_capa(p, g, {"color_base": "#3366aa"}, mascara=cp.nueva_mascara(g, **extra))
    try:
        cm.compilar(esfera, p)
        comprobar(True, "pila con todos los generadores compilada")
    except Exception as error:
        traceback.print_exc()
        comprobar(False, "pila con todos los generadores: {}".format(error))
    ruta = f0.render(cmds, camara, salida, "fase1_generadores")
    comprobar(ruta is not None, "Arnold renderiza la esfera con todos los generadores")

    print("\n8. Quitar las capas")
    cm.borrar_red(esfera)
    comprobar(not cm.red_de(esfera) and not cmds.ls("CP_esfera_capas*"), "borrar la red no deja nodos CP_")

    print("\n9. Horneado para el visor (fase 3)")
    _horneado(cmds, cp, cm, f0, bidon, camara, salida, [otro, esfera])

    print("\n10. Relieve por capa (fase 4b)")
    _relieve(cmds, cp, cm, f0, bidon, camara, salida, [otro, esfera])

    print("\n11. Biblioteca de grunge (fase 4b)")
    _grunge(cmds, cp, cm, f0, bidon, camara, salida, [otro, esfera])

    print("\n12. Máscara según otra capa (fase 4b)")
    _segun_capa(cmds, cp, cm, f0, bidon, camara, salida)

    print("\n13. Mapas de malla suavizados (fase 4b)")
    _mapas_malla(cmds, cp, cm, f0, bidon, camara, salida)

    cmds.file(rename=os.path.join(salida, "capas_fase1.ma"))
    cmds.file(save=True, type="mayaAscii")


# zona del bidón en los renders de 480 px de cam_bidon (el fondo diluye las diferencias)
CAJA_BIDON = (140, 70, 190, 290)


def _relieve(cmds, cp, cm, f0, bidon, camara, salida, ocultar):
    for n in ocultar:
        if cmds.objExists(n):
            cmds.setAttr(n + ".visibility", False)
    pila = cm.leer_pila(bidon)
    for c in pila["capas"]:
        if "altura" not in c["canales"]:
            c["canales"].append("altura")
        c["valores"]["altura"] = 0.5
    cm.compilar(bidon, pila)
    vivo = cm.material_de(bidon)
    normal = cm._atributo_normal(vivo)
    comprobar(normal is not None, "el openPBRSurface tiene entrada de normal ({})".format(normal))
    comprobar(not [n for n in cm.red_de(bidon) if cmds.nodeType(n) == "aiBump2d"], "sin alturas distintas no hay bump")
    plano = f0.render(cmds, camara, salida, "fase4b_sin_relieve")
    # la pintura (capa 1) más alta que el acero: los saltados tienen canto. Saltados por todo
    # el cuerpo (encima, con la altura del acero) para que haya cantos fuera de los aros
    pila["capas"][0]["valores"]["altura"] = 0.3
    pila["capas"][1]["valores"]["altura"] = 0.7
    pila["capas"][0]["variacion"] = {"altura": 0.5, "escala": 2.0}
    pila["capas"][1]["variacion"] = {"altura": 0.05, "escala": 4.0}
    cp.nueva_capa(pila, "Saltados", {"color_base": "#8c8f94", "rugosidad": 0.35, "metal": 1.0, "altura": 0.3},
                  mascara=cp.nueva_mascara("textura", grunge="saltados", escala=40.0, cantidad=0.12))
    pila["relieve"] = 1.5
    inicio = time.time()
    cm.compilar(bidon, pila)
    bumps = [n for n in cm.red_de(bidon) if cmds.nodeType(n) == "aiBump2d"]
    comprobar(len(bumps) == 1, "un aiBump2d con relieve")
    comprobar(bool(bumps) and cm._conectado(vivo + "." + normal) == bumps[0], "el bump entra en la normal del material")
    con = f0.render(cmds, camara, salida, "fase4b_con_relieve")
    datos["tiempo_render_relieve"] = round(time.time() - inicio, 1)
    if plano and con:
        d = f0.diferencia_media(plano, con, CAJA_BIDON)
        datos["diferencia_relieve"] = round(d, 2)
        comprobar(d > 1.0, "el relieve se ve en el bidón ({:.2f})".format(d))
    # primer plano para juzgar el canto de los saltados
    forma = (cmds.listRelatives(camara, shapes=True) or [camara])[0]
    focal = cmds.getAttr(forma + ".focalLength")
    cmds.setAttr(forma + ".focalLength", focal * 3.0)
    f0.render(cmds, camara, salida, "fase4b_relieve_cerca")
    cmds.setAttr(forma + ".focalLength", focal)
    carpeta = os.path.join(salida, "horneado_relieve")
    info = cm.hornear(bidon, 512, carpeta=carpeta)
    horneado = info["material"]
    b = cm._conectado(horneado + "." + normal)
    comprobar(b is not None and cmds.nodeType(b) == "bump2d", "el material horneado lleva bump2d para el visor")
    extremos = _extremos_exr(cm, os.path.join(carpeta, "rugosidad_metal_{:03d}.exr".format(info["version"])))
    if extremos and len(extremos[1]) > 2:
        datos["extremos_altura"] = (extremos[0][2], extremos[1][2])
        comprobar(extremos[1][2] - extremos[0][2] > 0.1, "la altura se hornea en el canal B ({})".format(
            datos["extremos_altura"]))
    # quitar el relieve quita el bump (vivo y, al rehornear, horneado)
    pila["relieve"] = 0.0
    cm.compilar(bidon, pila)
    comprobar(not [n for n in cm.red_de(bidon) if cmds.nodeType(n) == "aiBump2d"], "relieve 0 = sin bump")
    comprobar(cm._conectado(vivo + "." + normal) is None, "y la normal del material queda libre")
    info = cm.hornear(bidon, 512, carpeta=carpeta)
    comprobar(cm._conectado(info["material"] + "." + normal) is None, "rehornear sin relieve quita el bump2d")
    pila["capas"] = [c for c in pila["capas"] if c["nombre"] != "Saltados"]
    cm.compilar(bidon, pila)


def _mapas_malla(cmds, cp, cm, f0, bidon, camara, salida):
    pila = cm.leer_pila(bidon)
    con_mapa = [c for c in pila["capas"] if c.get("mascara") and c["mascara"]["generador"] in ("bordes", "huecos")]
    comprobar(bool(con_mapa), "hay capas de bordes o huecos ({})".format([c["nombre"] for c in con_mapa]))
    inicio = time.time()
    vivo = f0.render(cmds, camara, salida, "fase4b_mapas_vivo")
    datos["render_vivo"] = round(time.time() - inicio, 1)
    for c in con_mapa:
        c["mascara"]["suavizado"] = 1.5
    inicio = time.time()
    cm.compilar(bidon, pila)
    datos["compilar_mapas_primera"] = round(time.time() - inicio, 1)
    imagenes = [n for n in cm.red_de(bidon) if cmds.nodeType(n) == "file" and n.endswith("_mapa")]
    comprobar(len(imagenes) == len(con_mapa), "una textura de mapa por máscara ({})".format(len(imagenes)))
    vivos = [n for n in cm.red_de(bidon) if cmds.nodeType(n) in ("aiCurvature", "aiAmbientOcclusion")]
    comprobar(not vivos, "sin curvatura ni AO en vivo ({})".format(vivos))
    carpeta = os.path.join(cm.carpeta_horneado(bidon), "mapas")
    # sin los .tx: Arnold los crea al renderizar y la segunda lista se toma tras un render
    mapas = sorted(f for f in os.listdir(carpeta) if not f.endswith(".tx")) if os.path.isdir(carpeta) else []
    comprobar(len([f for f in mapas if f.endswith(".exr")]) >= len(con_mapa), "mapas en {}: {}".format(carpeta, mapas))
    for f in mapas:
        e = _extremos_exr(cm, os.path.join(carpeta, f))
        datos.setdefault("extremos_mapas", {})[f] = e
        if e and f.endswith(".exr"):
            comprobar(min(e[0]) >= -0.01 and max(e[1]) <= 2.01, "mapa {} en rango ({})".format(f, e))
    inicio = time.time()
    cm.compilar(bidon, pila)
    datos["compilar_mapas_segunda"] = round(time.time() - inicio, 1)
    comprobar(datos["compilar_mapas_segunda"] < max(datos["compilar_mapas_primera"] * 0.6, 3.0),
              "la segunda compilación reutiliza los mapas ({} s frente a {} s)".format(
                  datos["compilar_mapas_segunda"], datos["compilar_mapas_primera"]))
    inicio = time.time()
    mapa = f0.render(cmds, camara, salida, "fase4b_mapas_suavizados")
    datos["render_mapas"] = round(time.time() - inicio, 1)
    if vivo and mapa:
        d = f0.diferencia_media(vivo, mapa, CAJA_BIDON)
        datos["diferencia_vivo_mapas"] = round(d, 2)
        comprobar(d < 25.0, "con mapas el bidón se parece al vivo ({:.2f})".format(d))
    forma = (cmds.listRelatives(camara, shapes=True) or [camara])[0]
    focal = cmds.getAttr(forma + ".focalLength")
    cmds.setAttr(forma + ".focalLength", focal * 3.0)
    f0.render(cmds, camara, salida, "fase4b_mapas_cerca")
    cmds.setAttr(forma + ".focalLength", focal)
    # más suavizado = otro mapa (y el viejo se borra)
    for c in con_mapa:
        c["mascara"]["suavizado"] = 4.0
    cm.compilar(bidon, pila)
    f0.render(cmds, camara, salida, "fase4b_mapas_suavizado_4cm")
    nuevos = sorted(f for f in os.listdir(carpeta) if not f.endswith(".tx"))
    comprobar(len(nuevos) == len(mapas) and nuevos != mapas, "suavizado nuevo = mapas nuevos ({})".format(nuevos))


def _segun_capa(cmds, cp, cm, f0, bidon, camara, salida):
    pila = cm.leer_pila(bidon)
    pintura = pila["capas"][1]
    comprobar(bool(pintura.get("mascara")), "la pintura tiene máscara ({})".format(pintura["nombre"]))
    antes = f0.render(cmds, camara, salida, "fase4b_sin_segun_capa")
    cp.nueva_capa(pila, "Óxido junto a los saltados", {"color_base": "#6b3a22", "rugosidad": 0.9, "metal": 0.0},
                  mascara=cp.nueva_mascara("capa", capa=pintura["id"], modo="alrededor"),
                  canales=["color_base", "rugosidad", "metal"])
    cm.compilar(bidon, pila)
    restas = [n for n in cm.red_de(bidon) if cmds.nodeType(n) == "aiSubtract"]
    comprobar(len(restas) == 1, "«alrededor» = máscara ampliada menos la original (aiSubtract)")
    con = f0.render(cmds, camara, salida, "fase4b_segun_capa_alrededor")
    if antes and con:
        d = f0.diferencia_media(antes, con, CAJA_BIDON)
        datos["diferencia_segun_capa"] = round(d, 2)
        comprobar(d > 0.5, "la franja de óxido se ve ({:.2f})".format(d))
    forma = (cmds.listRelatives(camara, shapes=True) or [camara])[0]
    focal = cmds.getAttr(forma + ".focalLength")
    cmds.setAttr(forma + ".focalLength", focal * 3.0)
    f0.render(cmds, camara, salida, "fase4b_segun_capa_cerca")
    cmds.setAttr(forma + ".focalLength", focal)
    # «dentro» = la misma zona que la pintura: sin aiSubtract
    pila = cm.leer_pila(bidon)
    pila["capas"][-1]["mascara"]["modo"] = "dentro"
    cm.compilar(bidon, pila)
    comprobar(not [n for n in cm.red_de(bidon) if cmds.nodeType(n) == "aiSubtract"], "«dentro» sin resta")
    # borrar la capa de referencia no rompe nada: la máscara queda vacía
    pila = cm.leer_pila(bidon)
    cp.quitar(pila, pintura["id"])
    try:
        cm.compilar(bidon, pila)
        comprobar(cm.leer_pila(bidon)["capas"][-1]["mascara"]["capa"] == "", "sin capa de referencia: máscara vacía")
    except Exception as error:
        traceback.print_exc()
        comprobar(False, "compilar sin la capa de referencia: {}".format(error))
    cmds.undo()


def _grunge(cmds, cp, cm, f0, bidon, camara, salida, ocultar):
    from materials import capas_grunge as cg
    for n in ocultar:
        if cmds.objExists(n):
            cmds.setAttr(n + ".visibility", False)
    pila = cm.leer_pila(bidon)
    pila["relieve"] = 1.5
    antes = f0.render(cmds, camara, salida, "fase4b_sin_grunge")
    # acero con arañazos en la rugosidad y surcos en la altura; la pintura se rompe por los
    # saltados; salpicaduras encima
    pila["capas"][0]["variacion"] = {"rugosidad": 0.5, "altura": 0.4, "escala": 30.0, "grunge": "aranazos_finos"}
    m = pila["capas"][1].get("mascara")
    if m:
        m["ruido_borde"] = 0.8
        m["grunge_borde"] = "saltados"
        m["escala_ruido"] = 40.0
    cp.nueva_capa(pila, "Salpicaduras", {"color_base": "#d8d2c0", "rugosidad": 0.7, "metal": 0.0, "altura": 0.6},
                  mascara=cp.nueva_mascara("textura", grunge="salpicaduras", escala=60.0, cantidad=0.06))
    inicio = time.time()
    cm.compilar(bidon, pila)
    datos["tiempo_compilar_grunge"] = round(time.time() - inicio, 1)
    tris = [n for n in cm.red_de(bidon) if cmds.nodeType(n) == "aiTriplanar"]
    comprobar(len(tris) == 3, "tres texturas de grunge en triplanar ({})".format(len(tris)))
    archivos = [cmds.getAttr(n + ".fileTextureName") for n in cm.red_de(bidon) if cmds.nodeType(n) == "file"]
    comprobar(archivos and all(os.path.exists(a) for a in archivos), "las texturas existen: {}".format(archivos))
    if tris:
        datos["triplanar_atributos"] = [a for a in ("cell", "cellRotate", "cellBlend", "offset", "blend", "coordSpace")
                                       if cmds.attributeQuery(a, node=tris[0], exists=True)]
    con = f0.render(cmds, camara, salida, "fase4b_con_grunge")
    # primer plano (focal ×3) para ver el detalle
    forma = (cmds.listRelatives(camara, shapes=True) or [camara])[0]
    focal = cmds.getAttr(forma + ".focalLength")
    cmds.setAttr(forma + ".focalLength", focal * 3.0)
    f0.render(cmds, camara, salida, "fase4b_grunge_cerca")
    cmds.setAttr(forma + ".focalLength", focal)
    if antes and con:
        d = f0.diferencia_media(antes, con, CAJA_BIDON)
        datos["diferencia_grunge"] = round(d, 2)
        comprobar(d > 0.3, "el grunge se ve en el render ({:.2f})".format(d))
    carpeta = os.path.join(salida, "horneado_grunge")
    inicio = time.time()
    info = cm.hornear(bidon, 1024, carpeta=carpeta)
    datos["tiempo_hornear_grunge_1k"] = round(time.time() - inicio, 1)
    ext = _extremos_exr(cm, os.path.join(carpeta, "color_base_{:03d}.exr".format(info["version"])))
    comprobar(ext is not None, "el horneado con grunge sale ({})".format(ext))
    # una miniatura con grunge
    ruta = os.path.join(salida, "fase4b_miniatura_grunge.png")
    cm.miniatura(pila, ruta)
    comprobar(os.path.exists(ruta), "miniatura con grunge")
    print("   biblioteca: {}".format(", ".join(cg.ids())))


def _horneado(cmds, cp, cm, f0, bidon, camara, salida, ocultar):
    import time
    for n in ocultar:
        cmds.setAttr(n + ".visibility", 0)
    vivo = cm.material_de(bidon)
    grupo = next(n for n in cm.red_de(bidon) if cmds.nodeType(n) == "shadingEngine")
    comprobar(cmds.attributeQuery("aiSurfaceShader", node=grupo, exists=True),
              "el shadingEngine tiene aiSurfaceShader (MtoA)")
    antes = f0.render(cmds, camara, salida, "fase3_vivo")
    carpeta = os.path.join(salida, "horneado")
    inicio = time.time()
    info = cm.hornear(bidon, 1024, carpeta=carpeta)
    datos["tiempo_hornear_1k"] = round(time.time() - inicio, 1)
    comprobar(datos["tiempo_hornear_1k"] < 60, "hornear 3 canales a 1K en menos de 1 min ({} s)".format(
        datos["tiempo_hornear_1k"]))
    comprobar(info is not None and info["material"], "material horneado: {}".format(info and info["material"]))
    for archivo in ("color_base", "rugosidad_metal"):
        ruta = os.path.join(carpeta, "{}_001.exr".format(archivo))
        comprobar(os.path.exists(ruta), "textura {}".format(os.path.basename(ruta)))
        extremos = _extremos_exr(cm, ruta)
        if extremos:
            datos["extremos_" + archivo] = extremos
            comprobar(max(extremos[1]) <= 1.0 and min(extremos[0]) >= 0.0,
                      "{} acotada a 0..1 (mín {}, máx {})".format(archivo, extremos[0], extremos[1]))
        else:
            comprobar(False, "oiiotool lee {}".format(os.path.basename(ruta)))
    comprobar(info["huella"] == cp.huella(cm.leer_pila(bidon)), "la huella del horneado es la de la pila")
    horneado = info["material"]
    comprobar(cm._conectado(grupo + ".surfaceShader") == horneado, "el visor usa el material horneado")
    comprobar(cm._conectado(grupo + ".aiSurfaceShader") == vivo, "Arnold sigue usando la red viva")
    despues = f0.render(cmds, camara, salida, "fase3_vivo_tras_hornear")
    if antes and despues:
        d = f0.diferencia_media(antes, despues)
        datos["diferencia_render_tras_hornear"] = round(d, 2)
        comprobar(d < 1.0, "hornear no cambia el render de Arnold ({:.2f})".format(d))
    # lo que ve el visor, renderizado con Arnold: se quita un momento aiSurfaceShader
    origen = cmds.listConnections(grupo + ".aiSurfaceShader", source=True, plugs=True)[0]
    cmds.disconnectAttr(origen, grupo + ".aiSurfaceShader")
    solo_horneado = f0.render(cmds, camara, salida, "fase3_horneado")
    cmds.connectAttr(origen, grupo + ".aiSurfaceShader")
    if antes and solo_horneado:
        d = f0.diferencia_media(antes, solo_horneado)
        datos["diferencia_vivo_horneado"] = round(d, 2)
        comprobar(d < 6.0, "el horneado se parece al vivo ({:.2f} de 255)".format(d))
    # recompilar conserva el horneado conectado; cambiar algo lo deja desactualizado
    pila = cm.leer_pila(bidon)
    pila["capas"][1]["opacidad"] = 0.5
    cm.compilar(bidon, pila)
    comprobar(cm._conectado(grupo + ".surfaceShader") == horneado, "recompilar conserva el horneado en el visor")
    comprobar(cm.horneado_de(bidon)["huella"] != cp.huella(cm.leer_pila(bidon)), "cambio tras hornear = desactualizado")
    info2 = cm.hornear(bidon, 512, carpeta=carpeta)
    comprobar(info2["version"] == 2 and info2["material"] == horneado, "volver a hornear reutiliza el material")
    comprobar(os.path.exists(os.path.join(carpeta, "color_base_002.exr")) and
              os.path.exists(os.path.join(carpeta, "color_base_001.exr")), "se guarda la versión anterior")
    info3 = cm.hornear(bidon, 512, carpeta=carpeta)
    comprobar(not [f for f in os.listdir(carpeta) if f.startswith(("color_base_001", "rugosidad_metal_001"))],
              "la versión de hace dos horneados se borra (con sus .tx): {}".format(sorted(os.listdir(carpeta))))
    cmds.undo()
    cmds.undo()
    comprobar(cm.horneado_de(bidon)["version"] == 1, "Ctrl+Z vuelve al horneado anterior")
    cmds.redo()
    comprobar(cm.quitar_horneado(bidon), "quitar el horneado")
    comprobar(cm._conectado(grupo + ".surfaceShader") == vivo and not cmds.objExists(horneado),
              "sin horneado el visor vuelve al material vivo")
    comprobar(cm._conectado(grupo + ".aiSurfaceShader") is None, "y aiSurfaceShader queda libre")
    cmds.undo()
    comprobar(cm.horneado_de(bidon) is not None, "Ctrl+Z devuelve el horneado")
    # quitar las capas se lleva también el horneado
    nodos = cm.horneado_de(bidon)["nodos"]
    cm.quitar(bidon)
    comprobar(not any(cmds.objExists(n) for n in nodos), "quitar capas borra también el horneado")
    cmds.undo()
    comprobar(cm.horneado_de(bidon) is not None and cm.material_de(bidon) is not None, "y Ctrl+Z lo devuelve todo")
    for n in ocultar:
        cmds.setAttr(n + ".visibility", 1)


if __name__ == "__main__":
    main()
