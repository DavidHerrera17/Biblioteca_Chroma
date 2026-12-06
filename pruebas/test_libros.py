"""Libros: tipos, alta/actualización/borrado sincronizados, búsqueda, filtros y carga por lote."""
import pruebas  # noqa: F401  (primero: apunta todo a la base aislada de pruebas)
import bd
from pruebas.base import SINOPSIS, PruebaConBase, imagen_jpg, libro, persona


class TestPrepararLibro(PruebaConBase):
    def test_tipos_correctos(self):
        doc = libro()
        self.assertIsInstance(doc["anio"], int)
        self.assertIsInstance(doc["paginas"], int)
        self.assertIsInstance(doc["calificacion"], float)
        self.assertIs(doc["disponible"], True)

    def test_disponible_desde_texto(self):
        self.assertIs(libro(disponible="false")["disponible"], False)
        self.assertIs(libro(disponible="true")["disponible"], True)

    def test_errores_de_formato(self):
        for cambio in ({"anio": "dos mil"}, {"paginas": "muchas"}, {"calificacion": "6"},
                       {"calificacion": "abc"}, {"titulo": ""}, {"pasta": "cartón"}, {"anio": "5000"}):
            with self.subTest(cambio=cambio), self.assertRaises(ValueError):
                libro(**cambio)

    def test_opcionales_vacios_no_se_guardan(self):
        doc = libro(isbn="", editorial="", paginas="", calificacion="")
        for campo in ("isbn", "editorial", "paginas", "calificacion"):
            self.assertNotIn(campo, doc)

    def test_siguiente_id_pasa_de_99(self):
        bd.crear_libro(libro("libro99"), SINOPSIS["libro01"])
        self.assertEqual(bd.siguiente_id_libro(), "libro100")


class TestAltaLibro(PruebaConBase):
    def test_alta_escribe_en_ambas_bases(self):
        bd.crear_libro(libro("libro01"), SINOPSIS["libro01"])
        self.assertIsNotNone(bd.obtener_libro("libro01"))
        r = bd.coleccion_sinopsis.get(ids=["libro01"], include=["documents", "metadatas"])
        self.assertEqual(r["documents"][0], SINOPSIS["libro01"])
        self.assertEqual(r["metadatas"][0]["id"], "libro01")  # puente hacia MongoDB
        self.assertSincronizado()

    def test_sinopsis_no_se_guarda_en_mongo(self):
        bd.crear_libro(libro("libro01"), SINOPSIS["libro01"])
        self.assertNotIn("sinopsis", bd.obtener_libro("libro01"))

    def test_id_duplicado(self):
        bd.crear_libro(libro("libro01"), SINOPSIS["libro01"])
        with self.assertRaises(bd.ErrorNegocio):
            bd.crear_libro(libro("libro01", titulo="Otro"), SINOPSIS["libro02"])
        self.assertEqual(bd.obtener_libro("libro01")["titulo"], "El marciano")
        self.assertEqual(bd.obtener_sinopsis("libro01"), SINOPSIS["libro01"])

    def test_sin_sinopsis_no_se_guarda_nada(self):
        with self.assertRaises(ValueError):
            bd.crear_libro(libro("libro01"), "   ")
        self.assertEqual(bd.libros.count_documents({}), 0)
        self.assertSincronizado()

    def test_portada_se_guarda(self):
        portada = imagen_jpg((100, 150))
        bd.crear_libro(libro("libro01"), SINOPSIS["libro01"], portada)
        self.assertEqual(bytes(bd.obtener_portada("libro01")), portada)


class TestActualizarLibro(PruebaConBase):
    def setUp(self):
        super().setUp()
        bd.crear_libro(libro("libro01"), SINOPSIS["libro01"], imagen_jpg((100, 150)))

    def vector(self):
        return bd.coleccion_sinopsis.get(ids=["libro01"], include=["embeddings"])["embeddings"][0].tolist()

    def test_solo_metadatos_no_recalcula_vector(self):
        antes = self.vector()
        recalculo = bd.actualizar_libro(libro("libro01", titulo="El marciano (ed. 2)"), SINOPSIS["libro01"])
        self.assertFalse(recalculo)
        self.assertEqual(self.vector(), antes)
        self.assertEqual(bd.obtener_libro("libro01")["titulo"], "El marciano (ed. 2)")

    def test_cambio_de_sinopsis_recalcula_vector(self):
        antes = self.vector()
        nueva = "Una botánica sobrevive en una estación lunar abandonada."
        self.assertTrue(bd.actualizar_libro(libro("libro01"), nueva))
        self.assertNotEqual(self.vector(), antes)
        self.assertEqual(bd.obtener_sinopsis("libro01"), nueva)
        self.assertSincronizado()

    def test_portada_se_conserva_o_se_quita(self):
        original = bytes(bd.obtener_portada("libro01"))
        bd.actualizar_libro(libro("libro01"), SINOPSIS["libro01"])  # sin cambio
        self.assertEqual(bytes(bd.obtener_portada("libro01")), original)
        bd.actualizar_libro(libro("libro01"), SINOPSIS["libro01"], portada=None)
        self.assertIsNone(bd.obtener_portada("libro01"))

    def test_actualizar_no_libera_libro_prestado(self):
        bd.guardar_persona(persona("1"))
        bd.realizar_prestamo("1", ["libro01"])
        bd.actualizar_libro(libro("libro01", disponible=True), SINOPSIS["libro01"])
        self.assertFalse(self.disponible("libro01"))


class TestBorrarLibro(PruebaConBase):
    def setUp(self):
        super().setUp()
        self.crear_catalogo(3)

    def test_borrar_quita_de_ambas_bases(self):
        bd.borrar_libro("libro02")
        self.assertIsNone(bd.obtener_libro("libro02"))
        self.assertEqual(bd.obtener_sinopsis("libro02"), "")
        self.assertSincronizado()

    def test_no_se_borra_libro_prestado(self):
        bd.guardar_persona(persona("1"))
        bd.realizar_prestamo("1", ["libro02"])
        with self.assertRaises(bd.ErrorNegocio):
            bd.borrar_libro("libro02")
        self.assertIsNotNone(bd.obtener_libro("libro02"))
        self.assertSincronizado()

    def test_borrar_inexistente(self):
        with self.assertRaises(bd.ErrorNegocio):
            bd.borrar_libro("libro99")


class TestBusquedaYFiltros(PruebaConBase):
    def setUp(self):
        super().setUp()
        for i, (genero, anio) in enumerate([("ciencia ficcion", 2011), ("terror", 1986), ("misterio", 1934),
                                            ("fantasia", 1997), ("terror", 1897)], 1):
            id_libro = f"libro{i:02d}"
            bd.crear_libro(libro(id_libro, genero=genero, anio=str(anio)), SINOPSIS[id_libro])

    def test_busqueda_semantica(self):
        casos = {"payaso que asusta niños": "libro02", "detective en un tren": "libro03",
                 "colegio de magia": "libro04", "astronauta en Marte": "libro01", "criatura que bebe sangre humana": "libro05"}
        for consulta, esperado in casos.items():
            with self.subTest(consulta=consulta):
                self.assertEqual(bd.buscar_libro_semantico(consulta)[0]["_id"], esperado)

    def test_resultados_traen_ficha_de_mongo_ordenada(self):
        r = bd.buscar_libro_semantico("vampiro en Londres")
        self.assertEqual(len(r), 5)
        self.assertIn("autor", r[0])
        self.assertNotIn("portada", r[0])  # la imagen no viaja en listados
        similitudes = [x["similitud"] for x in r]
        self.assertEqual(similitudes, sorted(similitudes, reverse=True))

    def test_filtros(self):
        self.assertEqual({d["_id"] for d in bd.listar_libros(genero="terror")}, {"libro02", "libro05"})
        self.assertEqual({d["_id"] for d in bd.listar_libros(anio_min=1900, anio_max=2000)},
                         {"libro02", "libro03", "libro04"})
        bd.guardar_persona(persona("1"))
        bd.realizar_prestamo("1", ["libro03"])
        self.assertEqual([d["_id"] for d in bd.listar_libros(disponible=False)], ["libro03"])
        self.assertEqual(len(bd.listar_libros(disponible=True)), 4)
        self.assertEqual([d["_id"] for d in bd.listar_libros(genero="terror", anio_max=1900)], ["libro05"])

    def test_busqueda_semantica_solo_disponibles(self):
        bd.guardar_persona(persona("1"))
        bd.realizar_prestamo("1", ["libro02"])  # It (el payaso) queda prestado
        r = bd.buscar_disponibles_semantico("payaso que asusta niños")
        ids = [d["_id"] for d in r]
        self.assertNotIn("libro02", ids)
        self.assertEqual(len(ids), 4)
        self.assertTrue(all(d["disponible"] for d in r))
        self.assertEqual(len(bd.buscar_disponibles_semantico("magia", n=2)), 2)

    def test_catalogo_ordenado_por_numero(self):
        bd.crear_libro(libro("libro10"), SINOPSIS["libro01"])
        ids = [d["_id"] for d in bd.listar_libros()]
        self.assertEqual(ids, ["libro01", "libro02", "libro03", "libro04", "libro05", "libro10"])


class TestCargaLote(PruebaConBase):
    def fila(self, id_libro, **cambios):
        f = {"id": id_libro, "titulo": f"T {id_libro}", "autor": "A", "anio": "2000", "genero": "novela",
             "tema": "t", "disponible": "true", "sinopsis": SINOPSIS.get(id_libro, "Una historia cualquiera.")}
        f.update(cambios)
        return f

    def test_filas_validas_y_errores(self):
        filas = [self.fila("libro01"), self.fila("libro02", anio="abc"), self.fila("libro03", sinopsis=""),
                 self.fila("libro04", anio="-500"), self.fila("libro05")]
        cargados, errores = bd.cargar_lote(filas)
        self.assertEqual(cargados, 3)
        self.assertEqual(len(errores), 2)
        self.assertEqual(self.ids_mongo(), {"libro01", "libro04", "libro05"})
        self.assertSincronizado()

    def test_recargar_no_duplica(self):
        filas = [self.fila(f"libro0{i}") for i in range(1, 6)]
        bd.cargar_lote(filas)
        bd.cargar_lote(filas)
        self.assertEqual(bd.libros.count_documents({}), 5)
        self.assertEqual(bd.coleccion_sinopsis.count(), 5)

    def test_recargar_no_libera_libros_prestados(self):
        filas = [self.fila("libro01"), self.fila("libro02")]
        bd.cargar_lote(filas)
        bd.guardar_persona(persona("1"))
        bd.realizar_prestamo("1", ["libro01"])
        bd.cargar_lote(filas)  # el CSV dice disponible=true
        self.assertFalse(self.disponible("libro01"))
        self.assertTrue(self.disponible("libro02"))
