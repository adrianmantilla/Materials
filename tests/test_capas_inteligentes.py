import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from materials import capas as cp  # noqa: E402
from materials import capas_inteligentes as ci  # noqa: E402


def pila_bidon():
    p = cp.nueva_pila()
    cp.nueva_capa(p, "Acero", {"color_base": "#888888", "rugosidad": 0.4, "metal": 1.0})
    m = cp.nueva_mascara("bordes", cantidad=0.1, invertir=True)
    m["calibracion"] = {"clave": "x", "p": [i / 100.0 for i in range(101)], "pixeles": 10}
    cp.nueva_capa(p, "Pintura", {"color_base": "#9a2a1e", "rugosidad": 0.45, "metal": 0.0}, mascara=m)
    return cp.normalizar(p)


class PruebasVariacion(unittest.TestCase):
    def test_sin_variacion_no_se_guarda(self):
        p = pila_bidon()
        self.assertNotIn("variacion", p["capas"][0])
        p["capas"][0]["variacion"] = {"color": 0.0, "rugosidad": 0.0}
        self.assertNotIn("variacion", cp.normalizar(p)["capas"][0])

    def test_variacion_se_acota(self):
        p = pila_bidon()
        p["capas"][0]["variacion"] = {"color": 3, "rugosidad": -1, "escala": 0}
        v = cp.normalizar(p)["capas"][0]["variacion"]
        self.assertEqual(v, {"color": 1.0, "rugosidad": 0.0, "altura": 0.0, "escala": 0.01, "grunge": ""})
        c = cp.normalizar(p)["capas"][0]
        self.assertEqual(cp.variacion_de(c, "color_base"), 1.0)
        self.assertEqual(cp.variacion_de(c, "metal"), 0.0)

    def test_variacion_cambia_la_huella(self):
        p = pila_bidon()
        antes = cp.huella(p)
        p["capas"][0]["variacion"] = {"color": 0.2}
        self.assertNotEqual(cp.huella(p), antes)


class PruebasInteligentes(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_crear_quita_calibraciones(self):
        datos = ci.crear(pila_bidon(), "Bidón viejo", "Metal")
        self.assertNotIn("calibracion", datos["pila"]["capas"][1]["mascara"])
        self.assertEqual(datos["tipo"], ci.TIPO)

    def test_sin_nombre_o_vacio_falla(self):
        with self.assertRaises(cp.ErrorPila):
            ci.crear(pila_bidon(), "  ")
        with self.assertRaises(cp.ErrorPila):
            ci.crear(cp.nueva_pila(), "Vacío")
        with self.assertRaises(cp.ErrorPila):
            ci.validar({"tipo": "otra cosa"})

    def test_aplicar_sustituye_o_anade_encima(self):
        datos = ci.crear(pila_bidon(), "Bidón")
        nueva = ci.aplicar(datos)
        self.assertEqual([c["nombre"] for c in nueva["capas"]], ["Acero", "Pintura"])
        actual = cp.nueva_pila()
        cp.nueva_capa(actual, "Base", {"color_base": "#ffffff", "rugosidad": 0.5, "metal": 0.0})
        actual = cp.normalizar(actual)
        encima = ci.aplicar(datos, actual, encima=True)
        self.assertEqual([c["nombre"] for c in encima["capas"]], ["Base", "Acero", "Pintura"])
        ids = [c["id"] for c in encima["capas"]]
        self.assertEqual(len(set(ids)), 3)

    def test_guardar_listar_borrar(self):
        prefs = self.dir
        carpeta = ci.carpeta_usuario(prefs)
        ruta = ci.guardar(carpeta, ci.crear(pila_bidon(), "Mi bidón óxido", "Metal"))
        self.assertEqual(os.path.basename(ruta), "mi_bidon_oxido.json")
        with self.assertRaises(cp.ErrorPila):
            ci.guardar(carpeta, ci.crear(pila_bidon(), "Mi bidón óxido"))
        with open(ci.ruta_miniatura(ruta), "wb") as f:
            f.write(b"png")
        lista = ci.listar(prefs, incluidos="")
        self.assertEqual(len(lista), 1)
        self.assertTrue(lista[0]["propio"])
        self.assertEqual(lista[0]["miniatura"], ci.ruta_miniatura(ruta))
        self.assertEqual(ci.cargar(ruta)["nombre"], "Mi bidón óxido")
        ci.borrar(ruta)
        self.assertEqual(ci.listar(prefs, incluidos=""), [])
        self.assertFalse(os.path.exists(ci.ruta_miniatura(ruta)))

    def test_archivo_roto_no_rompe_la_lista(self):
        carpeta = ci.carpeta_usuario(self.dir)
        os.makedirs(carpeta)
        with open(os.path.join(carpeta, "roto.json"), "w") as f:
            f.write("{no es json")
        self.assertEqual(ci.listar(self.dir, incluidos=""), [])


class PruebasIncluidos(unittest.TestCase):
    def test_veinte_validos_y_portables(self):
        lista = ci.listar("", incluidos=ci.CARPETA_INCLUIDOS)
        self.assertGreaterEqual(len(lista), 20)
        self.assertTrue(all(not e["propio"] for e in lista))
        for e in lista:
            datos = ci.cargar(e["ruta"])
            for c in datos["pila"]["capas"]:
                m = c.get("mascara")
                # «altura» depende del origen del objeto: no vale para un material que se reutiliza
                self.assertFalse(m and m["generador"] == "altura", e["nombre"])
                self.assertFalse(m and "calibracion" in m, e["nombre"])
            self.assertTrue(datos["descripcion"], e["nombre"])

    def test_los_incluidos_estan_al_dia_con_el_generador(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "herramientas"))
        import generar_inteligentes as gen
        for nombre, categoria, descripcion, pila in gen.materiales():
            ruta = os.path.join(ci.CARPETA_INCLUIDOS, ci.nombre_archivo(nombre) + ".json")
            self.assertEqual(ci.cargar(ruta), ci.crear(pila, nombre, categoria, descripcion), nombre)


if __name__ == "__main__":
    unittest.main()
