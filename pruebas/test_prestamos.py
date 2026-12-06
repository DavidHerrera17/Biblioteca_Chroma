"""Préstamos: transacciones, límite de 3, libros bloqueados, devoluciones y $lookup."""
import pruebas  # noqa: F401  (primero: apunta todo a la base aislada de pruebas)
import datetime

from pymongo.errors import DuplicateKeyError

import bd
from pruebas.base import PruebaConBase, persona


class TestPrestamos(PruebaConBase):
    def setUp(self):
        super().setUp()
        self.crear_catalogo(5)
        bd.guardar_persona(persona("1", nombre="Ana"))
        bd.guardar_persona(persona("2", nombre="Beto", apellido_paterno="Díaz"))

    def activos(self, id_persona=None):
        filtro = {"activo": True}
        if id_persona:
            filtro["persona_id"] = id_persona
        return bd.prestamos.count_documents(filtro)

    # ---------- registro ----------
    def test_prestamo_bloquea_libros(self):
        bd.realizar_prestamo("1", ["libro01", "libro02"])
        self.assertFalse(self.disponible("libro01"))
        self.assertFalse(self.disponible("libro02"))
        self.assertTrue(self.disponible("libro03"))
        self.assertEqual(self.activos("1"), 2)

    def test_limite_de_3_en_una_operacion(self):
        with self.assertRaises(bd.ErrorNegocio):
            bd.realizar_prestamo("1", ["libro01", "libro02", "libro03", "libro04"])
        self.assertEqual(self.activos(), 0)
        self.assertTrue(all(self.disponible(f"libro0{i}") for i in range(1, 5)))

    def test_limite_de_3_en_operaciones_separadas(self):
        bd.realizar_prestamo("1", ["libro01", "libro02"])
        bd.realizar_prestamo("1", ["libro03"])
        with self.assertRaises(bd.ErrorNegocio):
            bd.realizar_prestamo("1", ["libro04"])
        self.assertEqual(self.activos("1"), 3)
        self.assertTrue(self.disponible("libro04"))

    def test_exceder_limite_no_aplica_nada(self):
        bd.realizar_prestamo("1", ["libro01", "libro02"])
        with self.assertRaises(bd.ErrorNegocio):
            bd.realizar_prestamo("1", ["libro03", "libro04"])  # 2 + 2 = 4
        self.assertTrue(self.disponible("libro03"))
        self.assertTrue(self.disponible("libro04"))
        self.assertEqual(self.activos("1"), 2)

    def test_libro_prestado_no_se_presta_a_otro(self):
        bd.realizar_prestamo("1", ["libro01"])
        with self.assertRaises(bd.ErrorNegocio):
            bd.realizar_prestamo("2", ["libro01"])
        self.assertEqual(self.activos("2"), 0)

    def test_atomicidad_con_un_libro_bloqueado(self):
        bd.realizar_prestamo("1", ["libro02"])
        with self.assertRaises(bd.ErrorNegocio):
            bd.realizar_prestamo("2", ["libro03", "libro02"])  # libro03 libre, libro02 bloqueado
        # La transacción se deshizo: libro03 NO quedó marcado como prestado
        self.assertTrue(self.disponible("libro03"))
        self.assertEqual(self.activos("2"), 0)

    def test_persona_o_libro_inexistente(self):
        with self.assertRaises(bd.ErrorNegocio):
            bd.realizar_prestamo("99", ["libro01"])
        with self.assertRaises(bd.ErrorNegocio):
            bd.realizar_prestamo("1", ["libro01", "libro77"])
        self.assertTrue(self.disponible("libro01"))
        self.assertEqual(self.activos(), 0)

    def test_libro_repetido_en_la_solicitud(self):
        bd.realizar_prestamo("1", ["libro01", "libro01", " libro01 "])
        self.assertEqual(self.activos("1"), 1)

    def test_indice_unico_impide_doble_prestamo_fuera_de_la_app(self):
        bd.realizar_prestamo("1", ["libro01"])
        with self.assertRaises(DuplicateKeyError):
            bd.prestamos.insert_one({"persona_id": "2", "libro_id": "libro01",
                                     "fecha_prestamo": datetime.datetime.now(),
                                     "fecha_devolucion": None, "activo": True})

    # ---------- devolución ----------
    def test_devolucion_libera_y_guarda_historial(self):
        bd.realizar_prestamo("1", ["libro01", "libro02"])
        bd.devolver_libros("1", ["libro01"])
        self.assertTrue(self.disponible("libro01"))
        self.assertFalse(self.disponible("libro02"))
        cerrado = bd.prestamos.find_one({"persona_id": "1", "libro_id": "libro01"})
        self.assertFalse(cerrado["activo"])
        self.assertIsInstance(cerrado["fecha_devolucion"], datetime.datetime)

    def test_tras_devolver_se_puede_volver_a_prestar(self):
        bd.realizar_prestamo("1", ["libro01", "libro02", "libro03"])
        bd.devolver_libros("1", ["libro03"])
        bd.realizar_prestamo("1", ["libro04"])        # vuelve a tener lugar
        bd.realizar_prestamo("2", ["libro03"])        # el libro devuelto ya se presta a otro
        self.assertEqual(self.activos("1"), 3)
        self.assertEqual(self.activos("2"), 1)

    def test_devolver_libro_ajeno_no_aplica_nada(self):
        bd.realizar_prestamo("1", ["libro01"])
        bd.realizar_prestamo("2", ["libro02"])
        with self.assertRaises(bd.ErrorNegocio):
            bd.devolver_libros("1", ["libro01", "libro02"])  # libro02 es de la persona 2
        self.assertFalse(self.disponible("libro01"))       # se deshizo también libro01
        self.assertEqual(self.activos("1"), 1)

    # ---------- consultas ----------
    def test_personas_con_prestamos_lookup(self):
        bd.realizar_prestamo("1", ["libro01", "libro02"])
        bd.realizar_prestamo("2", ["libro03"])
        bd.devolver_libros("2", ["libro03"])
        r = bd.personas_con_prestamos()
        self.assertEqual([x["id"] for x in r], ["1"])   # la 2 ya devolvió todo
        self.assertEqual(r[0]["total"], 2)
        self.assertEqual(r[0]["nombre"], "Ana López")   # nombre descifrado
        self.assertEqual(r[0]["libros"], ["libro01 - Libro 1", "libro02 - Libro 2"])

    def test_libros_prestados_de_una_persona(self):
        bd.realizar_prestamo("1", ["libro02", "libro01"])
        r = bd.libros_prestados("1")
        self.assertEqual([x["id"] for x in r], ["libro01", "libro02"])
        self.assertEqual(r[0]["titulo"], "Libro 1")
        self.assertEqual(bd.libros_prestados("2"), [])

    def test_conteo_de_prestamos_activos_por_persona(self):
        bd.realizar_prestamo("1", ["libro01", "libro02"])
        bd.realizar_prestamo("2", ["libro03"])
        bd.devolver_libros("2", ["libro03"])
        self.assertEqual(bd.prestamos_activos_por_persona(), {"1": 2})
