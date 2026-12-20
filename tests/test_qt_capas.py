"""Pruebas sin Maya de la pestaña Capas (Qt sin pantalla y servicios falsos).

Necesitan PySide6 (``pip install PySide6-Essentials``); si no está, se saltan.
"""

import copy
import os
import shutil
import sys
import tempfile
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))
sys.path.insert(0, os.path.join(RAIZ, "tests"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6 import QtCore, QtWidgets
except ImportError:  # pragma: no cover
    QtWidgets = None

if QtWidgets is not None:
    from materials import capas as cp
    from materials.ajustes import Ajustes
    from materials.ventana import VentanaMaterials
    from test_qt import ServiciosFalsos
    APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    class ServiciosCapas(ServiciosFalsos):
        """Imita las capas de una escena: una pila (JSON) por objeto."""

        def __init__(self, proyecto):
            super(ServiciosCapas, self).__init__(proyecto)
            self.pilas = {}
            self.compilaciones = []
            self.objetos = {"pCube1", "bidon"}
            self.percentiles = [i / 100.0 for i in range(101)]
            self.durante = None
            self.horneados = {}   # se llama a mitad de compilar (Maya deja correr eventos al medir)

        def capas_objeto_seleccionado(self):
            return self.seleccion[0] if self.seleccion and self.seleccion[0] in self.objetos else None

        def existe_objeto(self, objeto):
            return objeto in self.objetos

        def capas_leer(self, objeto):
            texto = self.pilas.get(objeto)
            return cp.desde_json(texto) if texto else cp.nueva_pila()

        def capas_compilar(self, objeto, pila, forzar_calibracion=False):
            pila = cp.normalizar(copy.deepcopy(pila))
            if self.durante:
                self.durante()
            for capa in pila["capas"]:   # «calibrar»: como en Maya, la pila vuelve calibrada
                m = capa["mascara"]
                if m and m["generador"] in cp.CALIBRABLES and (forzar_calibracion or not m.get("calibracion")):
                    m["calibracion"] = {"clave": "x", "p": list(self.percentiles), "pixeles": 100}
            self.pilas[objeto] = cp.a_json(pila)
            self.compilaciones.append((objeto, forzar_calibracion, pila))
            return "CP_" + objeto

        def capas_quitar(self, objeto):
            self.horneados.pop(objeto, None)
            return self.pilas.pop(objeto, None) is not None

        def capas_horneado(self, objeto):
            return copy.deepcopy(self.horneados.get(objeto))

        def capas_hornear(self, objeto, resolucion):
            pila = self.capas_leer(objeto)
            self.horneados[objeto] = {"huella": cp.huella(pila), "resolucion": resolucion,
                                      "fecha": "2026-12-17 20:00", "version": 1,
                                      "archivos": {c: "sourceimages/capas/{}/{}_001.exr".format(objeto, c)
                                                   for c in cp.ORDEN_CANALES}}
            return copy.deepcopy(self.horneados[objeto])

        def capas_quitar_horneado(self, objeto):
            return self.horneados.pop(objeto, None) is not None

        def capas_miniatura(self, pila, ruta):
            self.miniaturas = getattr(self, "miniaturas", []) + [(cp.normalizar(pila), ruta)]
            from PySide6 import QtGui
            imagen = QtGui.QImage(16, 16, QtGui.QImage.Format_RGB888)
            imagen.fill(QtGui.QColor("#aa3322"))
            imagen.save(ruta)
            return ruta


@unittest.skipIf(QtWidgets is None, "falta PySide6")
class PruebaCapas(unittest.TestCase):
    def setUp(self):
        self.temporal = tempfile.mkdtemp()
        os.environ["MATERIALS_CASA"] = os.path.join(self.temporal, "casa")
        self.proyecto = os.path.join(self.temporal, "proyecto")
        os.makedirs(self.proyecto)
        self.servicios = ServiciosCapas(self.proyecto)
        self.preferencias = os.path.join(self.temporal, "prefs")
        self.ajustes = Ajustes(self.preferencias)
        self.v = VentanaMaterials(self.servicios, self.ajustes, self.preferencias)
        self.v.resize(1000, 700)
        self.p = self.v.pestana_capas

    def tearDown(self):
        self.v.cerrar()
        self.v.deleteLater()
        os.environ.pop("MATERIALS_CASA", None)
        shutil.rmtree(self.temporal)

    def receta(self, nombre):
        r = self.v.biblioteca.receta(nombre)
        self.assertIsNotNone(r, nombre)
        self.v.receta = dict(r)

    def compilar_ya(self):
        """Lo que haría el temporizador tras la pausa."""
        if self.p._compilar_t.isActive():
            self.p._compilar_t.stop()
            self.p.compilar()

    def ultima_pila(self):
        return self.servicios.compilaciones[-1][2]

    def test_apagada_por_defecto_y_ajuste(self):
        indice = self.v.pestanas.indexOf(self.p)
        self.assertFalse(self.v.pestanas.isTabVisible(indice))
        self.v.casilla_capas.setChecked(True)
        self.assertTrue(self.v.pestanas.isTabVisible(indice))
        self.assertTrue(Ajustes(self.preferencias)["capas"])
        # orden: Capas va justo después de Motivo y antes de Texturas
        self.assertEqual(indice, self.v.pestanas.indexOf(self.v.pestana_motivo) + 1)
        self.assertEqual(self.v.pestanas.indexOf(self.v.pagina_texturas), indice + 1)
        self.v.mostrar_capas(False)
        self.assertFalse(self.v.pestanas.isTabVisible(indice))
        self.assertFalse(self.v.casilla_capas.isChecked())

    def test_flujo_bidon(self):
        self.v.mostrar_capas(True, ir=True)
        self.assertIs(self.v.pestanas.currentWidget(), self.p)
        # al abrir la pestaña coge la selección (pCube1)
        self.assertEqual(self.p.objeto, "pCube1")
        self.servicios.seleccion = ["bidon"]
        self.p.usar_seleccion()
        self.assertEqual(self.p.objeto, "bidon")
        self.assertEqual(self.p.lista.count(), 0)
        self.assertFalse(self.p.tarjeta_capa.isVisibleTo(self.p))

        # 1) acero: capa entera
        self.receta("Oro")
        self.p.anadir_receta()
        self.compilar_ya()
        pila = self.ultima_pila()
        self.assertEqual(len(pila["capas"]), 1)
        self.assertIsNone(pila["capas"][0]["mascara"])
        self.assertEqual(pila["capas"][0]["receta"], "Oro")
        self.assertFalse(self.p.filas["cantidad"][1].isVisibleTo(self.p))

        # 2) pintura encima, con máscara de bordes invertida
        self.receta("Pintura de coche roja")
        self.p.anadir_receta()
        self.assertEqual(self.p.lista.count(), 2)
        self.assertEqual(self.p.lista.item(0).data(QtCore.Qt.UserRole), self.p.actual)  # arriba la nueva
        self.p.combo_generador.setCurrentIndex(self.p.combo_generador.findData("bordes"))
        self.assertTrue(self.p.filas["radio"][1].isVisibleTo(self.p))
        self.assertFalse(self.p.filas["eje"][1].isVisibleTo(self.p))
        self.p.d_cantidad.cambiado.emit(8.0)
        self.p.casilla_invertir.setChecked(True)
        self.compilar_ya()
        m = self.ultima_pila()["capas"][1]["mascara"]
        self.assertEqual(m["generador"], "bordes")
        self.assertAlmostEqual(m["cantidad"], 0.08)
        self.assertTrue(m["invertir"])
        self.assertIn("calibracion", m)
        self.assertIn("8 %", self.p.lista.item(0).text())

        # 3) polvo arriba: solo color y rugosidad
        self.receta("Oro")
        self.p.anadir_receta()
        self.p.combo_generador.setCurrentIndex(self.p.combo_generador.findData("direccion"))
        self.assertTrue(self.p.filas["eje"][1].isVisibleTo(self.p))
        self.p.casillas_canal["metal"].setChecked(False)
        self.p.campo_nombre.setText("Polvo")
        self.p.campo_nombre.editingFinished.emit()
        self.p.d_opacidad.cambiado.emit(0.5)
        self.compilar_ya()
        polvo = self.ultima_pila()["capas"][2]
        self.assertEqual(polvo["nombre"], "Polvo")
        self.assertEqual(polvo["canales"], ["color_base", "rugosidad", "altura"])
        self.assertAlmostEqual(polvo["opacidad"], 0.5)
        self.assertEqual(polvo["mascara"]["eje"], "+Y")

        # muchos cambios seguidos = una sola compilación tras la pausa
        antes = len(self.servicios.compilaciones)
        for v in (0.1, 0.2, 0.3, 0.4):
            self.p.d_rugosidad.cambiado.emit(v)
        self.compilar_ya()
        self.assertEqual(len(self.servicios.compilaciones), antes + 1)
        self.assertAlmostEqual(self.ultima_pila()["capas"][2]["valores"]["rugosidad"], 0.4)

        # relieve: altura y variación de altura de la capa, profundidad de la pila
        self.p.d_altura.cambiado.emit(0.7)
        self.p.d_var_altura.cambiado.emit(0.3)
        self.p.caja_relieve.setValue(0.6)
        self.compilar_ya()
        pila = self.ultima_pila()
        self.assertAlmostEqual(pila["capas"][2]["valores"]["altura"], 0.7)
        self.assertAlmostEqual(pila["capas"][2]["variacion"]["altura"], 0.3)
        self.assertAlmostEqual(pila["relieve"], 0.6)
        self.assertTrue(cp.tiene_relieve(pila))

        # grunge: variación con textura, borde con textura y máscara «Textura»
        self.p.combo_var_grunge.setCurrentIndex(self.p.combo_var_grunge.findData("aranazos_finos"))
        self.compilar_ya()
        v = self.ultima_pila()["capas"][2]["variacion"]
        self.assertEqual(v["grunge"], "aranazos_finos")
        self.assertAlmostEqual(v["escala"], 30.0)
        self.p.combo_generador.setCurrentIndex(self.p.combo_generador.findData("textura"))
        self.assertTrue(self.p.filas["grunge"][1].isVisibleTo(self.p))
        self.assertFalse(self.p.filas["ruido_borde"][1].isVisibleTo(self.p))
        self.p.combo_grunge.setCurrentIndex(self.p.combo_grunge.findData("salpicaduras"))
        self.compilar_ya()
        m = self.ultima_pila()["capas"][2]["mascara"]
        self.assertEqual((m["generador"], m["grunge"], m["escala"]), ("textura", "salpicaduras", 60.0))
        self.p.combo_generador.setCurrentIndex(self.p.combo_generador.findData("direccion"))
        self.p.d_ruido_borde.caja.setValue(0.5)
        self.assertTrue(self.p.filas["grunge_borde"][1].isVisibleTo(self.p))
        self.p.combo_grunge_borde.setCurrentIndex(self.p.combo_grunge_borde.findData("saltados"))
        self.compilar_ya()
        m = self.ultima_pila()["capas"][2]["mascara"]
        self.assertEqual((m["grunge_borde"], m["escala_ruido"]), ("saltados", 40.0))

        # según otra capa: la lista ofrece las capas con máscara propia
        self.p.combo_generador.setCurrentIndex(self.p.combo_generador.findData("capa"))
        self.assertTrue(self.p.filas["capa"][1].isVisibleTo(self.p))
        self.assertFalse(self.p.filas["cantidad"][1].isVisibleTo(self.p))
        ids = [self.p.combo_capa_ref.itemData(i) for i in range(self.p.combo_capa_ref.count())]
        pila = self.ultima_pila()
        self.assertIn(pila["capas"][1]["id"], ids)
        self.assertNotIn(pila["capas"][2]["id"], ids)
        self.p.combo_capa_ref.setCurrentIndex(ids.index(pila["capas"][1]["id"]))
        self.p.d_ancho.caja.setValue(6.0)
        self.compilar_ya()
        m = self.ultima_pila()["capas"][2]["mascara"]
        self.assertEqual((m["generador"], m["capa"], m["modo"]), ("capa", pila["capas"][1]["id"], "alrededor"))
        self.assertAlmostEqual(m["ancho"], 0.06)
        self.p.combo_generador.setCurrentIndex(self.p.combo_generador.findData("direccion"))
        self.compilar_ya()

        # ocultar con la casilla, subir/bajar y borrar
        self.p.lista.item(0).setCheckState(QtCore.Qt.Unchecked)
        self.compilar_ya()
        self.assertFalse(self.ultima_pila()["capas"][2]["visible"])
        self.p.mover(-1)
        self.compilar_ya()
        self.assertEqual([c["nombre"] for c in self.ultima_pila()["capas"]][1], "Polvo")
        self.p.borrar()
        self.compilar_ya()
        self.assertEqual(len(self.ultima_pila()["capas"]), 2)

        # duplicar conserva la máscara
        self.p.duplicar()
        self.compilar_ya()
        capas = self.ultima_pila()["capas"]
        self.assertEqual(len(capas), 3)
        copias = [c for c in capas if c["nombre"].endswith("(copia)")]
        self.assertEqual(len(copias), 1)
        self.assertEqual(copias[0]["id"], self.p.actual)
        self.assertEqual(len({c["id"] for c in capas}), 3)

        # cambiar de objeto y volver: la pila se lee del objeto
        self.servicios.seleccion = ["pCube1"]
        self.p.usar_seleccion()
        self.assertEqual(self.p.lista.count(), 0)
        self.servicios.seleccion = ["bidon"]
        self.p.usar_seleccion()
        self.assertEqual(self.p.lista.count(), 3)

        # Reconstruir fuerza la calibración
        self.p.reconstruir()
        self.assertTrue(self.servicios.compilaciones[-1][1])

        # quitar todo
        self.p.quitar_todo()
        self.assertEqual(self.p.lista.count(), 0)
        self.assertNotIn("bidon", self.servicios.pilas)

    def test_deshacer_y_escena_nueva(self):
        self.v.mostrar_capas(True, ir=True)
        self.receta("Oro")
        self.p.anadir_receta()
        self.compilar_ya()
        self.receta("Pintura de coche roja")
        self.p.anadir_receta()
        self.compilar_ya()
        # Ctrl+Z en Maya: la pila del objeto vuelve a una capa
        pila = cp.desde_json(self.servicios.pilas["pCube1"])
        pila["capas"].pop()
        self.servicios.pilas["pCube1"] = cp.a_json(pila)
        self.p.recargar()
        self.assertEqual(self.p.lista.count(), 1)
        # el objeto desaparece
        self.servicios.objetos.discard("pCube1")
        self.p.recargar()
        self.assertIsNone(self.p.objeto)
        self.assertFalse(self.p.lista.isEnabled())
        self.servicios.objetos.add("pCube1")
        self.p.usar_seleccion()
        self.v.al_cambiar_escena()
        self.assertIsNone(self.p.objeto)

    def test_arrastrar_para_reordenar(self):
        self.v.mostrar_capas(True, ir=True)
        for nombre in ("Oro", "Cobre", "Pintura de coche roja"):
            self.receta(nombre)
            self.p.anadir_receta()
        self.compilar_ya()
        # en la lista la de arriba es la última; se lleva la de arriba al fondo
        modelo = self.p.lista.model()
        self.assertTrue(modelo.moveRow(QtCore.QModelIndex(), 0, QtCore.QModelIndex(), 3))
        self.compilar_ya()
        self.assertEqual([c["receta"] for c in self.ultima_pila()["capas"]], ["Pintura de coche roja", "Oro", "Cobre"])

    def test_aviso_si_no_hay_tanta_senal(self):
        self.servicios.percentiles = [0.0] * 95 + [0.1 * i for i in range(1, 7)]   # 5 % con bordes
        self.v.mostrar_capas(True, ir=True)
        self.receta("Oro")
        self.p.anadir_receta()
        self.receta("Pintura de coche roja")
        self.p.anadir_receta()
        self.p.combo_generador.setCurrentIndex(self.p.combo_generador.findData("bordes"))
        self.p.d_cantidad.cambiado.emit(20.0)
        self.compilar_ya()
        self.assertTrue(self.p.aviso_maximo.isVisibleTo(self.p))
        self.assertRegex(self.p.aviso_maximo.text(), r"\b[56] %")
        self.p.d_cantidad.cambiado.emit(3.0)
        self.compilar_ya()
        self.assertFalse(self.p.aviso_maximo.isVisibleTo(self.p))

    def test_vigia_solo_con_la_pestana_a_la_vista(self):
        self.v.show()
        self.v.mostrar_capas(True, ir=True)
        APP.processEvents()
        self.assertTrue(self.p._vigia_t.isActive())
        self.receta("Oro")
        self.p.anadir_receta()
        self.compilar_ya()
        # algo de fuera (Ctrl+Z) vacía la pila: el vigía lo ve
        self.servicios.pilas["pCube1"] = cp.a_json(cp.nueva_pila())
        self.p._vigia_t.timeout.emit()
        self.assertEqual(self.p.lista.count(), 0)
        self.v.pestanas.setCurrentWidget(self.v.pagina_texturas)
        APP.processEvents()
        self.assertFalse(self.p._vigia_t.isActive())
        self.v.hide()

    def test_vigia_no_pisa_una_compilacion_a_medias(self):
        self.v.mostrar_capas(True, ir=True)
        self.receta("Oro")
        self.p.anadir_receta()
        self.compilar_ya()
        self.receta("Pintura de coche roja")
        self.p.anadir_receta()
        pintura = self.p.actual
        self.p.combo_generador.setCurrentIndex(self.p.combo_generador.findData("bordes"))
        # mientras se mide la máscara salta el vigía (la pila guardada aún es la vieja)
        self.servicios.durante = lambda: self.p._vigia_t.timeout.emit()
        self.compilar_ya()
        self.servicios.durante = None
        self.assertEqual(self.p.actual, pintura)
        self.assertEqual(len(self.p.pila["capas"]), 2)
        self.p.casilla_invertir.setChecked(True)
        self.compilar_ya()
        self.assertTrue(self.ultima_pila()["capas"][1]["mascara"]["invertir"])

    def test_cambios_durante_la_compilacion_se_conservan(self):
        self.v.mostrar_capas(True, ir=True)
        self.receta("Oro")
        self.p.anadir_receta()
        self.compilar_ya()
        self.receta("Pintura de coche roja")
        self.p.anadir_receta()
        self.p.combo_generador.setCurrentIndex(self.p.combo_generador.findData("bordes"))
        self.servicios.durante = lambda: self.p.d_opacidad.caja.setValue(0.5)
        self.compilar_ya()
        self.servicios.durante = None
        capa = self.p.capa_actual()
        self.assertAlmostEqual(capa["opacidad"], 0.5)
        self.assertIn("calibracion", capa["mascara"])     # y la medida no se pierde
        self.assertTrue(self.p._compilar_t.isActive())
        self.compilar_ya()
        self.assertAlmostEqual(self.ultima_pila()["capas"][1]["opacidad"], 0.5)

    def test_hornear_para_el_visor(self):
        self.v.mostrar_capas(True, ir=True)
        self.assertFalse(self.p.boton_hornear.isEnabled())
        self.receta("Oro")
        self.p.anadir_receta()
        self.receta("Pintura de coche roja")
        self.p.anadir_receta()
        self.p.combo_generador.setCurrentIndex(self.p.combo_generador.findData("bordes"))
        self.assertTrue(self.p.boton_hornear.isEnabled())
        self.assertFalse(self.p.boton_quitar_horneado.isEnabled())
        self.p.combo_resolucion.setCurrentIndex(self.p.combo_resolucion.findData(512))
        self.assertEqual(Ajustes(self.preferencias)["resolucion_capas"], 512)
        self.p.hornear()   # compila antes lo pendiente
        self.assertFalse(self.p._compilar_t.isActive())
        self.assertEqual(self.servicios.horneados["pCube1"]["resolucion"], 512)
        self.assertFalse(self.p.visor_desactualizado())
        self.assertIn("512", self.p.etiqueta_visor.text())
        self.assertTrue(self.p.boton_quitar_horneado.isEnabled())
        # cambiar algo deja el visor desactualizado al momento
        self.p.d_opacidad.caja.setValue(0.4)
        self.assertTrue(self.p.visor_desactualizado())
        self.assertIn("desactualizado", self.p.etiqueta_visor.text())
        self.compilar_ya()
        self.assertTrue(self.p.visor_desactualizado())
        # al volver a cargar el objeto se lee el horneado
        self.p.cargar_objeto("bidon")
        self.assertIsNone(self.p.horneado)
        self.p.cargar_objeto("pCube1")
        self.assertIsNotNone(self.p.horneado)
        self.p.hornear()
        self.assertFalse(self.p.visor_desactualizado())
        self.p.quitar_horneado()
        self.assertIsNone(self.p.horneado)
        self.assertNotIn("pCube1", self.servicios.horneados)
        self.assertFalse(self.p.boton_quitar_horneado.isEnabled())

    def test_sin_seleccion(self):
        self.servicios.seleccion = []
        self.v.mostrar_capas(True, ir=True)
        self.assertIsNone(self.p.objeto)
        self.p.usar_seleccion()
        self.assertIn("objeto", self.v.barra_estado.text())
        self.assertFalse(self.p.boton_receta.isEnabled())

    def test_cambio_pendiente_al_cerrar(self):
        self.v.mostrar_capas(True, ir=True)
        self.receta("Oro")
        self.p.anadir_receta()
        self.assertTrue(self.p._compilar_t.isActive())
        self.v.cerrar()
        self.assertIn("pCube1", self.servicios.pilas)



    def test_materiales_inteligentes(self):
        from materials import capas_inteligentes as ci
        self.v.mostrar_capas(True, ir=True)
        self.servicios.seleccion = ["bidon"]
        self.p.usar_seleccion()
        # la rejilla trae los incluidos, con miniatura si la hay
        self.assertGreaterEqual(self.p.lista_inteligentes.count(), 20)
        nombres = [self.p.lista_inteligentes.item(i).text() for i in range(self.p.lista_inteligentes.count())]
        fila = nombres.index("Metal pintado viejo rojo")
        self.p.lista_inteligentes.setCurrentRow(fila)
        self.assertFalse(self.p.boton_borrar_int.isEnabled())   # los incluidos no se borran
        self.p.boton_aplicar_int.click()
        self.compilar_ya()
        pila = self.ultima_pila()
        self.assertEqual([c["nombre"] for c in pila["capas"]],
                         ["Acero", "Pintura", "Saltados", "Fondo de los saltados", "Canto de los saltados",
                          "Óxido alrededor de los saltados", "Arañazos", "Chorretones", "Óxido", "Mugre en rincones", "Polvo"])
        self.assertEqual(self.p.lista.count(), 11)
        # el fondo y el óxido alrededor siguen a los saltados de este objeto
        self.assertEqual(pila["capas"][3]["mascara"]["capa"], pila["capas"][2]["id"])
        self.assertEqual(pila["capas"][5]["mascara"]["capa"], pila["capas"][2]["id"])
        self.assertTrue(pila["capas"][1]["mascara"].get("calibracion"))   # se calibra en el objeto
        # añadir encima: se suman capas con ids nuevos
        self.p.lista_inteligentes.setCurrentRow(nombres.index("Piedra con musgo"))
        self.p.boton_encima_int.click()
        self.compilar_ya()
        pila = self.ultima_pila()
        self.assertEqual(len(pila["capas"]), 15)
        self.assertEqual(len({c["id"] for c in pila["capas"]}), 15)
        # variación de la capa elegida (la de arriba)
        self.p.d_var_color.caja.setValue(0.4)
        self.compilar_ya()
        self.assertAlmostEqual(self.ultima_pila()["capas"][-1]["variacion"]["color"], 0.4)
        self.p.d_var_color.caja.setValue(0.0)
        self.p.d_var_rugosidad.caja.setValue(0.0)
        self.compilar_ya()
        self.assertNotIn("variacion", self.ultima_pila()["capas"][-1])
        # guardar como material propio: con miniatura, aparece y se puede borrar
        ruta = self.p.guardar_inteligente("Mi bidón")
        self.assertTrue(ruta and os.path.exists(ruta))
        self.assertTrue(os.path.exists(ci.ruta_miniatura(ruta)))
        self.assertTrue(ruta.startswith(os.path.join(self.preferencias, "capas_inteligentes")))
        e = self.p.inteligente_actual()
        self.assertTrue(e and e["propio"] and e["nombre"] == "Mi bidón")
        self.assertNotIn("calibracion", ci.cargar(ruta)["pila"]["capas"][1]["mascara"])
        self.assertTrue(self.p.boton_borrar_int.isEnabled())
        self.assertIsNone(self.p.guardar_inteligente("Mi bidón"))   # ya existe: no se pisa
        self.assertTrue(self.p.borrar_inteligente(confirmar=False))
        self.assertFalse(os.path.exists(ruta))
        self.assertEqual(self.p.lista_inteligentes.count(), len(nombres))

    def test_inteligente_sin_objeto_no_aplica(self):
        self.v.mostrar_capas(True, ir=True)
        self.servicios.seleccion = []
        self.p.cargar_objeto(None)
        self.p.lista_inteligentes.setCurrentRow(0)
        self.assertFalse(self.p.boton_aplicar_int.isEnabled())
        self.p.aplicar_inteligente()
        self.assertEqual(self.p.lista.count(), 0)

if __name__ == "__main__":
    unittest.main()
