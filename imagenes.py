"""Manejo de imágenes (portadas de libros y fotografías de personas).

Las imágenes se guardan en MongoDB como BinData dentro del documento:
- Portada: en claro (no es dato personal).
- Foto de persona: cifrada con Fernet (ver security.py).

Antes de guardarlas se reducen y se convierten a JPEG, así ocupan ~20-80 KB y
el documento queda muy por debajo del límite de 16 MB de MongoDB.
"""
import io
from PIL import Image, ImageTk

import config

TIPOS_ARCHIVO = [("Imágenes", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"), ("Todos", "*.*")]


def preparar_imagen(ruta, tam_max):
    """Abre un archivo de imagen, lo reduce a tam_max y regresa bytes JPEG."""
    with Image.open(ruta) as img:
        img = img.convert("RGB")
        img.thumbnail(tam_max)
        salida = io.BytesIO()
        img.save(salida, format="JPEG", quality=config.CALIDAD_JPEG, optimize=True)
        return salida.getvalue()


def preparar_portada(ruta):
    return preparar_imagen(ruta, config.TAM_MAX_PORTADA)


def preparar_foto(ruta):
    return preparar_imagen(ruta, config.TAM_MAX_FOTO)


def a_photoimage(datos, tam):
    """bytes -> ImageTk.PhotoImage ajustada a `tam` para mostrar en tkinter.

    Importante: quien la use debe guardar una referencia (p. ej. label.image = img)
    o tkinter la borra de memoria y no se ve.
    """
    if not datos:
        return None
    try:
        img = Image.open(io.BytesIO(bytes(datos)))
        img.thumbnail(tam)
        return ImageTk.PhotoImage(img)
    except Exception:
        return None
