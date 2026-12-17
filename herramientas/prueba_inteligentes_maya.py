"""Fase 4 de Capas: materiales inteligentes en Maya (mayapy, sin interfaz).

    /Applications/Autodesk/maya2027/Maya.app/Contents/bin/mayapy herramientas/prueba_inteligentes_maya.py <salida>

1. Renderiza con Arnold la miniatura de cada material inteligente incluido y la deja al
   lado de su JSON (scripts/materials/inteligentes/<nombre>.png).
2. Aplica seis de ellos, sin tocar nada, a un bidón, una taquilla y una farola, y renderiza
   cada combinación: el mismo material tiene que verse bien en los tres.
3. Hace dos hojas de contacto en la salida: fase4_hoja_miniaturas.png y fase4_hoja_trio.png.

Escribe registro.txt con «RESULTADO: OK» o la lista de fallos.
"""

import json
import os
import struct
import sys
import time
import traceback
import zlib

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))
sys.path.insert(0, os.path.join(RAIZ, "herramientas"))

SALIDA = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.expanduser("~"),
                                                                             "materials_prueba_inteligentes"))
TRIO = ("Metal pintado viejo azul", "Hierro fundido pintado de negro", "Acero oxidado",
        "Madera pintada desconchada", "Plástico amarillo sucio", "Piedra con musgo")
fallos = []
lineas = []
datos = {"tiempos": {}}


def log(texto):
    print(texto)
    lineas.append(texto)


def comprobar(condicion, texto):
    log(("  OK   " if condicion else "  FALLO ") + texto)
    if not condicion:
        fallos.append(texto)
    return condicion


def escribir_png(ruta, pixeles, ancho, alto):
    """PNG RGB de 8 bits desde una lista de filas de bytes (sin Pillow)."""
    crudo = b"".join(b"\x00" + bytes(f) for f in pixeles)
    def trozo(tipo, cuerpo):
        return (struct.pack(">I", len(cuerpo)) + tipo + cuerpo +
                struct.pack(">I", zlib.crc32(tipo + cuerpo) & 0xFFFFFFFF))
    with open(ruta, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", struct.pack(">IIBBBBB", ancho, alto, 8, 2, 0, 0, 0)) +
                trozo(b"IDAT", zlib.compress(crudo, 6)) + trozo(b"IEND", b""))


def hoja(f0, rutas, columnas, lado, salida):
    """Rejilla de imágenes reducidas a ``lado`` px (vecino más cercano); huecos en gris."""
    filas_n = (len(rutas) + columnas - 1) // columnas
    ancho, alto = columnas * lado, filas_n * lado
    lienzo = [bytearray(b"\x30" * (ancho * 3)) for _ in range(alto)]
    for i, ruta in enumerate(rutas):
        if not ruta or not os.path.exists(ruta):
            continue
        rgb, w, h = f0.pixeles_png(ruta)
        ox, oy = (i % columnas) * lado, (i // columnas) * lado
        for y in range(lado):
            sy = y * h // lado
            fila = lienzo[oy + y]
            for x in range(lado):
                r, g, b = rgb[sy * w + x * w // lado]
                j = (ox + x) * 3
                fila[j:j + 3] = bytes((r, g, b))
    escribir_png(salida, lienzo, ancho, alto)
    return salida


def encuadrar(cmds, camara, caja, margen=1.15):
    """Acerca la cámara (sin girarla) hasta que la esfera que envuelve la caja llena el cuadro."""
    import math
    centro = [(caja[i] + caja[i + 3]) * 0.5 for i in range(3)]
    radio = 0.5 * math.sqrt(sum((caja[i + 3] - caja[i]) ** 2 for i in range(3)))
    forma = cmds.listRelatives(camara, shapes=True, fullPath=True)[0]
    focal = cmds.getAttr(forma + ".focalLength")
    apertura = cmds.getAttr(forma + ".horizontalFilmAperture") * 25.4   # pulgadas → mm
    medio = math.atan(apertura * 0.5 / focal)
    distancia = radio * margen / math.sin(medio)
    m = cmds.xform(camara, query=True, worldSpace=True, matrix=True)
    atras = (m[8], m[9], m[10])   # eje Z de la cámara: mira hacia -Z
    cmds.xform(camara, worldSpace=True, translation=[centro[i] + atras[i] * distancia for i in range(3)])


def media(f0, ruta):
    rgb, _, _ = f0.pixeles_png(ruta)
    return sum(sum(p) for p in rgb) / (3.0 * len(rgb))


def main():
    import maya.standalone
    maya.standalone.initialize(name="python")
    from maya import cmds
    cmds.loadPlugin("mtoa", quiet=True)
    import capas_fase0 as f0
    from materials import capas as cp
    from materials import capas_inteligentes as ci
    from materials import capas_maya as cm
    os.makedirs(SALIDA, exist_ok=True)

    log("\n1. Miniaturas de los materiales incluidos")
    lista = ci.listar("", ci.CARPETA_INCLUIDOS)
    comprobar(len(lista) >= 20, "{} materiales inteligentes incluidos".format(len(lista)))
    miniaturas = []
    for e in lista:
        cmds.file(new=True, force=True)
        import mtoa.core
        mtoa.core.createOptions()
        antes = set(cmds.ls())
        ruta = ci.ruta_miniatura(e["ruta"])
        if os.path.exists(ruta):
            os.remove(ruta)
        inicio = time.time()
        try:
            cm.miniatura(ci.cargar(e["ruta"])["pila"], ruta, tamano=192, muestras=4)
        except Exception:
            log(traceback.format_exc())
        datos["tiempos"]["miniatura " + e["nombre"]] = round(time.time() - inicio, 1)
        ok = comprobar(os.path.exists(ruta), "miniatura de {} ({} s)".format(
            e["nombre"], datos["tiempos"]["miniatura " + e["nombre"]]))
        if ok:
            brillo = media(f0, ruta)
            comprobar(brillo > 8, "  se ve algo (brillo medio {:.0f})".format(brillo))
        sobran = sorted(set(cmds.ls()) - antes)
        comprobar(not sobran, "  no deja nodos ({})".format(sobran[:5]))
        miniaturas.append(ruta)
    hoja(f0, miniaturas, 5, 192, os.path.join(SALIDA, "fase4_hoja_miniaturas.png"))

    log("\n2. El mismo material en bidón, taquilla y farola")
    por_nombre = {e["nombre"]: e for e in lista}
    trio = []
    for crear in (f0.crear_bidon, f0.crear_taquilla, f0.crear_farola):
        cmds.file(new=True, force=True)
        objeto = crear(cmds)
        nombre_obj = objeto.split("|")[-1]
        camara = f0.preparar_render(cmds, SALIDA)
        caja = cmds.exactWorldBoundingBox(objeto)
        if nombre_obj == "farola":
            caja = [caja[0], 250.0, caja[2], caja[3], caja[4], caja[5]]   # el farol y el fuste
        encuadrar(cmds, camara, caja)
        cmds.sets(objeto, edit=True, forceElement="initialShadingGroup")
        for nombre in TRIO:
            datos_int = ci.cargar(por_nombre[nombre]["ruta"])
            inicio = time.time()
            try:
                cm.compilar(objeto, ci.aplicar(datos_int))
            except Exception:
                log(traceback.format_exc())
                comprobar(False, "compilar {} en {}".format(nombre, nombre_obj))
                trio.append(None)
                continue
            datos["tiempos"]["{} en {}".format(nombre, nombre_obj)] = round(time.time() - inicio, 1)
            pila = cm.leer_pila(objeto)
            if any(c.get("variacion") for c in pila["capas"]):
                comprobar(any("_variacion" in n for n in cm.red_de(objeto)), "  la variación crea su ruido")
            sin = [c["nombre"] for c in pila["capas"] if c["mascara"] and
                   c["mascara"]["generador"] in cp.CALIBRABLES and not c["mascara"].get("calibracion")]
            comprobar(not sin, "{} en {}: máscaras calibradas ({} s)".format(
                nombre, nombre_obj, datos["tiempos"]["{} en {}".format(nombre, nombre_obj)]))
            for c in pila["capas"]:
                p = cp.percentiles_validos(c["mascara"]) if c["mascara"] else None
                if p:
                    datos["cobertura {} / {} / {}".format(nombre_obj, nombre, c["nombre"])] = round(
                        cp.cobertura_maxima(p), 3)
            ruta = f0.render(cmds, camara, SALIDA, "fase4_{}_{}".format(nombre_obj, ci.nombre_archivo(nombre)))
            comprobar(ruta is not None, "render {} en {}".format(nombre, nombre_obj))
            trio.append(ruta)
    # filas = materiales, columnas = objetos
    orden = [trio[o * len(TRIO) + m] for m in range(len(TRIO)) for o in range(3)]
    hoja(f0, orden, 3, 240, os.path.join(SALIDA, "fase4_hoja_trio.png"))


def terminar():
    try:
        main()
    except Exception:
        log(traceback.format_exc())
        fallos.append("excepción inesperada")
    log("")
    log("DATOS: " + json.dumps(datos, ensure_ascii=False))
    log("RESULTADO: OK" if not fallos else "RESULTADO: {} FALLOS\n - ".format(len(fallos)) + "\n - ".join(fallos))
    os.makedirs(SALIDA, exist_ok=True)
    with open(os.path.join(SALIDA, "registro.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")


if __name__ == "__main__":
    terminar()
    os._exit(0)
