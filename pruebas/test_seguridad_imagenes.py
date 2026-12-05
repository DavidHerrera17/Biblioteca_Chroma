"""Módulos security.py (cifrado) e imagenes.py."""
import pruebas  # noqa: F401  (primero: apunta todo a la base aislada de pruebas)
import io
import unittest

from PIL import Image

import config
import imagenes
import security
from pruebas.base import imagen_jpg, persona


class TestCifrado(unittest.TestCase):
    def test_texto_ida_y_vuelta(self):
        cifrado = security.encriptar_texto("Ana López")
        self.assertNotIn("Ana", cifrado)
        self.assertTrue(cifrado.startswith("gAAAAA"))
        self.assertEqual(security.desencriptar_texto(cifrado), "Ana López")

    def test_mismo_texto_cifra_distinto(self):
        # IV aleatorio: no se puede saber si dos personas tienen el mismo nombre
        self.assertNotEqual(security.encriptar_texto("Ana"), security.encriptar_texto("Ana"))

    def test_token_alterado_se_detecta(self):
        cifrado = security.encriptar_texto("5512345678")
        alterado = cifrado[:-6] + ("A" if cifrado[-6] != "A" else "B") + cifrado[-5:]
        self.assertEqual(security.desencriptar_texto(alterado), "[Error de desencriptación]")

    def test_bytes_ida_y_vuelta(self):
        foto = imagen_jpg((50, 50))
        cifrada = security.encriptar_bytes(foto)
        self.assertNotEqual(cifrada[:2], b"\xff\xd8")  # ya no parece un JPEG
        self.assertEqual(security.desencriptar_bytes(cifrada), foto)

    def test_cifrar_persona(self):
        doc = security.cifrar_persona(persona(foto=imagen_jpg((40, 40))))
        for campo in ["nombre", "apellido_paterno", "fecha_nacimiento", "correo", "telefono",
                      "calle_numero", "colonia"]:
            self.assertTrue(doc[campo].startswith("gAAAAA"), campo)
        self.assertNotIn("apellido_materno", doc)          # opcional vacío no se guarda
        self.assertEqual(doc["codigo_postal"], "07200")     # dato no sensible queda en claro
        self.assertEqual(doc["estado"], "Puebla")
        claro = security.descifrar_persona(doc)
        self.assertEqual(claro["telefono"], "0551234567")   # el cero a la izquierda se conserva
        self.assertEqual(claro["nombre"], "Ana")


class TestImagenes(unittest.TestCase):
    def tam(self, datos):
        with Image.open(io.BytesIO(datos)) as img:
            return img.format, img.size

    def test_portada_se_reduce_a_jpeg(self):
        formato, (ancho, alto) = self.tam(imagenes.preparar_portada(io.BytesIO(imagen_jpg((2000, 3000)))))
        self.assertEqual(formato, "JPEG")
        self.assertLessEqual(ancho, config.TAM_MAX_PORTADA[0])
        self.assertLessEqual(alto, config.TAM_MAX_PORTADA[1])

    def test_foto_png_con_transparencia(self):
        formato, (ancho, alto) = self.tam(imagenes.preparar_foto(io.BytesIO(imagen_jpg((900, 900), formato="PNG"))))
        self.assertEqual(formato, "JPEG")
        self.assertLessEqual(max(ancho, alto), 400)

    def test_imagen_pesa_poco(self):
        datos = imagenes.preparar_portada(io.BytesIO(imagen_jpg((3000, 4500))))
        self.assertLess(len(datos), 200 * 1024)  # muy lejos del límite de 16 MB


if __name__ == "__main__":
    unittest.main()
