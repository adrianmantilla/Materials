"""Pila de capas de un objeto (pestaña Capas): el modelo, sin Maya.

La pila es la única verdad: se guarda como JSON en el objeto y los nodos de Arnold se
regeneran a partir de ella (``capas_maya``). Nada se enlaza a la biblioteca: al añadir
una capa se copian los valores de la receta.

Una pila::

    {"formato": 1,
     "capas": [  # de abajo arriba
        {"id": "c1", "nombre": "Acero", "visible": True, "opacidad": 1.0,
         "canales": ["color_base", "rugosidad", "metal"],
         "valores": {"color_base": "#8c8f94", "rugosidad": 0.35, "metal": 1.0},
         "mascara": None},
        {"id": "c2", "nombre": "Pintura", ...,
         "mascara": {"generador": "bordes", "radio": 2.5, "cantidad": 0.6, "dureza": 0.6,
                     "invertir": True, "ruido_borde": 0.0, "escala_ruido": 4.0,
                     "nivel": [0.0, 1.0], "contraste": 0.0}}]}

Canales con nombre fijo (regla 9 de la ruta): la exportación futura solo tendrá que
empaquetar estos canales, ya horneados.
"""

import copy
import json

from materials import capas_grunge as cg
from materials import color as col

FORMATO = 1

# canal -> (tipo, atributo de openPBRSurface, valor de fondo)
CANALES = {
    "color_base": ("rgb", "baseColor", "#808080"),
    "rugosidad": ("float", "specularRoughness", 0.5),
    "metal": ("float", "baseMetalness", 0.0),
    # altura de la capa (0,5 = neutra): no va a un atributo del material sino a un bump de
    # Arnold; ver tiene_relieve() y el «relieve» de la pila (cm para la altura 0..1)
    "altura": ("float", None, 0.5),
}
ORDEN_CANALES = ("color_base", "rugosidad", "metal", "altura")
RELIEVE_DEFECTO = 1.0   # cm de relieve entre altura 0 y 1 (exagerado, como en Painter: a escala real no se ve)

# Cuántas capas caben en un nodo aiLayerRgba / aiLayerFloat: 8 huecos, el primero es el
# fondo (o la salida del nodo anterior de la cadena).
HUECOS_NODO = 8
CAPAS_POR_NODO = HUECOS_NODO - 1

# Generadores de máscara y sus parámetros por defecto.
# - señal: lo que mide Arnold, llevada a 0..1 (1 = donde más hay de aquello).
# - cantidad: cuánta superficie cubre (0 nada, 1 todo).
# - dureza: 0 borde muy suave, 1 borde seco.
GENERADORES = {
    # suavizado (cm): > 0 = mapa de malla horneado y difuminado en vez de la señal en vivo
    "bordes": {"radio": 2.5, "cantidad": 0.3, "dureza": 0.6, "suavizado": 0.0},   # cantos (aiCurvature)
    "huecos": {"radio": 6.0, "cantidad": 0.3, "dureza": 0.4, "suavizado": 0.0},   # rincones (AO)
    "direccion": {"eje": "+Y", "cantidad": 0.3, "dureza": 0.7},     # caras que miran a un eje
    "altura": {"desde": 0.0, "hasta": 20.0, "dureza": 0.5},         # cm en espacio del objeto, 1 abajo
    "ruido": {"escala": 10.0, "cantidad": 0.5, "dureza": 0.5},      # manchas (aiNoise), cm
    # textura de la biblioteca de grunge en triplanar; escala = cm que mide la textura
    "textura": {"grunge": "aranazos_finos", "escala": 30.0, "cantidad": 0.3, "dureza": 0.7},
    # la máscara de otra capa: «dentro» (la misma zona) o «alrededor» (una franja junto a su
    # borde, de «ancho» = fracción de superficie): óxido alrededor de los saltados, mugre
    # junto al borde de la pintura...
    "capa": {"capa": "", "modo": "alrededor", "ancho": 0.08},
}
MODOS_CAPA = ("dentro", "alrededor", "nucleo")
EJES = ("+X", "-X", "+Y", "-Y", "+Z", "-Z")
# Generadores cuya señal depende de la forma: se calibran (percentiles horneados) para que
# «cantidad» sea la fracción de superficie cubierta en cualquier objeto.
CALIBRABLES = ("bordes", "huecos", "ruido")
# Sube al cambiar cómo se calcula la señal de un generador: invalida calibraciones viejas.
VERSION_SENAL = {"huecos": 2}
# Variación de una capa: manchas de ruido que aclaran y oscurecen su color y suben y bajan
# su rugosidad (sin ella, una capa es un valor plano). Solo se guarda si alguna es > 0.
# Con «grunge» (id de la biblioteca) las manchas son esa textura en vez de ruido: arañazos
# que suben la rugosidad, poros que hunden la altura...
VARIACION_DEFECTO = {"color": 0.0, "rugosidad": 0.0, "altura": 0.0, "escala": 20.0, "grunge": ""}
# grunge_borde: con un id, el ruido de borde usa esa textura (desgaste que entra por los
# arañazos o los saltados) en vez de manchas de ruido.
FILTROS_DEFECTO = {"invertir": False, "ruido_borde": 0.0, "escala_ruido": 4.0, "nivel": [0.0, 1.0],
                   "contraste": 0.0, "grunge_borde": ""}


class ErrorPila(ValueError):
    pass


def _acotar(v, a=0.0, b=1.0):
    try:
        v = float(v)
    except (TypeError, ValueError):
        v = a
    return min(b, max(a, v))


# ---------------------------------------------------------------- crear

def nueva_pila():
    return {"formato": FORMATO, "capas": [], "relieve": RELIEVE_DEFECTO}


def _nuevo_id(pila):
    usados = {c.get("id") for c in pila.get("capas", [])}
    n = 1
    while "c{}".format(n) in usados:
        n += 1
    return "c{}".format(n)


def valores_de_receta(receta):
    """Los canales de una capa a partir de una receta de Materials (se copian, no se enlazan)."""
    return {"color_base": receta.get("color", CANALES["color_base"][2]),
            "rugosidad": _acotar(receta.get("rugosidad", 0.5)),
            "metal": _acotar(receta.get("metal", 0.0)), "altura": 0.5}


def nueva_mascara(generador, **parametros):
    if generador not in GENERADORES:
        raise ErrorPila("generador desconocido: {}".format(generador))
    m = {"generador": generador}
    m.update(copy.deepcopy(GENERADORES[generador]))
    m.update(copy.deepcopy(FILTROS_DEFECTO))
    m.update(parametros)
    return normalizar_mascara(m)


def nueva_capa(pila, nombre, valores, mascara=None, canales=None, opacidad=1.0, receta=None):
    """Añade una capa encima de todas y la devuelve. ``valores``: canal -> valor."""
    capa = {"id": _nuevo_id(pila), "nombre": nombre, "visible": True, "opacidad": opacidad,
            "canales": list(canales) if canales else list(ORDEN_CANALES),
            "valores": dict(valores), "mascara": mascara}
    if receta:
        capa["receta"] = receta.get("nombre", "")
    capa = normalizar_capa(capa)
    pila.setdefault("capas", []).append(capa)
    return capa


# ---------------------------------------------------------------- normalizar

def normalizar_mascara(m):
    if not m:
        return None
    g = m.get("generador")
    if g not in GENERADORES:
        raise ErrorPila("generador desconocido: {}".format(g))
    salida = {"generador": g}
    for clave, defecto in list(GENERADORES[g].items()) + list(FILTROS_DEFECTO.items()):
        v = m.get(clave, defecto)
        if clave == "eje":
            v = v if v in EJES else "+Y"
        elif clave == "nivel":
            try:
                a, b = _acotar(v[0]), _acotar(v[1])
            except (TypeError, IndexError):
                a, b = 0.0, 1.0
            v = [min(a, b), max(a, b)] if a != b else [0.0, 1.0]
        elif clave == "invertir":
            v = bool(v)
        elif clave == "grunge":
            v = v if cg.existe(v) else (cg.ids() or [defecto])[0]
        elif clave == "grunge_borde":
            v = v if v and cg.existe(v) else ""
        elif clave == "capa":
            v = str(v or "")
        elif clave == "modo":
            v = v if v in MODOS_CAPA else "alrededor"
        elif clave in ("radio", "escala", "escala_ruido"):
            v = _acotar(v, 0.01, 10000.0)
        elif clave == "suavizado":
            v = _acotar(v, 0.0, 100.0)
        elif clave in ("desde", "hasta"):
            v = _acotar(v, -100000.0, 100000.0)
        elif clave == "contraste":
            v = _acotar(v, -1.0, 1.0)
        else:
            v = _acotar(v)
        salida[clave] = v
    if g == "altura" and salida["desde"] == salida["hasta"]:
        salida["hasta"] = salida["desde"] + 1.0
    cal = m.get("calibracion")
    if g in CALIBRABLES and isinstance(cal, dict) and _percentiles_ok(cal.get("p")):
        salida["calibracion"] = {"clave": str(cal.get("clave", "")),
                                 "p": [round(float(v), 5) for v in cal["p"]],
                                 "pixeles": int(cal.get("pixeles", 0))}
    return salida


def normalizar_variacion(v):
    """Variación normalizada, o None si no varía nada."""
    if not isinstance(v, dict):
        return None
    grunge = v.get("grunge") or ""
    salida = {"color": _acotar(v.get("color", 0.0)), "rugosidad": _acotar(v.get("rugosidad", 0.0)),
              "altura": _acotar(v.get("altura", 0.0)),
              "escala": _acotar(v.get("escala", VARIACION_DEFECTO["escala"]), 0.01, 10000.0),
              "grunge": grunge if cg.existe(grunge) else ""}
    if salida["color"] <= 0.0 and salida["rugosidad"] <= 0.0 and salida["altura"] <= 0.0 and not salida["grunge"]:
        return None
    return salida


def variacion_de(capa, canal):
    """Cuánto varía ``canal`` en la capa (0 = plano). El metal no varía."""
    v = capa.get("variacion") or {}
    return float(v.get({"color_base": "color", "rugosidad": "rugosidad", "altura": "altura"}.get(canal, ""), 0.0))


def normalizar_capa(capa):
    c = {"id": str(capa.get("id") or ""), "nombre": str(capa.get("nombre") or "Capa"),
         "visible": bool(capa.get("visible", True)), "opacidad": _acotar(capa.get("opacidad", 1.0))}
    canales = [k for k in ORDEN_CANALES if k in (capa.get("canales") or ORDEN_CANALES)]
    c["canales"] = canales
    valores = {}
    origen = capa.get("valores") or {}
    for canal in ORDEN_CANALES:
        tipo, _, fondo = CANALES[canal]
        v = origen.get(canal, fondo)
        if tipo == "rgb":
            v = v if col.hex_valido(v) else fondo
        else:
            v = _acotar(v)
        valores[canal] = v
    c["valores"] = valores
    c["mascara"] = normalizar_mascara(capa.get("mascara"))
    variacion = normalizar_variacion(capa.get("variacion"))
    if variacion:
        c["variacion"] = variacion
    if capa.get("receta"):
        c["receta"] = str(capa["receta"])
    return c


def migrar(pila):
    """Lleva una pila guardada con un formato antiguo al actual (nunca falla por una pila vieja)."""
    if not isinstance(pila, dict):
        raise ErrorPila("la pila no es un diccionario")
    formato = pila.get("formato", 0)
    if formato > FORMATO:
        raise ErrorPila("pila de una versión más nueva de Materials (formato {})".format(formato))
    pila = copy.deepcopy(pila)
    if formato == 0:
        # formato 0 (prototipos de la fase 0): lista «capas» con «color», «rugosidad», «metal» sueltos
        for capa in pila.get("capas", []):
            if "valores" not in capa:
                capa["valores"] = {"color_base": capa.pop("color", None) or CANALES["color_base"][2],
                                   "rugosidad": capa.pop("rugosidad", 0.5), "metal": capa.pop("metal", 0.0)}
    pila["formato"] = FORMATO
    return pila


def normalizar(pila):
    pila = migrar(pila)
    capas, usados = [], set()
    for capa in pila.get("capas", []):
        c = normalizar_capa(capa)
        if not c["id"] or c["id"] in usados:
            c["id"] = _nuevo_id({"capas": capas})
        usados.add(c["id"])
        capas.append(c)
    _validar_referencias(capas)
    return {"formato": FORMATO, "capas": capas,
            "relieve": _acotar(pila.get("relieve", RELIEVE_DEFECTO), 0.0, 100.0)}


def referencia_valida(capas, c, ref_id):
    """¿Puede la capa ``c`` usar la máscara de ``ref_id``? Otra capa, con máscara propia que
    no sea a su vez «capa» (sin cadenas ni bucles)."""
    if not ref_id or ref_id == c.get("id"):
        return False
    for otra in capas:
        if otra["id"] == ref_id:
            m = otra.get("mascara")
            return bool(m) and m["generador"] != "capa"
    return False


def capas_referenciables(pila, c):
    """Capas cuya máscara puede usar ``c`` (para el desplegable de la pestaña)."""
    return [o for o in pila["capas"] if referencia_valida(pila["capas"], c, o["id"])]


def _validar_referencias(capas):
    for c in capas:
        m = c.get("mascara")
        if m and m["generador"] == "capa" and not referencia_valida(capas, c, m.get("capa")):
            m["capa"] = ""


def mascara_ampliada(m, ancho, encoger=False):
    """La máscara ``m`` con su zona visible crecida en ``ancho`` (fracción de superficie):
    «alrededor» es la ampliada menos la original. Con ``encoger`` la zona mengua en ``ancho``
    («núcleo»: el centro de cada mancha, p. ej. el acero que asoma dentro de un saltado)."""
    m = copy.deepcopy(m)
    ancho = _acotar(ancho)
    if encoger:
        ancho = -ancho
    else:
        m["ampliada"] = True   # una «Textura» ampliada baja también su piso: entra el halo de cada mancha
    if m["generador"] == "altura":
        d = ancho * 2.0 * (m["hasta"] - m["desde"])
        d = -d if m.get("invertir") else d
        m["desde"] += d
        m["hasta"] += d
    else:
        c = m.get("cantidad", 0.5)
        m["cantidad"] = _acotar(c - ancho if m.get("invertir") else c + ancho)
    return m


def a_json(pila):
    return json.dumps(normalizar(pila), ensure_ascii=False, sort_keys=True)


def huella(pila):
    """Resumen corto de lo que se ve de la pila (sin calibraciones): si cambia después de
    hornear, el visor está desactualizado."""
    import hashlib
    limpia = normalizar(pila)
    for c in limpia["capas"]:
        if c.get("mascara"):
            c["mascara"].pop("calibracion", None)
            for clave in ("grunge_borde", "suavizado"):   # claves nuevas vacías: misma huella
                if not c["mascara"].get(clave):
                    c["mascara"].pop(clave, None)
        if c.get("variacion") and not c["variacion"].get("grunge"):
            c["variacion"].pop("grunge", None)
    texto = json.dumps(limpia, ensure_ascii=False, sort_keys=True)
    return hashlib.sha1(texto.encode("utf-8")).hexdigest()[:12]


RESOLUCIONES = (512, 1024, 2048, 4096)


def desde_json(texto):
    if not texto:
        return nueva_pila()
    try:
        datos = json.loads(texto)
    except ValueError as error:
        raise ErrorPila("JSON de la pila no válido: {}".format(error))
    return normalizar(datos)


# ---------------------------------------------------------------- editar

def capa(pila, capa_id):
    for c in pila["capas"]:
        if c["id"] == capa_id:
            return c
    raise ErrorPila("no hay capa {}".format(capa_id))


def mover(pila, capa_id, posicion):
    """Pone la capa en ``posicion`` (0 = abajo del todo)."""
    c = capa(pila, capa_id)
    pila["capas"].remove(c)
    posicion = max(0, min(len(pila["capas"]), int(posicion)))
    pila["capas"].insert(posicion, c)


def quitar(pila, capa_id):
    pila["capas"].remove(capa(pila, capa_id))


# ---------------------------------------------------------------- planos para el compilador

def plan_canal(pila, canal):
    """Capas que afectan a un canal, de abajo arriba: lista de (capa, valor). Sin las ocultas."""
    if canal not in CANALES:
        raise ErrorPila("canal desconocido: {}".format(canal))
    return [(c, c["valores"][canal]) for c in pila["capas"] if c["visible"] and canal in c["canales"]]


def tiene_relieve(pila):
    """¿Hace falta bump? Solo si alguna capa visible cambia la altura (valor distinto del
    fondo o con variación de altura) y el relieve de la pila no es 0."""
    if float(pila.get("relieve", RELIEVE_DEFECTO)) <= 0.0:
        return False
    fondo = CANALES["altura"][2]
    for c, valor in plan_canal(pila, "altura"):
        if abs(float(valor) - fondo) > 1e-4 or variacion_de(c, "altura") > 0.0:
            return True
    return False


def valor_lineal(canal, valor):
    """Valor tal como se escribe en el nodo: color lineal (tupla) o float."""
    if CANALES[canal][0] == "rgb":
        return tuple(col.hex_a_lineal(valor))
    return float(valor)


def encadenar(n_capas):
    """Reparto de capas en nodos de 8 huecos: lista de listas de índices de capa.

    El hueco 1 de cada nodo es el fondo (primer nodo) o la salida del nodo anterior,
    así que caben 7 capas por nodo. Con 0 capas hay un nodo solo con el fondo."""
    if n_capas <= 0:
        return [[]]
    return [list(range(i, min(i + CAPAS_POR_NODO, n_capas))) for i in range(0, n_capas, CAPAS_POR_NODO)]


def umbrales(cantidad, dureza):
    """(entrada_min, entrada_max) del aiRange que convierte la señal 0..1 en máscara.

    La máscara vale 0 por debajo de ``entrada_min`` y 1 por encima de ``entrada_max``.
    Con cantidad 0 no cubre nada y con cantidad 1 lo cubre todo; la dureza estrecha la
    rampa (1 = borde casi seco)."""
    cantidad, dureza = _acotar(cantidad), _acotar(dureza)
    ancho = 0.02 + 0.6 * (1.0 - dureza)
    centro = (1.0 - cantidad) * (1.0 + ancho) - ancho / 2.0
    return centro - ancho / 2.0, centro + ancho / 2.0


# ---------------------------------------------------------------- calibración

def _percentiles_ok(p):
    try:
        return len(p) == 101 and all(float(a) <= float(b) + 1e-9 for a, b in zip(p, p[1:]))
    except (TypeError, ValueError):
        return False


def percentiles(valores):
    """Los 101 percentiles (0, 1, … 100 %) de una lista de valores."""
    if not valores:
        return [0.0] * 101
    v = sorted(valores)
    n = len(v) - 1
    salida = []
    for k in range(101):
        x = k / 100.0 * n
        i = int(x)
        f = x - i
        salida.append(v[i] if i >= n else v[i] * (1.0 - f) + v[i + 1] * f)
    return salida


def percentiles_validos(mascara):
    """Percentiles de la señal: los calibrados del objeto o, para «textura», los de la
    textura de grunge (se midieron al generarla)."""
    if (mascara or {}).get("generador") == "textura":
        p = cg.percentiles(mascara.get("grunge"))
        return p if _percentiles_ok(p) else None
    cal = (mascara or {}).get("calibracion") or {}
    p = cal.get("p")
    return p if _percentiles_ok(p) else None


def _interpolar(p, fraccion):
    x = min(1.0, max(0.0, fraccion)) * 100.0
    i = int(x)
    if i >= 100:
        return p[100]
    f = x - i
    return p[i] * (1.0 - f) + p[i + 1] * f


def suelo(p):
    """Valor de la señal por debajo del cual la superficie cuenta como «lisa» (sin señal).

    Si la señal tiene suelo (muchos píxeles a su mínimo: caras lisas para bordes y huecos),
    ese suelo no es 0 exacto: las facetas de un cilindro dan una curvatura débil y la
    calibración se hornea a 8 bits (todo lo que queda por debajo de 1/255 lee 0). El render
    sí ve esa señal débil, así que un corte pegado al mínimo pinta el cuerpo a medias, con
    vetas por faceta y motas del ruido de borde (bidón del 17-dic: metal 0,18 en el cuerpo).
    Con suelo, se exige un mínimo del 4 % de la señal fuerte (p99) y 3/255 (con el 2 % aún
    se veían en vivo vetas finas, una por faceta)."""
    rango = max(p[100] - p[0], 1e-4)
    base = p[0] + rango * 0.002
    if p[5] - p[0] < 1.0 / 255.0:
        return max(base, p[0] + 0.04 * (p[99] - p[0]), p[0] + 3.0 / 255.0)
    return base


def piso_textura(p):
    """Corte mínimo de una máscara «Textura»: un tercio de su valor fuerte. Las texturas se
    filtran al renderizar (mipmaps, mezcla del triplanar) y lo fino queda gris claro; con el
    suelo normal (4 %) ese halo entraba en la máscara y los saltados cubrían medio bidón."""
    return max(suelo(p), p[0] + 0.33 * (p[99] - p[0]))


def umbrales_calibrados(cantidad, dureza, p, piso=None):
    """(lo, hi) en el espacio de la señal para cubrir la fracción ``cantidad`` de la
    superficie (la de señal más alta). La dureza estrecha la franja de transición."""
    cantidad, dureza = _acotar(cantidad), _acotar(dureza)
    rango = max(p[100] - p[0], 1e-4)
    if cantidad <= 0.0:
        return p[100] + rango, p[100] + 2 * rango
    if cantidad >= 1.0:
        return p[0] - 2 * rango, p[0] - rango
    # franja de transición en fracción de superficie: estrecha, porque las señales de
    # Arnold tienen colas largas (AO del bidón: p80 0,008, p95 0,06, máx 0,5) y una franja
    # ancha reparte la máscara por todo el objeto como una nube tenue (prueba del 17-dic)
    ancho = 0.005 + 0.06 * (1.0 - dureza)
    corte = 1.0 - cantidad
    lo = _interpolar(p, corte - ancho / 2.0)
    hi = _interpolar(p, corte + ancho / 2.0)
    minimo = rango * 0.01
    # Si la cantidad pide más superficie de la que tiene señal (p. ej. 14 % de bordes en
    # un bidón casi liso), el corte caería en el suelo (las caras lisas). Se queda justo
    # por encima: la máscara cubre solo lo que hay y las caras lisas quedan fuera del todo.
    piso = suelo(p) if piso is None else piso
    if lo < piso:
        lo = piso
    if hi - lo < minimo:
        # se ensancha hacia arriba: si muchos píxeles valen justo «lo» (p. ej. 0 en una
        # cara lisa), quedan fuera de la máscara en vez de a medias
        hi = lo + minimo
    return lo, hi


def cerca_del_borde(cantidad, p, lo=None, franja=0.08):
    """Valor de la señal a partir del cual se aplica el ruido de borde: la franja de
    superficie justo por debajo del corte. Más abajo el ruido no hace nada (sin motas
    sueltas por todo el objeto). Con ``lo`` (el corte) queda siempre por debajo de él y
    por encima del suelo de la señal: los píxeles del suelo nunca reciben ruido."""
    c = _interpolar(p, 1.0 - _acotar(cantidad) - franja)
    if lo is None:
        return c
    d = lo - p[0]
    if d <= 0.0:
        return min(c, lo - 1e-4)
    # nunca por debajo del suelo: la señal débil de las caras lisas no recibe ruido (si el
    # corte está en el suelo, el ruido solo come el borde desde dentro)
    abajo = max(p[0] + 0.5 * d, suelo(p))
    return min(max(c, abajo), lo - max(0.05 * d, 1e-4))


def cobertura_maxima(p):
    """Fracción de la superficie con señal por encima del suelo: lo máximo que puede
    cubrir una máscara calibrada sin llegar a las zonas lisas."""
    piso = suelo(p)
    for k in range(101):
        if p[k] > piso:
            return 1.0 if k == 0 else 1.0 - (k - 0.5) / 100.0
    return 0.0


def clave_calibracion(mascara, vertices, caja, escala):
    """Texto que cambia si cambia algo que mueve la señal del generador."""
    g = mascara["generador"]
    parametro = mascara.get("radio", mascara.get("escala", 0.0))
    if mascara.get("suavizado", 0.0) > 0.0:   # mapa difuminado: otra señal
        g = "{}~{:.3f}".format(g, float(mascara["suavizado"]))
    return "{}{}|{:.3f}|{}|{}|{}".format(g, VERSION_SENAL.get(mascara["generador"], ""), float(parametro),
                                       int(vertices),
                                       ",".join("{:.1f}".format(v) for v in caja),
                                       ",".join("{:.3f}".format(v) for v in escala))
