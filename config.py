"""Configuración central del proyecto.

Los valores se pueden sobreescribir con variables de entorno para no tocar
el código (por ejemplo, si MongoDB corre en otro puerto).
"""
import os

# --- MongoDB ---------------------------------------------------------------
# directConnection=true: nos conectamos directo al único nodo del replica set
# que corre en Docker (ver README). Las transacciones funcionan igual.
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27018/?directConnection=true")
MONGO_DB = os.getenv("MONGO_DB", "biblioteca")

# --- Chroma ----------------------------------------------------------------
CHROMA_PATH = os.getenv("CHROMA_PATH", "./chroma_db")
CHROMA_COLECCION = "sinopsis_libros_e5"

# --- Modelo de embeddings --------------------------------------------------
# Visto en clase: hiiamsid/sentence_similarity_spanish_es (BERT en español).
# Elegido: intfloat/multilingual-e5-base -> 512 tokens, entrenado en ~100
# idiomas (incluido español) y diseñado para búsqueda (query vs. passage).
MODELO_EMBEDDINGS = os.getenv("MODELO_EMBEDDINGS", "intfloat/multilingual-e5-base")
RESULTADOS_BUSQUEDA = 5

# --- Cifrado ---------------------------------------------------------------
ARCHIVO_LLAVE = os.getenv("ARCHIVO_LLAVE", "llave_secreta.key")

# --- Imágenes --------------------------------------------------------------
# Las imágenes se reducen antes de guardarse para no acercarse al límite de
# 16 MB por documento de MongoDB.
TAM_MAX_PORTADA = (400, 600)
TAM_MAX_FOTO = (400, 400)
CALIDAD_JPEG = 85

# --- Listas cerradas (las usa la interfaz y el $jsonSchema) ----------------
# Sugerencias de género para la interfaz (se pueden escribir otros)
GENEROS_LIBRO = ["ciencia ficcion", "fantasia", "misterio", "terror", "no ficcion",
                 "clasico", "romance", "historica", "infantil", "poesia"]
PASTAS = ["blanda", "dura", "digital"]
IDIOMAS = ["es", "en", "fr", "pt", "de", "it"]

GENEROS_PERSONA = ["Hombre", "Mujer", "No binario", "Prefiero no decir"]
OCUPACIONES = ["Estudiante", "Docente", "Empleado", "Otro"]
TIPOS_USUARIO = ["Alumno", "Profesor", "Externo"]
ESTADOS_MEXICO = [
    "Aguascalientes", "Baja California", "Baja California Sur", "Campeche", "Chiapas",
    "Chihuahua", "Ciudad de México", "Coahuila", "Colima", "Durango", "Estado de México",
    "Guanajuato", "Guerrero", "Hidalgo", "Jalisco", "Michoacán", "Morelos", "Nayarit",
    "Nuevo León", "Oaxaca", "Puebla", "Querétaro", "Quintana Roo", "San Luis Potosí",
    "Sinaloa", "Sonora", "Tabasco", "Tamaulipas", "Tlaxcala", "Veracruz", "Yucatán", "Zacatecas",
]

LIMITE_PRESTAMOS = 3
