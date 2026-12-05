"""$jsonSchema e índices: la BASE rechaza documentos mal formados (sin pasar por la GUI)."""
import pruebas  # noqa: F401  (primero: apunta todo a la base aislada de pruebas)
import datetime

from pymongo.errors import WriteError

import bd
import security
from pruebas.base import PruebaConBase

LIBRO_OK = {"_id": "x1", "titulo": "T", "autor": "A", "anio": 2000, "genero": "terror",
            "tema": "t", "disponible": True}


def persona_ok(**cambios):
    cifra = security.encriptar_texto
    doc = {"_id": "p1", "nombre": cifra("Ana"), "apellido_paterno": cifra("López"),
           "fecha_nacimiento": cifra("2000-01-01"), "genero": "Mujer", "correo": cifra("a@b.com"),
           "telefono": cifra("5512345678"), "estado": "Puebla", "codigo_postal": "72000",
           "ocupacion": "Otro", "tipo_usuario": "Externo", "acepta_aviso_privacidad": True}
    doc.update(cambios)
    return doc


class TestEsquemaLibros(PruebaConBase):
    def test_documento_valido_se_acepta(self):
        bd.libros.insert_one(dict(LIBRO_OK))
        self.assertEqual(bd.libros.count_documents({}), 1)

    def rechaza(self, **cambios):
        doc = {**LIBRO_OK, **cambios}
        doc = {k: v for k, v in doc.items() if v is not None}
        with self.assertRaises(WriteError) as ctx:
            bd.libros.insert_one(doc)
        self.assertEqual(ctx.exception.code, 121)  # Document failed validation

    def test_anio_como_texto(self):
        self.rechaza(anio="2000")

    def test_paginas_como_texto(self):
        self.rechaza(paginas="384")

    def test_calificacion_fuera_de_rango(self):
        self.rechaza(calificacion=7.5)

    def test_disponible_como_texto(self):
        self.rechaza(disponible="True")

    def test_falta_titulo(self):
        self.rechaza(titulo=None)

    def test_pasta_no_permitida(self):
        self.rechaza(pasta="cartón")

    def test_isbn_con_letras(self):
        self.rechaza(isbn="ABC-123")

    def test_campo_desconocido(self):
        self.rechaza(precio=100)

    def test_anio_negativo_permitido(self):
        bd.libros.insert_one({**LIBRO_OK, "anio": -500})  # a.C. es válido


class TestEsquemaPersonas(PruebaConBase):
    def test_persona_cifrada_se_acepta(self):
        bd.personas.insert_one(persona_ok())

    def rechaza(self, **cambios):
        with self.assertRaises(WriteError):
            bd.personas.insert_one(persona_ok(**cambios))

    def test_nombre_en_claro(self):
        self.rechaza(nombre="Ana")  # la base obliga a que llegue cifrado

    def test_telefono_en_claro(self):
        self.rechaza(telefono="5512345678")

    def test_cp_de_4_digitos(self):
        self.rechaza(codigo_postal="7200")

    def test_cp_como_numero(self):
        self.rechaza(codigo_postal=72000)

    def test_estado_fuera_de_lista(self):
        self.rechaza(estado="Texas")

    def test_sin_aceptar_aviso(self):
        self.rechaza(acepta_aviso_privacidad=False)

    def test_tipo_usuario_invalido(self):
        self.rechaza(tipo_usuario="Administrador")


class TestEsquemaPrestamosEIndices(PruebaConBase):
    def test_prestamo_sin_fecha(self):
        with self.assertRaises(WriteError):
            bd.prestamos.insert_one({"persona_id": "1", "libro_id": "libro01", "activo": True})

    def test_prestamo_activo_como_texto(self):
        with self.assertRaises(WriteError):
            bd.prestamos.insert_one({"persona_id": "1", "libro_id": "libro01",
                                     "fecha_prestamo": datetime.datetime.now(), "activo": "si"})

    def test_indices_creados(self):
        self.assertTrue({"idx_genero_anio", "idx_disponible"} <= set(bd.libros.index_information()))
        self.assertTrue({"idx_persona_activo", "idx_libro_activo_unico"} <= set(bd.prestamos.index_information()))

    def test_validadores_activos(self):
        for col in ("libros", "personas", "prestamos"):
            info = bd.db.command("listCollections", filter={"name": col})["cursor"]["firstBatch"][0]
            self.assertIn("$jsonSchema", info["options"]["validator"])
            self.assertEqual(info["options"]["validationAction"], "error")
