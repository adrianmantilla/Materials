"""Prueba de la pestaña Capas con la interfaz de Maya (fase 2, herramienta de desarrollo).

Abre Maya con preferencias limpias y este script como orden de arranque (Mac):

    export MATERIALS_SALIDA="$HOME/Documents/DEV/capas_fase2_salida"
    MAYA_APP_DIR="$(mktemp -d)" /Applications/Autodesk/maya2027/Maya.app/Contents/MacOS/Maya \\
        -command 'python("import runpy; runpy.run_path(\\"<carpeta>/herramientas/prueba_capas_interfaz.py\\")")'

Hace lo que haría un alumno: selecciona el bidón, abre «Capas» desde el menú, añade
recetas de la Biblioteca (acero, pintura, óxido, tierra), elige máscaras y mueve
deslizadores con los controles de la pestaña. Comprueba la red de Arnold, Ctrl+Z (la
pestaña se entera), cambiar de objeto, «Quitar las capas» (vuelve el material de antes) y
mide cuánto tarda cada recompilación. Guarda capturas de la ventana y renders de Arnold
en MATERIALS_SALIDA, escribe «registro.txt» con «RESULTADO: OK» o la lista de fallos y
cierra Maya.
"""

import json
import os
import sys
import time
import traceback

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))
sys.path.insert(0, os.path.join(RAIZ, "herramientas"))
SALIDA = os.environ.get("MATERIALS_SALIDA") or os.path.join(os.path.expanduser("~"), "materials_prueba_capas")
lineas, fallos, datos = [], [], {"tiempos": {}}


def log(texto):
    lineas.append(texto)
    print(texto)


def comprobar(condicion, texto):
    log(("  ok    " if condicion else "  FALLO ") + texto)
    if not condicion:
        fallos.append(texto)
    return condicion


def main():
    from maya import cmds
    from materials.qt import QtCore, QtWidgets
    import materials.interfaz_maya as im
    from materials import capas as cp
    from materials import capas_maya as cm
    import capas_fase0 as f0

    os.makedirs(SALIDA, exist_ok=True)
    app = QtWidgets.QApplication.instance()

    import maya.utils

    def eventos():
        # los scriptJobs (Ctrl+Z, escena nueva) se atienden cuando Maya queda libre
        for _ in range(4):
            app.processEvents()
            maya.utils.processIdleEvents()
            app.processEvents()

    def esperar(segundos=1.5):
        """Deja correr los temporizadores de la ventana (la pestaña vigila la pila)."""
        fin = time.time() + segundos
        while time.time() < fin:
            eventos()
            time.sleep(0.05)

    def captura_pestana(nombre):
        """La pestaña entera, también lo que queda bajo el desplazamiento."""
        try:
            p.interior.grab().save(os.path.join(SALIDA, nombre + ".png"))
        except Exception as error:
            log("  (sin captura {}: {})".format(nombre, error))

    def captura(widget, nombre):
        try:
            widget.window().grab().save(os.path.join(SALIDA, nombre + ".png"))
        except Exception as error:
            log("  (sin captura {}: {})".format(nombre, error))

    def render(nombre):
        ruta = f0.render(cmds, camara, SALIDA, nombre)
        comprobar(ruta is not None, "render " + nombre)
        return ruta

    cmds.loadPlugin("mtoa", quiet=True)
    # proyecto propio dentro de la salida: el horneado escribe en <proyecto>/sourceimages
    # y no debe tocar el proyecto por defecto del usuario
    proyecto = os.path.join(SALIDA, "proyecto")
    os.makedirs(os.path.join(proyecto, "sourceimages"), exist_ok=True)
    cmds.workspace(proyecto, openWorkspace=True)
    cmds.workspace(fileRule=("sourceImages", "sourceimages"))
    cmds.file(new=True, force=True)
    cmds.undoInfo(state=True, infinity=True)
    im.iniciar()
    comprobar(cmds.menu(im.MENU, exists=True), "menú Materials")
    textos = [cmds.menuItem(i, query=True, label=True) for i in cmds.menu(im.MENU, query=True, itemArray=True) or []
              if not cmds.menuItem(i, query=True, divider=True)]
    comprobar(any("Capas" in x for x in textos), "el menú tiene «Capas» ({})".format(textos))
    comprobar(cmds.runTimeCommand("MaterialsCapas", exists=True), "orden MaterialsCapas (para atajo o estante)")

    bidon = f0.crear_bidon(cmds)
    camara = f0.preparar_render(cmds, SALIDA)
    cubo = cmds.polyCube(name="caja", width=40, height=40, depth=40)[0]
    cmds.setAttr(cubo + ".translate", 90, 20, -40, type="double3")
    viejo = cmds.shadingNode("lambert", asShader=True, name="material_viejo")
    cmds.setAttr(viejo + ".color", 0.1, 0.4, 0.1, type="double3")
    f0.asignar(cmds, bidon, viejo)
    grupo_viejo = viejo + "SG"

    # --- abrir desde el menú con el bidón seleccionado (la pestaña viene apagada) ---
    cmds.select(bidon, replace=True)
    im.capas()
    eventos()
    v = im.ventana()
    comprobar(v is not None, "ventana abierta")
    p = v.pestana_capas
    comprobar(v.pestanas.isTabVisible(v.pestanas.indexOf(p)), "la orden enciende la pestaña Capas")
    comprobar(v.pestanas.currentWidget() is p, "y la abre")
    comprobar(p.objeto and p.objeto.split("|")[-1] == "bidon", "objeto cargado: {}".format(p.objeto))
    comprobar(p.lista.count() == 0, "sin capas al empezar")
    captura(v, "fase2_0_vacia")

    def receta(nombre):
        r = v.biblioteca.receta(nombre)
        comprobar(r is not None, "receta «{}» en la Biblioteca".format(nombre))
        v.receta = dict(r)

    def compilar(etiqueta):
        """Lo que hace el temporizador tras la pausa; mide el tiempo."""
        if p._compilar_t.isActive():
            p._compilar_t.stop()
        inicio = time.time()
        p.compilar()
        eventos()
        datos["tiempos"][etiqueta] = round(time.time() - inicio, 2)
        log("  ({} s: {})".format(datos["tiempos"][etiqueta], etiqueta))

    def generador(nombre):
        p.combo_generador.setCurrentIndex(p.combo_generador.findData(nombre))
        eventos()

    # --- 1. acero entero ---
    log("\n1. Capas desde la Biblioteca")
    receta("Acero cepillado")
    p.anadir_receta()
    comprobar(p._compilar_t.isActive(), "añadir programa una recompilación")
    compilar("1 capa sin máscara")
    material = cm.material_de(bidon)
    comprobar(material is not None, "red creada: {}".format(material))
    forma = cmds.listRelatives(bidon, shapes=True, fullPath=True)[0]
    grupos = cmds.listConnections(forma, type="shadingEngine") or []
    comprobar(any((cmds.listConnections(g + ".surfaceShader") or [None])[0] == material for g in grupos),
              "el bidón tiene el material de capas")
    comprobar(cm.material_anterior(bidon) == grupo_viejo, "recuerda el material de antes ({})".format(
        cm.material_anterior(bidon)))

    # --- 2. pintura encima, salvo en los bordes ---
    receta("Pintura de coche roja")
    p.anadir_receta()
    generador("bordes")
    p.d_cantidad.caja.setValue(10.0)
    p.d_dureza.caja.setValue(0.6)
    p.casilla_invertir.setChecked(True)
    p.d_ruido_borde.caja.setValue(0.5)
    eventos()
    compilar("2 capas, calibra bordes")
    pila = cm.leer_pila(bidon)
    m = pila["capas"][1]["mascara"]
    comprobar(m and m["generador"] == "bordes" and m["invertir"] and abs(m["cantidad"] - 0.10) < 1e-6,
              "máscara de la pintura guardada en el objeto")
    comprobar(bool((m or {}).get("calibracion")), "máscara de bordes calibrada")
    p.d_cantidad.caja.setValue(14.0)
    compilar("cambiar cantidad (sin recalibrar)")
    comprobar(datos["tiempos"]["cambiar cantidad (sin recalibrar)"] < 1.0, "cambiar la cantidad no recalibra")

    # --- 3. óxido en huecos ---
    receta("Óxido")
    p.anadir_receta()
    generador("huecos")
    p.caja_radio.setValue(6.0)
    p.d_cantidad.caja.setValue(12.0)
    p.d_ruido_borde.caja.setValue(0.6)
    eventos()
    compilar("3 capas, calibra huecos")

    # --- 4. tierra arriba, solo color y rugosidad ---
    receta("Tierra seca")
    p.anadir_receta()
    generador("direccion")
    p.combo_eje.setCurrentIndex(p.combo_eje.findData("+Y"))
    p.d_cantidad.caja.setValue(25.0)
    p.casillas_canal["metal"].setChecked(False)
    p.campo_nombre.setText("Polvo")
    p.campo_nombre.editingFinished.emit()
    eventos()
    compilar("4 capas")
    pila = cm.leer_pila(bidon)
    comprobar([c["nombre"] for c in pila["capas"]] == ["Acero cepillado", "Pintura de coche roja", "Óxido", "Polvo"],
              "orden y nombres: {}".format([c["nombre"] for c in pila["capas"]]))
    comprobar("metal" not in pila["capas"][3]["canales"], "el polvo no toca el metal")
    comprobar(p.lista.item(0).text().startswith("Polvo"), "en la lista, arriba la capa de encima")
    datos["nodos"] = len(cm.red_de(bidon))
    for capa in pila["capas"]:
        pc = cp.percentiles_validos(capa["mascara"]) if capa["mascara"] else None
        if pc:
            datos["cobertura_maxima_" + capa["mascara"]["generador"]] = round(cp.cobertura_maxima(pc), 3)
    captura(v, "fase2_1_cuatro_capas")
    captura_pestana("fase2_1_pestana_polvo")
    p.lista.setCurrentRow(2)   # la pintura: máscara de bordes con sus controles
    eventos()
    captura_pestana("fase2_1_pestana_pintura")
    p.lista.setCurrentRow(0)
    eventos()
    con = render("fase2_bidon_cuatro_capas")

    # el mismo estado sin cada capa con máscara (para ver qué aporta cada una)
    for fila, nombre in ((1, "oxido"), (2, "pintura"), (0, "polvo")):
        item = p.lista.item(fila)
        item.setCheckState(QtCore.Qt.Unchecked)
        compilar("ocultar " + nombre)
        sin = render("fase2_bidon_sin_" + nombre)
        if con and sin:
            datos["diferencia_sin_" + nombre] = round(f0.diferencia_media(con, sin), 2)
            comprobar(datos["diferencia_sin_" + nombre] > 0.3, "la capa {} se ve (diferencia {})".format(
                nombre, datos["diferencia_sin_" + nombre]))
        p.lista.item(fila).setCheckState(QtCore.Qt.Checked)
        compilar("enseñar " + nombre)

    # --- 5. deslizadores en vivo: muchos cambios = una recompilación ---
    log("\n2. Cambios en vivo")
    for valor in (0.2, 0.4, 0.6, 0.8):
        p.d_rugosidad.caja.setValue(valor)
    comprobar(p._compilar_t.isActive(), "los cambios esperan a la pausa")
    compilar("cambiar rugosidad")
    comprobar(abs(cm.leer_pila(bidon)["capas"][3]["valores"]["rugosidad"] - 0.8) < 1e-6, "rugosidad nueva en el objeto")
    p.boton_color._en_vivo("#c8b89a")
    compilar("cambiar color")

    # relieve (fase 4b): subir la altura de la capa monta un aiBump2d; volver a 0,5 lo quita
    def bumps():
        return [n for n in cm.red_de(bidon) if cmds.nodeType(n) == "aiBump2d"]
    comprobar(not bumps(), "sin alturas distintas no hay relieve")
    p.d_altura.caja.setValue(0.7)
    p.d_var_altura.caja.setValue(0.3)
    p.caja_relieve.setValue(1.5)
    compilar("subir la altura")
    comprobar(len(bumps()) == 1, "la altura de la capa monta un aiBump2d")
    comprobar(abs(cm.leer_pila(bidon)["relieve"] - 1.5) < 1e-6, "relieve de la pila guardado en el objeto")
    render("fase4b_interfaz_relieve")

    # ocultar el óxido con la casilla y volver a enseñarlo
    item = p.lista.item(1)
    comprobar(item.text().startswith("Óxido"), "segunda fila = óxido")
    item.setCheckState(QtCore.Qt.Unchecked)
    compilar("ocultar óxido")
    comprobar(not cm.leer_pila(bidon)["capas"][2]["visible"], "óxido oculto en la pila")
    p.lista.item(1).setCheckState(QtCore.Qt.Checked)
    compilar("enseñar óxido")

    # --- fase 3: hornear para el visor ---
    log("\n2b. Hornear para el visor")

    def rojo_medio(ruta):
        rgb = f0.pixeles_png(ruta)[0]
        return (sum(q[0] for q in rgb) - sum(q[1] for q in rgb)) / float(max(1, len(rgb)))

    def foto_visor(nombre, roja=False):
        try:
            paneles = cmds.getPanel(visiblePanels=True) or []
            panel = next((x for x in paneles if cmds.getPanel(typeOf=x) == "modelPanel"), None)
            if panel:
                cmds.lookThru(panel, camara)
                cmds.modelEditor(panel, edit=True, displayAppearance="smoothShaded", displayTextures=True,
                                 displayLights="default", grid=False)
            ruta = os.path.join(SALIDA, nombre + ".png")
            # VP2 carga las texturas nuevas en segundo plano: a veces el playblast salía gris
            # (20-dic). Se espera y, si hace falta, se recargan y se repite
            for intento in range(3):
                if intento:
                    try:
                        cmds.ogs(reloadTextures=True)
                    except Exception:
                        pass
                for _ in range(3):
                    eventos()
                    cmds.refresh(force=True)
                cmds.playblast(completeFilename=ruta, format="image", compression="png", frame=[1], viewer=False,
                               showOrnaments=False, percent=100, widthHeight=(480, 480), forceOverwrite=True,
                               offScreen=True)
                if not roja or not os.path.exists(ruta) or rojo_medio(ruta) > 8.0:
                    break
            # con la pantalla del Mac en reposo el playblast sale vacío (todo a 0, ~1 KB)
            comprobar(os.path.exists(ruta) and f0.desviacion(ruta)[1] > 2.0,
                      "captura del visor {} no vacía (¿pantalla en reposo? usa caffeinate)".format(nombre))
            if roja:
                comprobar(rojo_medio(ruta) > 8.0, "el visor horneado enseña la pintura roja (rojo − verde = {:.1f})"
                          .format(rojo_medio(ruta)))
            return ruta
        except Exception as error:
            log("  (sin foto del visor {}: {})".format(nombre, error))

    foto_visor("fase3_visor_antes")
    comprobar(p.boton_hornear.isEnabled(), "botón Hornear activo")
    inicio = time.time()
    p.boton_hornear.click()
    eventos()
    datos["tiempos"]["hornear desde la pestaña"] = round(time.time() - inicio, 1)
    comprobar(bool(p.horneado), "horneado hecho ({} s)".format(datos["tiempos"]["hornear desde la pestaña"]))
    comprobar(not p.visor_desactualizado(), "visor al día tras hornear")
    info = cm.horneado_de(bidon)
    archivos = (info or {}).get("archivos", {})
    comprobar(all(a.startswith("sourceimages/capas/bidon/") for a in archivos.values()),
              "texturas en sourceimages/capas/bidon del proyecto ({})".format(archivos))
    foto_visor("fase3_visor_horneado", roja=True)
    captura_pestana("fase3_pestana_horneado")
    # el relieve de arriba también llega al visor (bump2d del horneado); luego se aplana
    horneado = cm.horneado_de(bidon)["material"]
    normal = cm._atributo_normal(horneado)
    b = cm._conectado(horneado + "." + normal) if normal else None
    comprobar(b is not None and cmds.nodeType(b) == "bump2d", "el visor horneado lleva el relieve")
    p.d_opacidad.caja.setValue(0.9)
    compilar("cambiar tras hornear")
    comprobar(p.visor_desactualizado() and "desactualizado" in p.etiqueta_visor.text(),
              "la pestaña avisa de visor desactualizado")
    p.d_opacidad.caja.setValue(1.0)
    compilar("deshacer el cambio a mano")
    comprobar(not p.visor_desactualizado(), "al volver al valor horneado deja de avisar")
    p.d_altura.caja.setValue(0.5)
    p.d_var_altura.caja.setValue(0.0)
    compilar("altura plana")
    comprobar(not bumps(), "con la altura plana se quita el aiBump2d")

    # --- 6. Ctrl+Z: la pestaña se entera ---
    log("\n3. Deshacer")
    antes = len(p.pila["capas"])
    p.borrar()   # borra la capa elegida
    compilar("borrar capa")
    comprobar(len(cm.leer_pila(bidon)["capas"]) == antes - 1, "capa borrada")
    cmds.undo()
    esperar()
    comprobar(len(cm.leer_pila(bidon)["capas"]) == antes, "Ctrl+Z devuelve la capa al objeto")
    comprobar(p.lista.count() == antes, "y la lista de la pestaña ({} filas)".format(p.lista.count()))
    comprobar(cm.material_de(bidon) is not None and cmds.objExists(cm.material_de(bidon)), "la red vuelve entera")
    cmds.redo()
    esperar()
    comprobar(p.lista.count() == antes - 1, "Ctrl+Shift+Z lo rehace ({} filas)".format(p.lista.count()))
    cmds.undo()
    esperar()

    # --- 7. cambiar de objeto y volver ---
    log("\n4. Otro objeto")
    cmds.select(cubo, replace=True)
    p.usar_seleccion()
    eventos()
    comprobar(p.objeto.split("|")[-1] == "caja" and p.lista.count() == 0, "la caja empieza sin capas")
    receta("Pintura mate")
    p.anadir_receta()
    compilar("caja 1 capa")
    cmds.select(bidon, replace=True)
    p.usar_seleccion()
    eventos()
    comprobar(p.lista.count() == antes, "al volver al bidón están sus capas")

    # --- 8. Reconstruir y quitar ---
    log("\n5. Reconstruir y quitar")
    inicio = time.time()
    p.reconstruir()
    eventos()
    datos["tiempos"]["reconstruir (recalibra todo)"] = round(time.time() - inicio, 2)
    comprobar(cm.material_de(bidon) is not None, "reconstruir rehace la red")
    nodos = len(cm.red_de(bidon))
    p.quitar_todo()
    eventos()
    comprobar(not cm.red_de(bidon) and not cm.tiene_capas(bidon), "quitar borra red y pila")
    grupos = cmds.listConnections(forma, type="shadingEngine") or []
    comprobar(grupo_viejo in grupos, "el bidón vuelve a su material de antes ({})".format(grupos))
    comprobar(not [n for n in cmds.ls("CP_bidon*") if cmds.objExists(n)], "no quedan nodos CP_bidon")
    cmds.undo()
    esperar()
    comprobar(len(cm.red_de(bidon)) == nodos and p.lista.count() == antes,
              "Ctrl+Z tras quitar devuelve las capas ({} nodos, {} filas)".format(len(cm.red_de(bidon)),
                                                                                p.lista.count()))

    # --- 9. escena nueva y guardar/abrir ---
    log("\n6. Guardar y abrir")
    ruta = os.path.join(SALIDA, "capas_fase2.ma")
    cmds.file(rename=ruta)
    cmds.file(save=True, type="mayaAscii", force=True)
    cmds.file(new=True, force=True)
    esperar()
    comprobar(p.objeto is None and p.lista.count() == 0, "escena nueva vacía la pestaña")
    cmds.file(ruta, open=True, force=True)
    eventos()
    cmds.select("bidon", replace=True)
    p.usar_seleccion()
    eventos()
    comprobar(p.lista.count() == antes, "al abrir la escena el bidón conserva sus capas")
    comprobar(cm.material_de("bidon") is not None, "y su red")
    captura(v, "fase2_2_reabierta")

    # --- fase 4: materiales inteligentes ---
    log("\n7. Materiales inteligentes")
    from materials import capas_inteligentes as ci
    nombres = [p.lista_inteligentes.item(i).text() for i in range(p.lista_inteligentes.count())]
    comprobar(len(nombres) >= 20, "rejilla con {} materiales inteligentes".format(len(nombres)))
    p.lista_inteligentes.setCurrentRow(nombres.index("Metal pintado viejo azul"))
    p.boton_aplicar_int.click()
    compilar("aplicar material inteligente")
    pila = cm.leer_pila(bidon)
    esperado = ["Acero", "Pintura", "Saltados", "Fondo de los saltados", "Canto de los saltados", "Óxido alrededor de los saltados", "Arañazos", "Chorretones",
                "Óxido", "Mugre en rincones", "Polvo"]
    comprobar([c["nombre"] for c in pila["capas"]] == esperado,
              "pila del material inteligente en el bidón: {}".format([c["nombre"] for c in pila["capas"]]))
    comprobar(all(c["mascara"].get("calibracion") for c in pila["capas"]
                  if c["mascara"] and c["mascara"]["generador"] in cp.CALIBRABLES), "máscaras calibradas en el bidón")
    render("fase4_bidon_metal_azul")
    captura_pestana("fase4_pestana_inteligentes")
    resolucion = (cmds.getAttr("defaultResolution.width"), cmds.getAttr("defaultResolution.height"))
    luces = {l: cmds.getAttr(l + ".visibility") for l in cmds.ls(type="transform")
             if cmds.listRelatives(l, shapes=True, type=["light", "aiSkyDomeLight"])}
    deshacer_antes = cmds.undoInfo(query=True, undoName=True)
    inicio = time.time()
    ruta = p.guardar_inteligente("Prueba bidón azul")
    datos["tiempos"]["guardar inteligente con miniatura"] = round(time.time() - inicio, 1)
    comprobar(bool(ruta) and os.path.exists(ruta), "material inteligente guardado ({} s)".format(
        datos["tiempos"]["guardar inteligente con miniatura"]))
    miniatura = ci.ruta_miniatura(ruta) if ruta else ""
    comprobar(os.path.exists(miniatura) and os.path.getsize(miniatura) > 1000, "miniatura renderizada en Arnold")
    if os.path.exists(miniatura):
        import shutil
        shutil.copy(miniatura, os.path.join(SALIDA, "fase4_miniatura_guardada.png"))
    comprobar(not cmds.ls("CP_miniatura*") and not cmds.ls("CP_muestra*"), "la miniatura no deja nodos en la escena")
    comprobar((cmds.getAttr("defaultResolution.width"), cmds.getAttr("defaultResolution.height")) == resolucion,
              "la resolución de render queda como estaba")
    comprobar(all(cmds.getAttr(l + ".visibility") == v for l, v in luces.items() if cmds.objExists(l)),
              "las luces de la escena quedan como estaban")
    comprobar(cmds.undoInfo(query=True, undoName=True) == deshacer_antes, "la miniatura no entra en Ctrl+Z")
    comprobar(cm.leer_pila(bidon) == pila or len(cm.leer_pila(bidon)["capas"]) == 11, "el bidón conserva su pila")
    e = p.inteligente_actual()
    comprobar(bool(e and e["propio"]), "el guardado sale elegido en la rejilla")
    comprobar(p.borrar_inteligente(confirmar=False) and not os.path.exists(ruta or ""), "borrar el material propio")

    # --- 10. ajuste: apagar la pestaña ---
    v.casilla_capas.setChecked(False)
    eventos()
    comprobar(not v.pestanas.isTabVisible(v.pestanas.indexOf(p)), "Ajustes apaga la pestaña")
    v.casilla_capas.setChecked(True)


def terminar():
    os.makedirs(SALIDA, exist_ok=True)
    try:
        main()
    except Exception:
        log(traceback.format_exc())
        fallos.append("excepción inesperada")
    log("")
    log("DATOS: " + json.dumps(datos, ensure_ascii=False))
    log("RESULTADO: OK" if not fallos else "RESULTADO: {} FALLOS\n - ".format(len(fallos)) + "\n - ".join(fallos))
    with open(os.path.join(SALIDA, "registro.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lineas) + "\n")
    from maya import cmds
    cmds.quit(force=True)


from maya import cmds as _cmds  # noqa: E402
_cmds.evalDeferred(terminar, lowestPriority=True)
