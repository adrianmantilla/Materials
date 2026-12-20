"""Pestaña «Capas» de la ventana de Materials: texturizar un objeto con capas y máscaras.

Trabaja sobre un objeto de la escena (no sobre la receta de la izquierda). La pila de
capas es un JSON guardado en el objeto (``materials.capas``); cada cambio del panel la
modifica y, tras una pausa corta, se recompila la red de Arnold entera
(``servicios.capas_compilar``), así que el IPR de Arnold lo enseña al momento.

La receta que se ve a la izquierda (la elegida en la Biblioteca) se añade como capa con
«Añadir la receta actual»: se copian sus valores, no se enlaza.
"""

import copy
import time

from materials import capas as cp
from materials import capas_grunge as cg
from materials import capas_inteligentes as ci
from materials import estilo
from materials.i18n import t
from materials.qt import QtCore, QtGui, QtWidgets
from materials.ventana import BotonColor, Deslizador

Qt = QtCore.Qt
ID = Qt.UserRole
GENERADORES = ("", "bordes", "huecos", "direccion", "altura", "ruido", "textura", "capa")
# Qué controles enseña cada generador además de cantidad y dureza
CONTROLES = {
    "bordes": ("radio", "suavizado"),
    "huecos": ("radio", "suavizado"),
    "direccion": ("eje",),
    "altura": ("desde", "hasta"),
    "ruido": ("escala",),
    "textura": ("grunge", "escala"),
    "capa": ("capa", "modo", "ancho"),
}
TAM_MINIATURA = 88
ESPERA_MS = 150
VIGIA_MS = 800    # cada cuánto se mira si la pila del objeto cambió fuera (Ctrl+Z, escena nueva...)


class PestanaCapas(QtWidgets.QWidget):
    """Necesita la ventana: usa ``ventana.servicios``, ``ventana.receta`` y ``ventana.mensaje``."""

    def __init__(self, ventana, padre=None):
        super(PestanaCapas, self).__init__(padre)
        self.ventana = ventana
        self.servicios = ventana.servicios
        self.objeto = None
        self.pila = cp.nueva_pila()
        self.actual = None              # id de la capa elegida
        self.horneado = None            # datos del último horneado del objeto (o None)
        self._cargando = False
        self._compilando = False        # medir una máscara deja correr eventos de Qt a medias
        self._compilar_t = QtCore.QTimer(self, singleShot=True, interval=ESPERA_MS, timeout=self.compilar)
        # Los avisos de Maya (Ctrl+Z, escena nueva) no siempre llegan a tiempo: mientras la
        # pestaña se ve, se compara cada poco la pila guardada en el objeto con la del panel
        # (leer un atributo de texto, nada caro).
        self._vigia_t = QtCore.QTimer(self, interval=VIGIA_MS, timeout=self.recargar)
        self._construir()
        self._refrescar_todo()

    # --- Construcción --------------------------------------------------------------------------

    def _construir(self):
        exterior = QtWidgets.QVBoxLayout(self)
        exterior.setContentsMargins(0, 0, 0, 0)
        desplazable = QtWidgets.QScrollArea()
        desplazable.setWidgetResizable(True)
        desplazable.setFrameShape(QtWidgets.QFrame.NoFrame)
        interior = QtWidgets.QWidget()
        capa = QtWidgets.QVBoxLayout(interior)
        capa.setContentsMargins(2, 6, 6, 6)
        capa.setSpacing(10)

        # Objeto
        marco, dentro = estilo.tarjeta(12, 6)
        fila = QtWidgets.QHBoxLayout()
        self.etiqueta_objeto = estilo.etiqueta(t("cap_sin_objeto"), "seccion")
        fila.addWidget(self.etiqueta_objeto, 1)
        self.boton_usar = QtWidgets.QPushButton(t("cap_usar_seleccion"))
        self.boton_usar.setToolTip(t("cap_usar_seleccion_ayuda"))
        estilo.rol(self.boton_usar, "primario")
        self.boton_usar.clicked.connect(self.usar_seleccion)
        fila.addWidget(self.boton_usar)
        dentro.addLayout(fila)
        self.etiqueta_estado = estilo.etiqueta(t("cap_ayuda"), "tenue", ajuste=True)
        dentro.addWidget(self.etiqueta_estado)
        fila = QtWidgets.QHBoxLayout()
        self.boton_reconstruir = QtWidgets.QPushButton(t("cap_reconstruir"))
        self.boton_reconstruir.setToolTip(t("cap_reconstruir_ayuda"))
        self.boton_reconstruir.clicked.connect(self.reconstruir)
        self.boton_quitar_todo = QtWidgets.QPushButton(t("cap_quitar_todo"))
        self.boton_quitar_todo.setToolTip(t("cap_quitar_todo_ayuda"))
        self.boton_quitar_todo.clicked.connect(self.quitar_todo)
        fila.addWidget(self.boton_reconstruir)
        fila.addWidget(self.boton_quitar_todo)
        fila.addStretch(1)
        dentro.addLayout(fila)
        capa.addWidget(marco)

        # Visor: horneado
        marco, dentro = estilo.tarjeta(12, 6)
        dentro.addWidget(estilo.etiqueta(t("cap_visor"), "seccion"))
        self.etiqueta_visor = estilo.etiqueta(t("cap_visor_sin"), "tenue", ajuste=True)
        dentro.addWidget(self.etiqueta_visor)
        fila = QtWidgets.QHBoxLayout()
        fila.addWidget(QtWidgets.QLabel(t("cap_resolucion")))
        self.combo_resolucion = QtWidgets.QComboBox()
        for r in cp.RESOLUCIONES:
            self.combo_resolucion.addItem("{} px".format(r), r)
        self.combo_resolucion.setCurrentIndex(max(0, self.combo_resolucion.findData(
            self.ventana._ajuste("resolucion_capas"))))
        self.combo_resolucion.currentIndexChanged.connect(
            lambda _: self.ventana._guardar_ajuste("resolucion_capas", self.combo_resolucion.currentData()))
        fila.addWidget(self.combo_resolucion)
        self.boton_hornear = QtWidgets.QPushButton(t("cap_hornear"))
        self.boton_hornear.setToolTip(t("cap_hornear_ayuda"))
        self.boton_hornear.clicked.connect(self.hornear)
        self.boton_quitar_horneado = QtWidgets.QPushButton(t("cap_quitar_horneado"))
        self.boton_quitar_horneado.setToolTip(t("cap_quitar_horneado_ayuda"))
        self.boton_quitar_horneado.clicked.connect(self.quitar_horneado)
        fila.addWidget(self.boton_hornear)
        fila.addWidget(self.boton_quitar_horneado)
        fila.addStretch(1)
        dentro.addLayout(fila)
        capa.addWidget(marco)

        # Materiales inteligentes
        marco, dentro = estilo.tarjeta(12, 6)
        dentro.addWidget(estilo.etiqueta(t("cap_inteligentes"), "seccion"))
        self.lista_inteligentes = QtWidgets.QListWidget()
        self.lista_inteligentes.setViewMode(QtWidgets.QListView.IconMode)
        self.lista_inteligentes.setIconSize(QtCore.QSize(TAM_MINIATURA, TAM_MINIATURA))
        self.lista_inteligentes.setGridSize(QtCore.QSize(TAM_MINIATURA + 34, TAM_MINIATURA + 38))
        self.lista_inteligentes.setResizeMode(QtWidgets.QListView.Adjust)
        self.lista_inteligentes.setMovement(QtWidgets.QListView.Static)
        self.lista_inteligentes.setWordWrap(True)
        self.lista_inteligentes.setMinimumHeight(2 * (TAM_MINIATURA + 38) + 8)
        self.lista_inteligentes.setToolTip(t("cap_inteligentes_ayuda"))
        self.lista_inteligentes.itemDoubleClicked.connect(lambda _i: self.aplicar_inteligente())
        self.lista_inteligentes.currentItemChanged.connect(lambda *_: self._poner_botones_inteligentes())
        dentro.addWidget(self.lista_inteligentes)
        fila = QtWidgets.QHBoxLayout()
        self.boton_aplicar_int = QtWidgets.QPushButton(t("cap_int_aplicar"))
        self.boton_aplicar_int.setToolTip(t("cap_int_aplicar_ayuda"))
        estilo.rol(self.boton_aplicar_int, "primario")
        self.boton_aplicar_int.clicked.connect(lambda: self.aplicar_inteligente())
        self.boton_encima_int = QtWidgets.QPushButton(t("cap_int_encima"))
        self.boton_encima_int.setToolTip(t("cap_int_encima_ayuda"))
        self.boton_encima_int.clicked.connect(lambda: self.aplicar_inteligente(encima=True))
        self.boton_guardar_int = QtWidgets.QPushButton(t("cap_int_guardar"))
        self.boton_guardar_int.setToolTip(t("cap_int_guardar_ayuda"))
        self.boton_guardar_int.clicked.connect(lambda: self.guardar_inteligente())
        self.boton_borrar_int = QtWidgets.QPushButton(t("cap_int_borrar"))
        self.boton_borrar_int.setToolTip(t("cap_int_borrar_ayuda"))
        self.boton_borrar_int.clicked.connect(lambda: self.borrar_inteligente())
        for b in (self.boton_aplicar_int, self.boton_encima_int, self.boton_guardar_int, self.boton_borrar_int):
            fila.addWidget(b)
        fila.addStretch(1)
        dentro.addLayout(fila)
        capa.addWidget(marco)

        # Lista de capas
        marco, dentro = estilo.tarjeta(12, 6)
        dentro.addWidget(estilo.etiqueta(t("cap_lista"), "seccion"))
        self.lista = QtWidgets.QListWidget()
        self.lista.setDragDropMode(QtWidgets.QAbstractItemView.InternalMove)
        self.lista.setDefaultDropAction(Qt.MoveAction)
        self.lista.setMinimumHeight(150)
        self.lista.setToolTip(t("cap_lista_ayuda"))
        self.lista.currentItemChanged.connect(self._al_elegir)
        self.lista.itemChanged.connect(self._al_cambiar_item)
        self.lista.model().rowsMoved.connect(lambda *_: self._al_reordenar())
        dentro.addWidget(self.lista)
        fila = QtWidgets.QHBoxLayout()
        self.boton_receta = QtWidgets.QPushButton(t("cap_anadir_receta"))
        self.boton_receta.setToolTip(t("cap_anadir_receta_ayuda"))
        self.boton_receta.clicked.connect(self.anadir_receta)
        self.boton_duplicar = QtWidgets.QPushButton(t("cap_duplicar"))
        self.boton_duplicar.clicked.connect(self.duplicar)
        self.boton_subir = QtWidgets.QToolButton(text="▲")
        self.boton_subir.setToolTip(t("cap_subir"))
        self.boton_subir.clicked.connect(lambda: self.mover(+1))
        self.boton_bajar = QtWidgets.QToolButton(text="▼")
        self.boton_bajar.setToolTip(t("cap_bajar"))
        self.boton_bajar.clicked.connect(lambda: self.mover(-1))
        self.boton_borrar = QtWidgets.QPushButton(t("cap_borrar"))
        self.boton_borrar.clicked.connect(self.borrar)
        for b in (self.boton_receta, self.boton_duplicar, self.boton_subir, self.boton_bajar, self.boton_borrar):
            fila.addWidget(b)
        fila.addStretch(1)
        dentro.addLayout(fila)
        fila = QtWidgets.QHBoxLayout()
        etiqueta = QtWidgets.QLabel(t("cap_relieve"))
        self.caja_relieve = self._caja(0.0, 100.0, 2, " cm", self._cambiar_relieve)
        self.caja_relieve.setSingleStep(0.05)
        for w in (etiqueta, self.caja_relieve):
            w.setToolTip(t("cap_relieve_ayuda"))
            fila.addWidget(w)
        fila.addStretch(1)
        dentro.addLayout(fila)
        capa.addWidget(marco)

        # Propiedades de la capa
        self.tarjeta_capa, dentro = estilo.tarjeta(12, 6)
        dentro.addWidget(estilo.etiqueta(t("cap_capa"), "seccion"))
        f = estilo.formulario()
        self.campo_nombre = QtWidgets.QLineEdit()
        self.campo_nombre.editingFinished.connect(lambda: self._cambiar_capa("nombre", self.campo_nombre.text()))
        f.addRow(t("cap_nombre"), self.campo_nombre)
        self.d_opacidad = Deslizador()
        self.d_opacidad.cambiado.connect(lambda v: self._cambiar_capa("opacidad", v))
        f.addRow(t("cap_opacidad"), self.d_opacidad)
        self.boton_color = BotonColor()
        self.boton_color.cambiado.connect(lambda c: c and self._cambiar_valor("color_base", c))
        f.addRow(t("cap_color"), self.boton_color)
        self.d_rugosidad = Deslizador()
        self.d_rugosidad.cambiado.connect(lambda v: self._cambiar_valor("rugosidad", v))
        f.addRow(t("cap_rugosidad"), self.d_rugosidad)
        self.d_metal = Deslizador()
        self.d_metal.cambiado.connect(lambda v: self._cambiar_valor("metal", v))
        f.addRow(t("cap_metal"), self.d_metal)
        self.d_altura = Deslizador()
        self.d_altura.setToolTip(t("cap_altura_ayuda"))
        self.d_altura.cambiado.connect(lambda v: self._cambiar_valor("altura", v))
        f.addRow(t("cap_altura"), self.d_altura)
        fila = QtWidgets.QHBoxLayout()
        self.casillas_canal = {}
        for canal in cp.ORDEN_CANALES:
            c = QtWidgets.QCheckBox(t("cap_canal_" + canal))
            c.toggled.connect(lambda _v, k=canal: self._cambiar_canales())
            self.casillas_canal[canal] = c
            fila.addWidget(c)
        fila.addStretch(1)
        f.addRow(t("cap_afecta"), fila)
        self.d_var_color = Deslizador()
        self.d_var_color.setToolTip(t("cap_var_color_ayuda"))
        self.d_var_color.cambiado.connect(lambda v: self._cambiar_variacion("color", v))
        f.addRow(t("cap_var_color"), self.d_var_color)
        self.d_var_rugosidad = Deslizador()
        self.d_var_rugosidad.setToolTip(t("cap_var_rugosidad_ayuda"))
        self.d_var_rugosidad.cambiado.connect(lambda v: self._cambiar_variacion("rugosidad", v))
        f.addRow(t("cap_var_rugosidad"), self.d_var_rugosidad)
        self.d_var_altura = Deslizador()
        self.d_var_altura.setToolTip(t("cap_var_altura_ayuda"))
        self.d_var_altura.cambiado.connect(lambda v: self._cambiar_variacion("altura", v))
        f.addRow(t("cap_var_altura"), self.d_var_altura)
        self.combo_var_grunge = self._combo_grunge(t("cap_grunge_ruido"))
        self.combo_var_grunge.setToolTip(t("cap_var_grunge_ayuda"))
        self.combo_var_grunge.currentIndexChanged.connect(
            lambda _: self._cambiar_variacion("grunge", self.combo_var_grunge.currentData()))
        f.addRow(t("cap_var_grunge"), self.combo_var_grunge)
        self.caja_var_escala = self._caja(0.1, 1000.0, 1, " cm", lambda v: self._cambiar_variacion("escala", v))
        self.caja_var_escala.setToolTip(t("cap_var_escala_ayuda"))
        f.addRow(t("cap_var_escala"), self.caja_var_escala)
        dentro.addLayout(f)
        capa.addWidget(self.tarjeta_capa)

        # Máscara
        self.tarjeta_mascara, dentro = estilo.tarjeta(12, 6)
        dentro.addWidget(estilo.etiqueta(t("cap_mascara"), "seccion"))
        f = estilo.formulario()
        self.combo_generador = QtWidgets.QComboBox()
        for g in GENERADORES:
            self.combo_generador.addItem(t("cap_gen_" + (g or "ninguno")), g)
            self.combo_generador.setItemData(self.combo_generador.count() - 1,
                                             t("cap_gen_" + (g or "ninguno") + "_ayuda"), Qt.ToolTipRole)
        self.combo_generador.currentIndexChanged.connect(self._al_cambiar_generador)
        f.addRow(t("cap_generador"), self.combo_generador)
        self.filas = {}

        def fila_form(clave, widget, etiqueta=None):
            texto = QtWidgets.QLabel(etiqueta or t("cap_" + clave))
            f.addRow(texto, widget)
            self.filas[clave] = (texto, widget)

        self.d_cantidad = Deslizador(0.0, 100.0, 0)
        self.d_cantidad.setToolTip(t("cap_cantidad_ayuda"))
        self.d_cantidad.cambiado.connect(lambda v: self._cambiar_mascara("cantidad", v / 100.0))
        fila_form("cantidad", self.d_cantidad)
        self.aviso_maximo = estilo.etiqueta("", "tenue", ajuste=True)
        f.addRow("", self.aviso_maximo)
        self.aviso_maximo.hide()
        self.d_dureza = Deslizador()
        self.d_dureza.setToolTip(t("cap_dureza_ayuda"))
        self.d_dureza.cambiado.connect(lambda v: self._cambiar_mascara("dureza", v))
        fila_form("dureza", self.d_dureza)
        self.caja_radio = self._caja(0.1, 200.0, 1, " cm", lambda v: self._cambiar_mascara("radio", v))
        self.caja_radio.setToolTip(t("cap_radio_ayuda"))
        fila_form("radio", self.caja_radio)
        self.caja_suavizado = self._caja(0.0, 100.0, 1, " cm", lambda v: self._cambiar_mascara("suavizado", v))
        self.caja_suavizado.setSpecialValueText(t("cap_suavizado_vivo"))
        self.caja_suavizado.setToolTip(t("cap_suavizado_ayuda"))
        fila_form("suavizado", self.caja_suavizado)
        self.combo_grunge = self._combo_grunge()
        self.combo_grunge.setToolTip(t("cap_grunge_ayuda"))
        self.combo_grunge.currentIndexChanged.connect(lambda _: self._cambiar_grunge("grunge", "escala"))
        fila_form("grunge", self.combo_grunge)
        self.combo_capa_ref = QtWidgets.QComboBox()
        self.combo_capa_ref.setToolTip(t("cap_capa_ref_ayuda"))
        self.combo_capa_ref.currentIndexChanged.connect(
            lambda _: self._cambiar_mascara("capa", self.combo_capa_ref.currentData() or ""))
        fila_form("capa", self.combo_capa_ref, t("cap_capa_ref"))
        self.combo_modo = QtWidgets.QComboBox()
        for modo in cp.MODOS_CAPA:
            self.combo_modo.addItem(t("cap_modo_" + modo), modo)
        self.combo_modo.currentIndexChanged.connect(
            lambda _: self._cambiar_mascara("modo", self.combo_modo.currentData()))
        fila_form("modo", self.combo_modo)
        self.d_ancho = Deslizador(0.0, 30.0, 1)
        self.d_ancho.setToolTip(t("cap_ancho_ayuda"))
        self.d_ancho.cambiado.connect(lambda v: self._cambiar_mascara("ancho", v / 100.0))
        fila_form("ancho", self.d_ancho)
        self.caja_escala = self._caja(0.1, 1000.0, 1, " cm", lambda v: self._cambiar_mascara("escala", v))
        fila_form("escala", self.caja_escala)
        self.combo_eje = QtWidgets.QComboBox()
        for eje in cp.EJES:
            self.combo_eje.addItem(t("cap_eje_" + eje.replace("+", "mas").replace("-", "menos")), eje)
        self.combo_eje.currentIndexChanged.connect(
            lambda _: self._cambiar_mascara("eje", self.combo_eje.currentData()))
        fila_form("eje", self.combo_eje)
        self.caja_desde = self._caja(-10000.0, 10000.0, 1, " cm", lambda v: self._cambiar_mascara("desde", v))
        fila_form("desde", self.caja_desde)
        self.caja_hasta = self._caja(-10000.0, 10000.0, 1, " cm", lambda v: self._cambiar_mascara("hasta", v))
        fila_form("hasta", self.caja_hasta)
        self.casilla_invertir = QtWidgets.QCheckBox(t("cap_invertir_texto"))
        self.casilla_invertir.toggled.connect(lambda v: self._cambiar_mascara("invertir", bool(v)))
        fila_form("invertir", self.casilla_invertir)
        self.d_ruido_borde = Deslizador()
        self.d_ruido_borde.setToolTip(t("cap_ruido_borde_ayuda"))
        self.d_ruido_borde.cambiado.connect(lambda v: self._cambiar_mascara("ruido_borde", v))
        fila_form("ruido_borde", self.d_ruido_borde)
        self.combo_grunge_borde = self._combo_grunge(t("cap_grunge_ruido"))
        self.combo_grunge_borde.setToolTip(t("cap_grunge_borde_ayuda"))
        self.combo_grunge_borde.currentIndexChanged.connect(
            lambda _: self._cambiar_grunge("grunge_borde", "escala_ruido"))
        fila_form("grunge_borde", self.combo_grunge_borde)
        self.caja_escala_ruido = self._caja(0.1, 500.0, 1, " cm",
                                            lambda v: self._cambiar_mascara("escala_ruido", v))
        fila_form("escala_ruido", self.caja_escala_ruido)
        self.d_contraste = Deslizador(-1.0, 1.0)
        self.d_contraste.cambiado.connect(lambda v: self._cambiar_mascara("contraste", v))
        fila_form("contraste", self.d_contraste)
        dentro.addLayout(f)
        capa.addWidget(self.tarjeta_mascara)
        capa.addStretch(1)
        desplazable.setWidget(interior)
        exterior.addWidget(desplazable)
        self.interior = interior

    def _combo_grunge(self, sin=None):
        """Desplegable con la biblioteca de grunge (y «sin» = usar ruido, si se da)."""
        combo = QtWidgets.QComboBox()
        if sin:
            combo.addItem(sin, "")
        for textura in cg.catalogo():
            combo.addItem(textura["nombre"], textura["id"])
        return combo

    def _poner_combo(self, combo, valor):
        combo.setCurrentIndex(max(0, combo.findData(valor or "")))

    def _caja(self, minimo, maximo, decimales, sufijo, al_cambiar):
        caja = QtWidgets.QDoubleSpinBox()
        caja.setRange(minimo, maximo)
        caja.setDecimals(decimales)
        caja.setSuffix(sufijo)
        caja.setKeyboardTracking(False)   # solo al soltar o pulsar Intro: calibrar tarda
        caja.valueChanged.connect(lambda v: None if self._cargando else al_cambiar(v))
        return caja

    # --- Estado ---------------------------------------------------------------------------------

    def capa_actual(self):
        if self.actual is None:
            return None
        for c in self.pila["capas"]:
            if c["id"] == self.actual:
                return c
        return None

    def _refrescar_todo(self):
        hay_objeto = self.objeto is not None
        nombre = self.objeto.split("|")[-1] if hay_objeto else None
        self.etiqueta_objeto.setText(t("cap_objeto", objeto=nombre) if hay_objeto else t("cap_sin_objeto"))
        for w in (self.boton_reconstruir, self.boton_quitar_todo, self.lista, self.boton_receta, self.caja_relieve):
            w.setEnabled(hay_objeto)
        self._cargando = True
        self.caja_relieve.setValue(self.pila.get("relieve", cp.RELIEVE_DEFECTO))
        self._cargando = False
        self._rellenar_lista()
        self._poner_controles()
        self._poner_visor()
        if not self.lista_inteligentes.count():
            self.rellenar_inteligentes()
        self._poner_botones_inteligentes()

    # --- Materiales inteligentes ----------------------------------------------------------------

    def _carpeta_ajustes(self):
        a = getattr(self.ventana, "ajustes", None)
        return getattr(a, "carpeta", "") or ""

    def rellenar_inteligentes(self, elegir=None):
        """Llena la rejilla con los incluidos y los del usuario (``elegir``: ruta a dejar elegida)."""
        self.lista_inteligentes.clear()
        vacio = QtGui.QPixmap(TAM_MINIATURA, TAM_MINIATURA)
        vacio.fill(QtGui.QColor("#2a2a2a"))
        for e in ci.listar(self._carpeta_ajustes()):
            icono = QtGui.QPixmap(e["miniatura"]) if e["miniatura"] else QtGui.QPixmap()
            if icono.isNull():
                icono = vacio
            item = QtWidgets.QListWidgetItem(QtGui.QIcon(icono), e["nombre"])
            item.setData(ID, e)
            ayuda = e["descripcion"] or e["nombre"]
            ayuda += "\n" + t("cap_int_detalle", categoria=e["categoria"] or "-", n=e["capas"])
            if e["propio"]:
                ayuda += "\n" + t("cap_int_propio")
            item.setToolTip(ayuda)
            self.lista_inteligentes.addItem(item)
            if elegir and e["ruta"] == elegir:
                self.lista_inteligentes.setCurrentItem(item)
        self._poner_botones_inteligentes()

    def inteligente_actual(self):
        item = self.lista_inteligentes.currentItem()
        return item.data(ID) if item is not None else None

    def _poner_botones_inteligentes(self):
        e = self.inteligente_actual()
        hay = self.objeto is not None
        self.boton_aplicar_int.setEnabled(hay and e is not None)
        self.boton_encima_int.setEnabled(hay and e is not None)
        self.boton_guardar_int.setEnabled(bool(self.pila["capas"]))
        self.boton_borrar_int.setEnabled(bool(e and e["propio"]))

    def aplicar_inteligente(self, encima=False):
        e = self.inteligente_actual()
        if e is None:
            return
        if not self.objeto:
            self.ventana.mensaje(t("cap_elige_objeto"), error=True)
            return
        try:
            datos = ci.cargar(e["ruta"])
            self.pila = ci.aplicar(datos, self.pila, encima=encima)
        except cp.ErrorPila as error:
            self.ventana.mensaje(str(error), error=True)
            return
        self.actual = self.pila["capas"][-1]["id"] if self.pila["capas"] else None
        self._rellenar_lista()
        self._poner_controles()
        self._tocar(lista=False)
        self._poner_botones_inteligentes()
        self.ventana.mensaje(t("cap_int_aplicado_encima" if encima else "cap_int_aplicado", nombre=datos["nombre"]))

    def guardar_inteligente(self, nombre=None, miniatura=True):
        """Guarda la pila del panel como material inteligente del usuario (pide el nombre)."""
        if not self.pila["capas"]:
            return None
        if nombre is None:
            nombre, ok = QtWidgets.QInputDialog.getText(self, t("cap_int_guardar"), t("cap_int_nombre"),
                                                        text=self.objeto.split("|")[-1] if self.objeto else "")
            if not ok:
                return None
        carpeta = ci.carpeta_usuario(self._carpeta_ajustes())
        if not carpeta:
            self.ventana.mensaje(t("cap_int_sin_carpeta"), error=True)
            return None
        try:
            datos = ci.crear(self.pila, nombre, t("cap_int_categoria_propia"))
            ruta = ci.guardar(carpeta, datos)
        except (cp.ErrorPila, OSError) as error:
            self.ventana.mensaje(str(error), error=True)
            return None
        if miniatura:
            self.ventana.mensaje(t("cap_int_miniatura"))
            QtWidgets.QApplication.processEvents()
            QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
            self._compilando = True
            try:
                self.ventana._seguro(self.servicios.capas_miniatura, datos["pila"], ci.ruta_miniatura(ruta))
            finally:
                self._compilando = False
                QtWidgets.QApplication.restoreOverrideCursor()
        self.rellenar_inteligentes(elegir=ruta)
        self.ventana.mensaje(t("cap_int_guardado", nombre=datos["nombre"]))
        return ruta

    def borrar_inteligente(self, confirmar=True):
        e = self.inteligente_actual()
        if not e or not e["propio"]:
            return False
        if confirmar:
            r = QtWidgets.QMessageBox.question(self, t("cap_int_borrar"), t("cap_int_borrar_pregunta",
                                                                             nombre=e["nombre"]))
            if r != QtWidgets.QMessageBox.Yes:
                return False
        ci.borrar(e["ruta"])
        self.rellenar_inteligentes()
        self.ventana.mensaje(t("cap_int_borrado", nombre=e["nombre"]))
        return True

    def visor_desactualizado(self):
        return bool(self.horneado) and self.horneado.get("huella") != cp.huella(self.pila)

    def _poner_visor(self):
        hay = self.objeto is not None
        self.boton_hornear.setEnabled(hay and bool(self.pila["capas"]))
        self.boton_quitar_horneado.setEnabled(hay and bool(self.horneado))
        if not self.horneado:
            texto, papel = t("cap_visor_sin"), "tenue"
        elif self.visor_desactualizado():
            texto, papel = t("cap_visor_viejo"), "aviso"
        else:
            texto, papel = t("cap_visor_ok", fecha=self.horneado.get("fecha", ""),
                             res=self.horneado.get("resolucion", "")), "tenue"
        self.etiqueta_visor.setText(texto)
        self.etiqueta_visor.setStyleSheet("color:#f0c060" if papel == "aviso" else "")
        self._poner_botones_inteligentes()

    def _rellenar_lista(self):
        self._cargando = True
        self.lista.clear()
        for c in reversed(self.pila["capas"]):   # arriba la capa de encima, como en Painter
            item = QtWidgets.QListWidgetItem(self._texto_item(c))
            item.setData(ID, c["id"])
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
            item.setCheckState(Qt.Checked if c["visible"] else Qt.Unchecked)
            item.setToolTip(t("cap_item_ayuda"))
            self.lista.addItem(item)
            if c["id"] == self.actual:
                self.lista.setCurrentItem(item)
        if self.lista.currentItem() is None and self.lista.count():
            self.lista.setCurrentRow(0)
            self.actual = self.lista.currentItem().data(ID)
        if not self.lista.count():
            self.actual = None
        self._cargando = False

    def _texto_item(self, c):
        m = c.get("mascara")
        if not m:
            detalle = t("cap_item_entera")
        elif m["generador"] in cp.CALIBRABLES or m["generador"] == "direccion":
            detalle = t("cap_item_mascara", generador=t("cap_gen_" + m["generador"]),
                        cantidad=int(round(m.get("cantidad", 0) * 100)))
        else:
            detalle = t("cap_gen_" + m["generador"])
        if m and m.get("invertir"):
            detalle += " " + t("cap_item_invertida")
        if c["opacidad"] < 0.999:
            detalle += " · {}%".format(int(round(c["opacidad"] * 100)))
        return "{}   —   {}".format(c["nombre"], detalle)

    def _poner_controles(self):
        c = self.capa_actual()
        self.tarjeta_capa.setVisible(c is not None)
        self.tarjeta_mascara.setVisible(c is not None)
        for b in (self.boton_duplicar, self.boton_subir, self.boton_bajar, self.boton_borrar):
            b.setEnabled(c is not None)
        if c is None:
            return
        self._cargando = True
        self.campo_nombre.setText(c["nombre"])
        self.d_opacidad.poner(c["opacidad"])
        self.boton_color.poner(c["valores"]["color_base"])
        self.d_rugosidad.poner(c["valores"]["rugosidad"])
        self.d_metal.poner(c["valores"]["metal"])
        self.d_altura.poner(c["valores"].get("altura", 0.5))
        for canal, casilla in self.casillas_canal.items():
            casilla.setChecked(canal in c["canales"])
        v = c.get("variacion") or cp.VARIACION_DEFECTO
        self.d_var_color.poner(v["color"])
        self.d_var_rugosidad.poner(v["rugosidad"])
        self.d_var_altura.poner(v.get("altura", 0.0))
        self.caja_var_escala.setValue(v["escala"])
        self._poner_combo(self.combo_var_grunge, v.get("grunge"))
        m = c.get("mascara")
        g = m["generador"] if m else ""
        self.combo_generador.setCurrentIndex(max(0, self.combo_generador.findData(g)))
        if m:
            self.d_cantidad.poner(m.get("cantidad", 0.5) * 100.0)
            self.d_dureza.poner(m.get("dureza", 0.5))
            self.caja_radio.setValue(m.get("radio", 2.5))
            self.caja_suavizado.setValue(m.get("suavizado", 0.0))
            self.caja_escala.setValue(m.get("escala", 10.0))
            self.combo_eje.setCurrentIndex(max(0, self.combo_eje.findData(m.get("eje", "+Y"))))
            self.caja_desde.setValue(m.get("desde", 0.0))
            self.caja_hasta.setValue(m.get("hasta", 20.0))
            self.casilla_invertir.setChecked(bool(m.get("invertir")))
            self.d_ruido_borde.poner(m.get("ruido_borde", 0.0))
            self.caja_escala_ruido.setValue(m.get("escala_ruido", 4.0))
            self.d_contraste.poner(m.get("contraste", 0.0))
            self._poner_combo(self.combo_grunge, m.get("grunge"))
            self.combo_capa_ref.clear()
            self.combo_capa_ref.addItem(t("cap_capa_ref_ninguna"), "")
            for otra in cp.capas_referenciables(self.pila, c):
                self.combo_capa_ref.addItem(otra["nombre"], otra["id"])
            self._poner_combo(self.combo_capa_ref, m.get("capa"))
            self._poner_combo(self.combo_modo, m.get("modo", "alrededor"))
            self.d_ancho.poner(m.get("ancho", 0.04) * 100.0)
            self._poner_combo(self.combo_grunge_borde, m.get("grunge_borde"))
        self._visibilidad(g)
        self._actualizar_aviso()
        self._cargando = False

    def _actualizar_aviso(self):
        """Avisa si la cantidad pide más superficie de la que tiene señal (p. ej. bordes en
        un objeto casi liso): la máscara se queda en lo que hay."""
        c = self.capa_actual()
        m = (c or {}).get("mascara")
        p = cp.percentiles_validos(m) if m else None
        maximo = cp.cobertura_maxima(p) if p else 1.0
        ver = bool(p) and m.get("cantidad", 0.0) > maximo + 0.01
        self.aviso_maximo.setText(t("cap_maximo", n=int(round(maximo * 100))) if ver else "")
        self.aviso_maximo.setVisible(ver)

    def _visibilidad(self, generador):
        propios = CONTROLES.get(generador, ())
        for clave, (etiqueta, widget) in self.filas.items():
            if clave in ("cantidad", "dureza"):
                ver = (bool(generador) and generador not in ("altura", "capa") or
                       (clave == "dureza" and generador == "altura"))
            elif clave in ("radio", "escala", "eje", "desde", "hasta", "grunge", "capa", "modo", "suavizado"):
                ver = clave in propios
            elif clave == "ancho":
                ver = clave in propios and self.combo_modo.currentData() in ("alrededor", "nucleo")
            elif clave in ("escala_ruido", "grunge_borde"):
                ver = (bool(generador) and generador not in ("ruido", "textura", "capa") and
                       self.d_ruido_borde.valor() > 0)
            elif clave in ("ruido_borde", "contraste"):
                ver = bool(generador) and generador not in ("ruido", "textura", "capa") or (
                    clave == "contraste" and generador in ("ruido", "textura"))
            else:
                ver = bool(generador)
            etiqueta.setVisible(ver)
            widget.setVisible(ver)

    # --- Cambios --------------------------------------------------------------------------------

    def _tocar(self, lista=True):
        """La pila ha cambiado: refrescar la fila y recompilar tras una pausa."""
        if lista:
            item = self.lista.currentItem()
            c = self.capa_actual()
            if item is not None and c is not None:
                self._cargando = True
                item.setText(self._texto_item(c))
                self._cargando = False
        if self.objeto:
            self._compilar_t.start()
        self._poner_visor()

    def _cambiar_capa(self, clave, valor):
        c = self.capa_actual()
        if self._cargando or c is None or c.get(clave) == valor:
            return
        c[clave] = valor
        self._tocar()

    def _cambiar_valor(self, canal, valor):
        c = self.capa_actual()
        if self._cargando or c is None:
            return
        c["valores"][canal] = valor
        self._tocar(lista=False)

    def _cambiar_variacion(self, clave, valor):
        c = self.capa_actual()
        if self._cargando or c is None:
            return
        v = dict(c.get("variacion") or cp.VARIACION_DEFECTO)
        v[clave] = valor
        if clave == "grunge" and valor:
            v["escala"] = cg.cm(valor)
            self._cargando = True
            self.caja_var_escala.setValue(v["escala"])
            self._cargando = False
        v = cp.normalizar_variacion(v)
        if v:
            c["variacion"] = v
        else:
            c.pop("variacion", None)
        self._tocar(lista=False)

    def _cambiar_relieve(self, valor):
        if self._cargando or abs(self.pila.get("relieve", cp.RELIEVE_DEFECTO) - valor) < 1e-6:
            return
        self.pila["relieve"] = valor
        self._tocar(lista=False)

    def _cambiar_canales(self):
        c = self.capa_actual()
        if self._cargando or c is None:
            return
        c["canales"] = [k for k in cp.ORDEN_CANALES if self.casillas_canal[k].isChecked()]
        self._tocar(lista=False)

    def _cambiar_mascara(self, clave, valor):
        c = self.capa_actual()
        if self._cargando or c is None or not c.get("mascara"):
            return
        c["mascara"][clave] = valor
        c["mascara"] = cp.normalizar_mascara(c["mascara"])
        if clave in ("ruido_borde", "modo"):
            self._visibilidad(c["mascara"]["generador"])
        self._tocar()

    def _cambiar_grunge(self, clave, clave_escala):
        """Elegir una textura de grunge pone también su tamaño recomendado."""
        c = self.capa_actual()
        if self._cargando or c is None or not c.get("mascara"):
            return
        combo = self.combo_grunge if clave == "grunge" else self.combo_grunge_borde
        valor = combo.currentData() or ""
        if c["mascara"].get(clave, "") == valor:
            return
        c["mascara"][clave] = valor
        if valor:
            c["mascara"][clave_escala] = cg.cm(valor)
        c["mascara"] = cp.normalizar_mascara(c["mascara"])
        self._cargando = True
        (self.caja_escala if clave_escala == "escala" else self.caja_escala_ruido).setValue(
            c["mascara"][clave_escala])
        self._cargando = False
        self._tocar()

    def _al_cambiar_generador(self, _indice):
        c = self.capa_actual()
        if self._cargando or c is None:
            return
        g = self.combo_generador.currentData()
        anterior = c.get("mascara") or {}
        if not g:
            c["mascara"] = None
        else:
            # se conservan cantidad, dureza y filtros al cambiar de generador
            conservar = {k: anterior[k] for k in ("cantidad", "dureza", "invertir", "ruido_borde", "escala_ruido",
                                                    "contraste", "grunge_borde") if k in anterior}
            c["mascara"] = cp.nueva_mascara(g, **conservar)
        self._poner_controles()
        self._tocar()

    def _al_elegir(self, item, _anterior=None):
        if self._cargando:
            return
        self.actual = item.data(ID) if item is not None else None
        self._poner_controles()

    def _al_cambiar_item(self, item):
        if self._cargando:
            return
        for c in self.pila["capas"]:
            if c["id"] == item.data(ID):
                visible = item.checkState() == Qt.Checked
                if c["visible"] != visible:
                    c["visible"] = visible
                    self._tocar(lista=False)

    def _al_reordenar(self):
        if self._cargando:
            return
        orden = [self.lista.item(i).data(ID) for i in range(self.lista.count())]
        por_id = {c["id"]: c for c in self.pila["capas"]}
        self.pila["capas"] = [por_id[i] for i in reversed(orden) if i in por_id]
        self._tocar(lista=False)

    # --- Acciones -------------------------------------------------------------------------------

    def usar_seleccion(self):
        objeto = self.ventana._seguro(self.servicios.capas_objeto_seleccionado)
        if not objeto:
            self.ventana.mensaje(t("cap_elige_objeto"), error=True)
            return
        self.cargar_objeto(objeto)

    def showEvent(self, evento):
        self._vigia_t.start()
        super(PestanaCapas, self).showEvent(evento)

    def hideEvent(self, evento):
        self._vigia_t.stop()
        super(PestanaCapas, self).hideEvent(evento)

    def enterEvent(self, evento):
        # al volver al panel (p. ej. tras Ctrl+Z en el visor) se relee la pila del objeto
        self.recargar()
        super(PestanaCapas, self).enterEvent(evento)

    def al_mostrar(self):
        """Al abrir la pestaña: si no hay objeto, coge el seleccionado (sin quejarse si no hay)."""
        if self.objeto is None:
            objeto = self.ventana._seguro(self.servicios.capas_objeto_seleccionado)
            if objeto:
                self.cargar_objeto(objeto)
        else:
            self.recargar()

    def cargar_objeto(self, objeto):
        self._compilar_ahora_si_hace_falta()
        self.objeto = objeto
        self.pila = self.ventana._seguro(self.servicios.capas_leer, objeto) or cp.nueva_pila()
        self.horneado = self.ventana._seguro(self.servicios.capas_horneado, objeto)
        self.actual = self.pila["capas"][-1]["id"] if self.pila["capas"] else None
        self._refrescar_todo()
        n = len(self.pila["capas"])
        self.etiqueta_estado.setText(t("cap_estado_capas", n=n) if n else t("cap_estado_vacio"))

    def recargar(self):
        """Vuelve a leer la pila del objeto (tras Ctrl+Z en Maya, por ejemplo)."""
        if self.objeto and not self._compilar_t.isActive() and not self._compilando:
            if not self.ventana._seguro(self.servicios.existe_objeto, self.objeto):
                self.objeto = None
                self.pila = cp.nueva_pila()
                self.horneado = None
                self._refrescar_todo()
                return
            leida = self.ventana._seguro(self.servicios.capas_leer, self.objeto) or cp.nueva_pila()
            horneado = self.ventana._seguro(self.servicios.capas_horneado, self.objeto)
            if horneado != self.horneado:
                self.horneado = horneado
                self._poner_visor()
            if cp.a_json(leida) == cp.a_json(self.pila):
                return   # nada cambió: no se rehace la lista
            actual = self.actual
            self.pila = leida
            self.actual = actual
            self._refrescar_todo()

    def anadir_receta(self):
        receta = self.ventana.receta
        if not self.objeto:
            self.ventana.mensaje(t("cap_elige_objeto"), error=True)
            return
        primera = not self.pila["capas"]
        mascara = None if primera else cp.nueva_mascara("ruido")
        nueva = cp.nueva_capa(self.pila, receta.get("nombre", "Capa"), cp.valores_de_receta(receta),
                              mascara=mascara, receta=receta)
        self.actual = nueva["id"]
        self._rellenar_lista()
        self._poner_controles()
        self._tocar(lista=False)
        self.ventana.mensaje(t("cap_anadida", nombre=nueva["nombre"]))

    def duplicar(self):
        c = self.capa_actual()
        if c is None:
            return
        copia = copy.deepcopy(c)
        copia["id"] = ""
        copia["nombre"] = t("cap_copia", nombre=c["nombre"])
        indice = self.pila["capas"].index(c)
        self.pila["capas"].insert(indice + 1, copia)
        self.pila = cp.normalizar(self.pila)
        self.actual = self.pila["capas"][indice + 1]["id"]
        self._rellenar_lista()
        self._poner_controles()
        self._tocar(lista=False)

    def mover(self, sentido):
        c = self.capa_actual()
        if c is None:
            return
        indice = self.pila["capas"].index(c)
        cp.mover(self.pila, c["id"], indice + sentido)
        self._rellenar_lista()
        self._tocar(lista=False)

    def borrar(self):
        c = self.capa_actual()
        if c is None:
            return
        indice = self.pila["capas"].index(c)
        cp.quitar(self.pila, c["id"])
        if self.pila["capas"]:
            self.actual = self.pila["capas"][max(0, indice - 1)]["id"]
        else:
            self.actual = None
        self._rellenar_lista()
        self._poner_controles()
        self._tocar(lista=False)

    def reconstruir(self):
        if self.objeto:
            self._compilar_t.stop()
            self.compilar(forzar_calibracion=True)

    def quitar_todo(self):
        if not self.objeto:
            return
        self._compilar_t.stop()
        if self.ventana._seguro(self.servicios.capas_quitar, self.objeto):
            self.pila = cp.nueva_pila()
            self.actual = None
            self.horneado = None
            self._refrescar_todo()
            self.etiqueta_estado.setText(t("cap_estado_quitado"))

    def compilar(self, forzar_calibracion=False):
        if not self.objeto:
            return
        # medir una máscara nueva tarda un par de segundos: cursor de espera
        QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
        self._compilando = True
        try:
            material = self.ventana._seguro(self.servicios.capas_compilar, self.objeto, self.pila,
                                            forzar_calibracion)
        finally:
            self._compilando = False
            QtWidgets.QApplication.restoreOverrideCursor()
        if material:
            # la pila vuelve con la calibración puesta: guardarla para no recalibrar
            leida = self.ventana._seguro(self.servicios.capas_leer, self.objeto)
            if leida and self._compilar_t.isActive():
                # hubo cambios mientras se medía: se conservan y solo se toma la calibración
                self._copiar_calibracion(leida)
            elif leida:
                self.pila = leida
            self._actualizar_aviso()
            self._poner_visor()
            n = len(self.pila["capas"])
            self.etiqueta_estado.setText(t("cap_estado_capas", n=n) if n else t("cap_estado_vacio"))

    def hornear(self):
        if not self.objeto or not self.pila["capas"]:
            return
        self._compilar_ahora_si_hace_falta()
        resolucion = self.combo_resolucion.currentData()
        self.ventana.mensaje(t("cap_horneando"))
        QtWidgets.QApplication.processEvents()
        QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
        self._compilando = True
        inicio = time.time()
        try:
            info = self.ventana._seguro(self.servicios.capas_hornear, self.objeto, resolucion)
        finally:
            self._compilando = False
            QtWidgets.QApplication.restoreOverrideCursor()
        if info:
            self.horneado = info
            self.ventana.mensaje(t("cap_horneado_hecho", s=int(round(time.time() - inicio))))
        self._poner_visor()

    def quitar_horneado(self):
        if self.objeto and self.ventana._seguro(self.servicios.capas_quitar_horneado, self.objeto):
            self.horneado = None
        self._poner_visor()

    def _copiar_calibracion(self, leida):
        por_id = {c["id"]: c for c in leida["capas"]}
        for c in self.pila["capas"]:
            m, otra = c.get("mascara"), por_id.get(c["id"])
            mo = (otra or {}).get("mascara")
            if m and mo and m["generador"] == mo["generador"] and mo.get("calibracion"):
                m["calibracion"] = mo["calibracion"]

    def _compilar_ahora_si_hace_falta(self):
        if self._compilar_t.isActive():
            self._compilar_t.stop()
            self.compilar()

    def al_cambiar_escena(self):
        self._compilar_t.stop()
        self.objeto = None
        self.pila = cp.nueva_pila()
        self.actual = None
        self.horneado = None
        self._refrescar_todo()
        self.etiqueta_estado.setText(t("cap_ayuda"))

    def cerrar(self):
        self._vigia_t.stop()
        self._compilar_ahora_si_hace_falta()
