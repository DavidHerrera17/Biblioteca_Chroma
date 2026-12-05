"""Utilidades compartidas por las pruebas."""
import io
import unittest

from PIL import Image

import bd


def imagen_jpg(tam=(800, 1200), color="navy", formato="JPEG"):
    buf = io.BytesIO()
    modo = "RGBA" if formato == "PNG" else "RGB"
    Image.new(modo, tam, color).save(buf, formato)
    return buf.getvalue()


def libro(id_libro="libro01", **cambios):
    datos = {"titulo": "El marciano", "autor": "Andy Weir", "anio": "2011", "genero": "ciencia ficcion",
             "tema": "marte", "isbn": "978-84-666-5550-3", "editorial": "Nova", "idioma": "es",
             "pasta": "blanda", "paginas": "416", "calificacion": "4.4", "disponible": True}
    datos.update(cambios)
    return bd.preparar_libro(id_libro, datos)


SINOPSIS = {
    "libro01": "Un astronauta queda abandonado en Marte tras una tormenta y debe cultivar papas y fabricar agua para sobrevivir.",
    "libro02": "Un payaso aterroriza a un grupo de niños en un pueblo de Maine y regresa veintisiete años después.",
    "libro03": "Un detective belga resuelve un asesinato a bordo de un tren de lujo atrapado por la nieve.",
    "libro04": "Un niño huérfano descubre que es mago y estudia en un colegio de magia y hechicería.",
    "libro05": "Un vampiro viaja desde Transilvania hasta Londres en busca de sangre nueva.",
}


def persona(id_persona="1", **cambios):
    datos = {"_id": id_persona, "nombre": "Ana", "apellido_paterno": "López", "apellido_materno": "",
             "fecha_nacimiento": "2003-05-10", "genero": "Mujer", "correo": "ana@correo.com",
             "telefono": "0551234567", "calle_numero": "Av. Reforma 1", "colonia": "Centro",
             "ciudad": "Puebla", "estado": "Puebla", "codigo_postal": "07200", "ocupacion": "Estudiante",
             "tipo_usuario": "Alumno", "acepta_aviso_privacidad": True, "foto": None}
    datos.update(cambios)
    return datos


class PruebaConBase(unittest.TestCase):
    """Cada prueba empieza con la base de pruebas vacía (esquemas e índices aplicados)."""

    @classmethod
    def setUpClass(cls):
        # Protección: jamás correr las pruebas contra la base real
        if bd.db.name != "biblioteca_pruebas" or "chroma_db" in bd.config.CHROMA_PATH:
            raise RuntimeError("Las pruebas solo corren sobre la base aislada 'biblioteca_pruebas'.")
        bd.inicializar()

    def setUp(self):
        for col in (bd.libros, bd.personas, bd.prestamos):
            col.delete_many({})
        ids = bd.coleccion_sinopsis.get(include=[])["ids"]
        if ids:
            bd.coleccion_sinopsis.delete(ids=ids)

    def crear_catalogo(self, n=5):
        for i in range(1, n + 1):
            id_libro = f"libro{i:02d}"
            bd.crear_libro(libro(id_libro, titulo=f"Libro {i}"), SINOPSIS[id_libro])

    def ids_chroma(self):
        return set(bd.coleccion_sinopsis.get(include=[])["ids"])

    def ids_mongo(self):
        return {d["_id"] for d in bd.libros.find({}, {"_id": 1})}

    def assertSincronizado(self):
        """MongoDB y Chroma deben tener exactamente los mismos ids."""
        self.assertEqual(self.ids_mongo(), self.ids_chroma())

    def disponible(self, id_libro):
        return bd.obtener_libro(id_libro, con_portada=False)["disponible"]
