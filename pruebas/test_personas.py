"""Personas: cifrado en la base, foto cifrada, aviso de privacidad, actualización y edad."""
import pruebas  # noqa: F401  (primero: apunta todo a la base aislada de pruebas)
import datetime

import bd
from pruebas.base import PruebaConBase, imagen_jpg, persona


class TestPersonas(PruebaConBase):
    def test_datos_personales_se_guardan_cifrados(self):
        bd.guardar_persona(persona("1"))
        crudo = bd.personas.find_one({"_id": "1"})
        for campo in ("nombre", "apellido_paterno", "fecha_nacimiento", "correo", "telefono",
                      "calle_numero", "colonia"):
            self.assertTrue(crudo[campo].startswith("gAAAAA"), campo)
        self.assertNotIn("Ana", str(crudo))
        self.assertNotIn("0551234567", str(crudo))

    def test_telefono_y_cp_conservan_ceros(self):
        bd.guardar_persona(persona("1"))
        p = bd.obtener_persona("1")
        self.assertEqual(p["telefono"], "0551234567")
        self.assertEqual(p["codigo_postal"], "07200")
        self.assertIsInstance(bd.personas.find_one({"_id": "1"})["codigo_postal"], str)

    def test_foto_cifrada(self):
        foto = imagen_jpg((80, 80))
        bd.guardar_persona(persona("1", foto=foto))
        crudo = bytes(bd.personas.find_one({"_id": "1"})["foto"])
        self.assertNotEqual(crudo, foto)
        self.assertFalse(crudo.startswith(b"\xff\xd8"))  # no es un JPEG legible
        self.assertEqual(bd.obtener_persona("1")["foto"], foto)

    def test_sin_aviso_no_se_guarda(self):
        with self.assertRaises(bd.ErrorNegocio):
            bd.guardar_persona(persona("1", acepta_aviso_privacidad=False))
        self.assertFalse(bd.existe_persona("1"))

    def test_actualizar_conserva_fecha_registro(self):
        bd.guardar_persona(persona("1"))
        registro = bd.personas.find_one({"_id": "1"})["fecha_registro"]
        bd.guardar_persona(persona("1", correo="nuevo@correo.com", foto=imagen_jpg((30, 30))))
        doc = bd.personas.find_one({"_id": "1"})
        self.assertEqual(doc["fecha_registro"], registro)
        self.assertEqual(bd.obtener_persona("1")["correo"], "nuevo@correo.com")
        self.assertEqual(bd.personas.count_documents({}), 1)

    def test_quitar_foto(self):
        bd.guardar_persona(persona("1", foto=imagen_jpg((30, 30))))
        bd.guardar_persona(persona("1", foto=None))
        self.assertNotIn("foto", bd.personas.find_one({"_id": "1"}))

    def test_listado_descifrado_y_ordenado(self):
        for i in (10, 2, 1):
            bd.guardar_persona(persona(str(i), nombre=f"Persona{i}"))
        lista = bd.listar_personas()
        self.assertEqual([p["_id"] for p in lista], ["1", "2", "10"])
        self.assertEqual(lista[0]["nombre"], "Persona1")

    def test_siguiente_id(self):
        bd.guardar_persona(persona("7"))
        self.assertEqual(bd.siguiente_id_persona(), "8")

    def test_edad_se_calcula(self):
        hoy = datetime.date.today()
        self.assertEqual(bd.calcular_edad(f"{hoy.year - 20}-01-01"), 20)
        self.assertEqual(bd.calcular_edad(f"{hoy.year - 20}-12-31"), 19 if (hoy.month, hoy.day) < (12, 31) else 20)
        self.assertIsNone(bd.calcular_edad("fecha-mala"))
