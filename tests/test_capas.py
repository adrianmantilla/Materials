"""Pruebas sin Maya del modelo de la pestaña Capas.

    python3 -m unittest tests.test_capas
"""

import json
import os
import sys
import unittest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "scripts"))

from materials import capas as cp  # noqa: E402
from materials import capas_grunge as cg  # noqa: E402


def bidon():
    p = cp.nueva_pila()
    cp.nueva_capa(p, "Acero", {"color_base": "#8c8f94", "rugosidad": 0.35, "metal": 1.0})
    cp.nueva_capa(p, "Pintura", {"color_base": "#b0201a", "rugosidad": 0.45, "metal": 0.0},
                  mascara=cp.nueva_mascara("bordes", invertir=True))
    cp.nueva_capa(p, "Óxido", {"color_base": "#5a2410", "rugosidad": 0.85, "metal": 0.0},
                  mascara=cp.nueva_mascara("huecos"))
    cp.nueva_capa(p, "Polvo", {"color_base": "#9c907a", "rugosidad": 0.95, "metal": 0.0},
                  mascara=cp.nueva_mascara("direccion", eje="+Y"), canales=["color_base", "rugosidad"])
    return p


class PruebasPila(unittest.TestCase):

    def test_crear_y_ids(self):
        p = bidon()
        self.assertEqual([c["id"] for c in p["capas"]], ["c1", "c2", "c3", "c4"])
        self.assertEqual(p["formato"], cp.FORMATO)

    def test_json_ida_y_vuelta(self):
        p = bidon()
        q = cp.desde_json(cp.a_json(p))
        self.assertEqual(cp.normalizar(p), q)
        json.loads(cp.a_json(p))  # JSON válido

    def test_json_vacio_o_roto(self):
        self.assertEqual(cp.desde_json(""), cp.nueva_pila())
        with self.assertRaises(cp.ErrorPila):
            cp.desde_json("{no es json")

    def test_formato_mas_nuevo_falla(self):
        with self.assertRaises(cp.ErrorPila):
            cp.normalizar({"formato": cp.FORMATO + 1, "capas": []})

    def test_migrar_formato_0(self):
        vieja = {"capas": [{"nombre": "Acero", "color": "#808890", "rugosidad": 0.3, "metal": 1.0}]}
        p = cp.normalizar(vieja)
        self.assertEqual(p["formato"], cp.FORMATO)
        self.assertEqual(p["capas"][0]["valores"], {"color_base": "#808890", "rugosidad": 0.3, "metal": 1.0,
                                                    "altura": 0.5})
        self.assertEqual(p["capas"][0]["id"], "c1")

    def test_normalizar_valores(self):
        p = cp.normalizar({"formato": 1, "capas": [
            {"id": "x", "valores": {"color_base": "rojo", "rugosidad": 7, "metal": -1}, "opacidad": 3,
             "canales": ["metal", "inventado"]},
            {"id": "x"}]})
        a, b = p["capas"]
        self.assertEqual(a["valores"]["color_base"], cp.CANALES["color_base"][2])
        self.assertEqual(a["valores"]["rugosidad"], 1.0)
        self.assertEqual(a["valores"]["metal"], 0.0)
        self.assertEqual(a["opacidad"], 1.0)
        self.assertEqual(a["canales"], ["metal"])
        self.assertNotEqual(a["id"], b["id"])  # ids repetidos se arreglan

    def test_mascara_desconocida(self):
        with self.assertRaises(cp.ErrorPila):
            cp.nueva_mascara("inventada")

    def test_mascara_normalizada(self):
        m = cp.nueva_mascara("direccion", eje="arriba", cantidad=4, nivel=[0.8, 0.2])
        self.assertEqual(m["eje"], "+Y")
        self.assertEqual(m["cantidad"], 1.0)
        self.assertEqual(m["nivel"], [0.2, 0.8])
        alt = cp.nueva_mascara("altura", desde=5, hasta=5)
        self.assertGreater(alt["hasta"], alt["desde"])

    def test_mover_y_quitar(self):
        p = bidon()
        cp.mover(p, "c4", 0)
        self.assertEqual([c["id"] for c in p["capas"]], ["c4", "c1", "c2", "c3"])
        cp.mover(p, "c4", 99)
        self.assertEqual(p["capas"][-1]["id"], "c4")
        cp.quitar(p, "c2")
        self.assertEqual([c["id"] for c in p["capas"]], ["c1", "c3", "c4"])
        self.assertEqual(cp.nueva_capa(p, "Nueva", {})["id"], "c2")  # reutiliza el hueco

    def test_plan_canal(self):
        p = bidon()
        self.assertEqual([c["nombre"] for c, _ in cp.plan_canal(p, "metal")], ["Acero", "Pintura", "Óxido"])
        self.assertEqual(len(cp.plan_canal(p, "color_base")), 4)
        p["capas"][1]["visible"] = False
        self.assertEqual([c["nombre"] for c, _ in cp.plan_canal(p, "color_base")], ["Acero", "Óxido", "Polvo"])
        with self.assertRaises(cp.ErrorPila):
            cp.plan_canal(p, "inventado")

    def test_valores_de_receta(self):
        v = cp.valores_de_receta({"color": "#ff0000", "rugosidad": 0.2, "metal": 1})
        self.assertEqual(v, {"color_base": "#ff0000", "rugosidad": 0.2, "metal": 1.0, "altura": 0.5})

    def test_valor_lineal(self):
        r, g, b = cp.valor_lineal("color_base", "#ffffff")
        self.assertAlmostEqual(r, 1.0, places=3)
        self.assertEqual(cp.valor_lineal("rugosidad", 0.4), 0.4)


class PruebasCadena(unittest.TestCase):

    def test_encadenar(self):
        self.assertEqual(cp.encadenar(0), [[]])
        self.assertEqual(cp.encadenar(3), [[0, 1, 2]])
        self.assertEqual(cp.encadenar(7), [list(range(7))])
        self.assertEqual(cp.encadenar(8), [list(range(7)), [7]])
        for n in range(1, 40):
            trozos = cp.encadenar(n)
            self.assertEqual(sum(trozos, []), list(range(n)))
            self.assertTrue(all(len(t) <= cp.CAPAS_POR_NODO for t in trozos))


class PruebasUmbrales(unittest.TestCase):

    def mascara(self, senal, cantidad, dureza):
        lo, hi = cp.umbrales(cantidad, dureza)
        return min(1.0, max(0.0, (senal - lo) / (hi - lo)))

    def test_extremos(self):
        for dureza in (0.0, 0.5, 1.0):
            for s in (0.0, 0.3, 1.0):
                self.assertEqual(self.mascara(s, 0.0, dureza), 0.0)   # cantidad 0: nada
                self.assertEqual(self.mascara(s, 1.0, dureza), 1.0)   # cantidad 1: todo

    def test_mas_cantidad_mas_superficie(self):
        anterior = -1
        for c in (0.1, 0.3, 0.5, 0.7, 0.9):
            cubierto = sum(self.mascara(s / 100.0, c, 0.5) for s in range(101))
            self.assertGreater(cubierto, anterior)
            anterior = cubierto

    def test_dureza_estrecha_la_rampa(self):
        a = cp.umbrales(0.5, 0.0)
        b = cp.umbrales(0.5, 1.0)
        self.assertGreater(a[1] - a[0], b[1] - b[0])
        self.assertGreater(b[1], b[0])


class PruebasHuella(unittest.TestCase):

    def test_huella(self):
        p = cp.nueva_pila()
        cp.nueva_capa(p, "A", {"color_base": "#ff0000", "rugosidad": 0.5, "metal": 0.0})
        cp.nueva_capa(p, "B", {"color_base": "#00ff00", "rugosidad": 0.5, "metal": 0.0},
                      mascara=cp.nueva_mascara("bordes"))
        h = cp.huella(p)
        self.assertEqual(len(h), 12)
        p["capas"][1]["mascara"]["calibracion"] = {"clave": "k", "p": cp.percentiles([0.1, 0.5]), "pixeles": 2}
        self.assertEqual(cp.huella(p), h)            # medir no cambia lo que se ve
        self.assertIn("calibracion", cp.normalizar(p)["capas"][1]["mascara"])   # y no se toca la pila
        p["capas"][1]["opacidad"] = 0.5
        self.assertNotEqual(cp.huella(p), h)


class PruebasCalibracion(unittest.TestCase):

    def test_percentiles(self):
        p = cp.percentiles([i / 100.0 for i in range(101)])
        self.assertEqual(len(p), 101)
        self.assertAlmostEqual(p[0], 0.0)
        self.assertAlmostEqual(p[50], 0.5)
        self.assertAlmostEqual(p[100], 1.0)
        self.assertEqual(cp.percentiles([]), [0.0] * 101)

    def cubierto(self, valores, cantidad, dureza=1.0):
        p = cp.percentiles(valores)
        lo, hi = cp.umbrales_calibrados(cantidad, dureza, p)
        return sum(min(1.0, max(0.0, (v - lo) / (hi - lo))) for v in valores) / len(valores)

    def test_cantidad_es_fraccion_de_superficie(self):
        # señal pequeña y concentrada, como la AO del bidón (casi todo 0, algo hasta 0,15)
        valores = [0.0] * 700 + [0.15 * i / 300.0 for i in range(300)]
        for c in (0.05, 0.1, 0.2, 0.3):
            self.assertAlmostEqual(self.cubierto(valores, c), c, delta=0.03)
        self.assertEqual(self.cubierto(valores, 0.0), 0.0)
        self.assertEqual(self.cubierto(valores, 1.0), 1.0)

    def test_mas_cantidad_que_senal_no_toca_el_suelo(self):
        # bidón casi liso: 5 % de bordes con curvatura, el resto 0; se piden 14 %
        valores = [0.0] * 950 + [0.05 + 0.3 * i / 50.0 for i in range(50)]
        p = cp.percentiles(valores)
        lo, hi = cp.umbrales_calibrados(0.14, 0.6, p)
        self.assertGreater(lo, 0.0)                     # las caras lisas (0) quedan fuera
        self.assertAlmostEqual(self.cubierto(valores, 0.14, 0.6), 0.05, delta=0.01)
        cerca = cp.cerca_del_borde(0.14, p, lo)
        self.assertGreater(cerca, 0.0)                  # y no reciben ruido de borde
        self.assertLess(cerca, lo)
        self.assertAlmostEqual(cp.cobertura_maxima(p), 0.05, delta=0.01)
        self.assertGreater(cp.cobertura_maxima(cp.percentiles([i / 100.0 for i in range(1, 101)])), 0.99)

    def test_bordes_del_bidon_dejan_limpio_el_cuerpo(self):
        # percentiles reales del bidón (17-dic): calibración a 8 bits, 87 % en 0. En el render
        # las facetas del cuerpo dan una curvatura débil (0,002-0,009) que no debe pintarse
        p = [0.0] * 87 + [0.00784, 0.01569, 0.03529, 0.04706, 0.06667, 0.10588, 0.18039,
                          0.2549, 0.3098, 0.3451, 0.4549, 0.50588, 0.55294, 0.98039]
        lo, hi = cp.umbrales_calibrados(0.14, 0.6, p)
        cerca = cp.cerca_del_borde(0.14, p, lo)
        self.assertGreater(cerca, 0.009)        # ni máscara ni ruido en el cuerpo
        self.assertGreater(lo, cerca)
        self.assertGreater(lo, 0.02)            # ni las líneas de faceta (vetas en vivo)
        self.assertLess(lo, 0.0353)             # los bordes de verdad siguen dentro
        self.assertAlmostEqual(cp.cobertura_maxima(p), 0.115, delta=0.006)

    def test_senal_repartida_sin_suelo(self):
        p = cp.percentiles([i / 100.0 for i in range(1, 101)])
        self.assertLess(cp.suelo(p), 0.012)

    def test_cerca_del_borde_con_senal_repartida(self):
        valores = [i / 1000.0 for i in range(1001)]
        p = cp.percentiles(valores)
        lo, hi = cp.umbrales_calibrados(0.5, 0.5, p)
        cerca = cp.cerca_del_borde(0.5, p, lo)
        self.assertAlmostEqual(cerca, 0.42, delta=0.01)   # franja del 8 % bajo el corte
        self.assertLess(cerca, lo)

    def test_senal_plana_no_revienta(self):
        valores = [0.2] * 500
        lo, hi = cp.umbrales_calibrados(0.3, 0.5, cp.percentiles(valores))
        self.assertGreater(hi, lo)

    def test_calibracion_se_conserva_y_valida(self):
        m = cp.nueva_mascara("huecos", calibracion={"clave": "k", "p": cp.percentiles([0.1, 0.2]), "pixeles": 2})
        self.assertEqual(m["calibracion"]["clave"], "k")
        self.assertIsNotNone(cp.percentiles_validos(m))
        mal = cp.nueva_mascara("huecos", calibracion={"clave": "k", "p": [3, 2, 1]})
        self.assertNotIn("calibracion", mal)
        d = cp.nueva_mascara("direccion", calibracion={"clave": "k", "p": cp.percentiles([0.1])})
        self.assertNotIn("calibracion", d)   # dirección no se calibra

    def test_clave(self):
        m = cp.nueva_mascara("bordes", radio=2.5)
        a = cp.clave_calibracion(m, 100, [0, 0, 0, 1, 1, 1], [1, 1, 1])
        self.assertNotEqual(a, cp.clave_calibracion(dict(m, radio=3.0), 100, [0, 0, 0, 1, 1, 1], [1, 1, 1]))
        self.assertNotEqual(a, cp.clave_calibracion(m, 101, [0, 0, 0, 1, 1, 1], [1, 1, 1]))



class PruebasRelieve(unittest.TestCase):
    def pila(self, altura_pintura=0.5):
        p = cp.nueva_pila()
        cp.nueva_capa(p, "Acero", {"color_base": "#888888", "rugosidad": 0.4, "metal": 1.0, "altura": 0.5})
        cp.nueva_capa(p, "Pintura", {"color_base": "#9a2a1e", "rugosidad": 0.45, "metal": 0.0,
                                     "altura": altura_pintura}, mascara=cp.nueva_mascara("bordes", invertir=True))
        return cp.normalizar(p)

    def test_sin_cambios_de_altura_no_hay_bump(self):
        self.assertFalse(cp.tiene_relieve(self.pila()))

    def test_capa_mas_alta_da_relieve(self):
        p = self.pila(0.6)
        self.assertTrue(cp.tiene_relieve(p))
        p["relieve"] = 0.0
        self.assertFalse(cp.tiene_relieve(cp.normalizar(p)))

    def test_variacion_de_altura_da_relieve(self):
        p = self.pila()
        p["capas"][0]["variacion"] = {"altura": 0.3}
        self.assertTrue(cp.tiene_relieve(cp.normalizar(p)))

    def test_capa_sin_canal_altura_no_cuenta(self):
        p = self.pila(0.8)
        p["capas"][1]["canales"] = ["color_base", "rugosidad", "metal"]
        self.assertFalse(cp.tiene_relieve(cp.normalizar(p)))

    def test_pilas_viejas_sin_altura(self):
        vieja = {"formato": 1, "capas": [{"nombre": "A", "canales": ["color_base", "rugosidad", "metal"],
                                          "valores": {"color_base": "#808080", "rugosidad": 0.5, "metal": 0}}]}
        p = cp.normalizar(vieja)
        self.assertNotIn("altura", p["capas"][0]["canales"])
        self.assertEqual(p["relieve"], cp.RELIEVE_DEFECTO)
        self.assertFalse(cp.tiene_relieve(p))

if __name__ == "__main__":
    unittest.main()


class PruebasGrunge(unittest.TestCase):
    def test_biblioteca_completa(self):
        ids = cg.ids()
        self.assertGreaterEqual(len(ids), 10)
        for clave in ids:
            self.assertTrue(os.path.exists(cg.ruta(clave)), clave)
            p = cg.percentiles(clave)
            self.assertEqual(len(p), 101)
            self.assertTrue(all(a <= b for a, b in zip(p, p[1:])), clave)
            self.assertGreater(cg.cm(clave), 0)

    def test_mascara_textura_usa_percentiles_de_la_textura(self):
        m = cp.nueva_mascara("textura", grunge="saltados", cantidad=0.1)
        self.assertEqual(m["grunge"], "saltados")
        self.assertEqual(cp.percentiles_validos(m), cg.percentiles("saltados"))
        self.assertNotIn("textura", cp.CALIBRABLES)
        lo, hi = cp.umbrales_calibrados(m["cantidad"], m["dureza"], cp.percentiles_validos(m))
        self.assertLess(lo, hi)

    def test_grunge_desconocido(self):
        m = cp.nueva_mascara("textura", grunge="no_existe")
        self.assertIn(m["grunge"], cg.ids())
        m = cp.nueva_mascara("bordes", grunge_borde="no_existe")
        self.assertEqual(m["grunge_borde"], "")
        m = cp.nueva_mascara("bordes", grunge_borde="aranazos_finos")
        self.assertEqual(m["grunge_borde"], "aranazos_finos")

    def test_variacion_con_grunge(self):
        v = cp.normalizar_variacion({"rugosidad": 0.3, "grunge": "aranazos_finos"})
        self.assertEqual(v["grunge"], "aranazos_finos")
        self.assertEqual(cp.normalizar_variacion({"grunge": "nada"}), None)
        self.assertIsNotNone(cp.normalizar_variacion({"grunge": "poros"}))

    def test_huella_no_cambia_con_claves_vacias(self):
        p = bidon()
        antes = cp.huella(p)
        n = cp.normalizar(p)
        for c in n["capas"]:
            if c.get("mascara"):
                c["mascara"].pop("grunge_borde")
        self.assertEqual(cp.huella(n), antes)
        n["capas"][1]["mascara"]["grunge_borde"] = "saltados"
        self.assertNotEqual(cp.huella(n), antes)


class PruebasSegunOtraCapa(unittest.TestCase):
    def test_nucleo_encoge(self):
        m = cp.nueva_mascara("textura", grunge="saltados", cantidad=0.06)
        n = cp.mascara_ampliada(m, 0.03, encoger=True)
        self.assertAlmostEqual(n["cantidad"], 0.03)
        self.assertNotIn("ampliada", n)   # el núcleo conserva el piso de la textura
        self.assertIn("nucleo", cp.MODOS_CAPA)
        c = cp.normalizar_mascara(cp.nueva_mascara("capa", capa="x", modo="nucleo"))
        self.assertEqual(c["modo"], "nucleo")

    def test_referencias(self):
        p = bidon()
        ref = p["capas"][1]["id"]
        c = cp.nueva_capa(p, "Mugre en el borde", {"color_base": "#302820"},
                          mascara=cp.nueva_mascara("capa", capa=ref, modo="alrededor", ancho=0.05))
        n = cp.normalizar(p)
        self.assertEqual(n["capas"][-1]["mascara"]["capa"], ref)
        # sin máscara propia, ella misma o una «capa» no valen
        self.assertNotIn(n["capas"][0]["id"], [o["id"] for o in cp.capas_referenciables(n, c)])
        self.assertNotIn(c["id"], [o["id"] for o in cp.capas_referenciables(n, c)])
        otra = cp.nueva_capa(n, "Cadena", {"color_base": "#000000"},
                             mascara=cp.nueva_mascara("capa", capa=c["id"]))
        self.assertEqual(cp.normalizar(n)["capas"][-1]["mascara"]["capa"], "")
        self.assertIsNotNone(otra)
        # borrar la capa de referencia deja la máscara sin capa
        cp.quitar(n, ref)
        self.assertEqual(cp.normalizar(n)["capas"][-2]["mascara"]["capa"], "")

    def test_mascara_ampliada(self):
        m = cp.nueva_mascara("bordes", cantidad=0.2)
        self.assertAlmostEqual(cp.mascara_ampliada(m, 0.05)["cantidad"], 0.25)
        m = cp.nueva_mascara("bordes", cantidad=0.2, invertir=True)
        self.assertAlmostEqual(cp.mascara_ampliada(m, 0.05)["cantidad"], 0.15)
        m = cp.nueva_mascara("altura", desde=0.0, hasta=10.0)
        a = cp.mascara_ampliada(m, 0.05)
        self.assertAlmostEqual(a["hasta"] - a["desde"], 10.0)
        self.assertGreater(a["hasta"], 10.0)

    def test_aplicar_encima_conserva_referencias(self):
        from materials import capas_inteligentes as ci
        p = bidon()
        ref = p["capas"][1]["id"]
        cp.nueva_capa(p, "Óxido alrededor", {"color_base": "#5a3a28"},
                      mascara=cp.nueva_mascara("capa", capa=ref))
        inteligente = ci.crear(p, "Prueba", "Pruebas")
        resultado = ci.aplicar(inteligente, bidon(), encima=True)
        nuevas = resultado["capas"][4:]
        self.assertEqual(nuevas[-1]["mascara"]["capa"], nuevas[1]["id"])
        self.assertEqual(len({c["id"] for c in resultado["capas"]}), len(resultado["capas"]))


class PruebasMapasMalla(unittest.TestCase):
    def test_suavizado(self):
        m = cp.nueva_mascara("bordes", suavizado=3.0)
        self.assertEqual(m["suavizado"], 3.0)
        self.assertEqual(cp.nueva_mascara("bordes", suavizado=-1)["suavizado"], 0.0)
        self.assertNotIn("suavizado", cp.nueva_mascara("ruido"))

    def test_la_calibracion_cambia_con_el_suavizado(self):
        vivo = cp.nueva_mascara("huecos")
        mapa = cp.nueva_mascara("huecos", suavizado=2.0)
        a = cp.clave_calibracion(vivo, 100, (0, 0, 0, 1, 1, 1), (1, 1, 1))
        b = cp.clave_calibracion(mapa, 100, (0, 0, 0, 1, 1, 1), (1, 1, 1))
        self.assertNotEqual(a, b)
        self.assertTrue(a.startswith("huecos2|"))   # la clave de siempre: no invalida escenas viejas

    def test_huella_sin_suavizado_igual(self):
        p = bidon()
        antes = cp.huella(p)
        p["capas"][1]["mascara"]["suavizado"] = 2.0
        self.assertNotEqual(cp.huella(p), antes)
        p["capas"][1]["mascara"]["suavizado"] = 0.0
        self.assertEqual(cp.huella(p), antes)


class PruebasPisoTextura(unittest.TestCase):
    def test_textura_corta_por_encima_del_halo(self):
        p = cg.percentiles("saltados")
        lo, _ = cp.umbrales_calibrados(0.5, 0.7, p, piso=cp.piso_textura(p))
        self.assertGreaterEqual(lo, 0.33 * p[99] - 1e-9)
        lo_normal, _ = cp.umbrales_calibrados(0.5, 0.7, p)
        self.assertLess(lo_normal, lo)

    def test_ampliada_marca(self):
        m = cp.nueva_mascara("textura", grunge="saltados", cantidad=0.05)
        self.assertTrue(cp.mascara_ampliada(m, 0.02)["ampliada"])
        self.assertNotIn("ampliada", m)


class PruebasGrungeConDireccion(unittest.TestCase):
    def test_no_se_giran_las_que_tienen_direccion(self):
        for clave in ("chorretones", "aranazos_direccionales", "veta_madera"):
            self.assertFalse(cg.girar(clave), clave)
        self.assertTrue(cg.girar("saltados"))
        self.assertTrue(cg.existe("piel") and cg.existe("veta_madera"))
