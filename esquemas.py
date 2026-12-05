"""Validación de esquema ($jsonSchema) e índices de MongoDB.

El validador vive DENTRO de la base: aunque alguien inserte desde mongosh,
Compass u otro programa, un documento mal formado es rechazado con
"Document failed validation". La interfaz valida también, pero ya no es la
única barrera.
"""
from pymongo import ASCENDING
from pymongo.errors import CollectionInvalid

import config

# Todo token Fernet empieza con "gAAAAA" (byte de versión 0x80 + timestamp).
# Exigir este patrón en los campos personales hace que MongoDB RECHACE un dato
# personal guardado en claro: la base obliga a que llegue cifrado.
PATRON_FERNET = "^gAAAAA[A-Za-z0-9_=-]+$"
CIFRADO = {"bsonType": "string", "pattern": PATRON_FERNET}

ESQUEMA_LIBROS = {
    "bsonType": "object",
    "title": "Libro",
    "required": ["_id", "titulo", "autor", "anio", "genero", "tema", "disponible"],
    "additionalProperties": False,
    "properties": {
        "_id":          {"bsonType": "string", "minLength": 1, "description": "id puente con Chroma (ej. libro01)"},
        "isbn":         {"bsonType": "string", "pattern": "^[0-9Xx-]{10,17}$"},
        "titulo":       {"bsonType": "string", "minLength": 1},
        "autor":        {"bsonType": "string", "minLength": 1},
        "anio":         {"bsonType": "int", "minimum": -3000, "maximum": 2100, "description": "negativo = a.C."},
        "editorial":    {"bsonType": "string"},
        "genero":       {"bsonType": "string", "minLength": 1},
        "tema":         {"bsonType": "string", "minLength": 1},
        "idioma":       {"enum": config.IDIOMAS},
        "pasta":        {"enum": config.PASTAS},
        "paginas":      {"bsonType": "int", "minimum": 1},
        "calificacion": {"bsonType": "double", "minimum": 0, "maximum": 5},
        "disponible":   {"bsonType": "bool"},
        "portada":      {"bsonType": "binData", "description": "JPEG de la portada"},
    },
}

ESQUEMA_PERSONAS = {
    "bsonType": "object",
    "title": "Persona",
    "required": ["_id", "nombre", "apellido_paterno", "fecha_nacimiento", "genero", "correo",
                 "telefono", "estado", "codigo_postal", "ocupacion", "tipo_usuario",
                 "acepta_aviso_privacidad"],
    "additionalProperties": False,
    "properties": {
        "_id":                     {"bsonType": "string", "minLength": 1},
        # --- Cifrados (Fernet) ---
        "nombre":                  CIFRADO,
        "apellido_paterno":        CIFRADO,
        "apellido_materno":        CIFRADO,
        "fecha_nacimiento":        CIFRADO,
        "correo":                  CIFRADO,
        "telefono":                CIFRADO,
        "calle_numero":            CIFRADO,
        "colonia":                 CIFRADO,
        "foto":                    {"bsonType": "binData", "description": "JPEG cifrado con Fernet"},
        # --- En claro, validados con listas y patrones ---
        "genero":                  {"enum": config.GENEROS_PERSONA},
        "ciudad":                  {"bsonType": "string"},
        "estado":                  {"enum": config.ESTADOS_MEXICO},
        "codigo_postal":           {"bsonType": "string", "pattern": "^[0-9]{5}$"},
        "ocupacion":               {"enum": config.OCUPACIONES},
        "tipo_usuario":            {"enum": config.TIPOS_USUARIO},
        "acepta_aviso_privacidad": {"enum": [True], "description": "Sin aceptar el aviso no se guarda"},
        "fecha_registro":          {"bsonType": "date"},
    },
}

ESQUEMA_PRESTAMOS = {
    "bsonType": "object",
    "title": "Préstamo (un documento por libro prestado)",
    "required": ["persona_id", "libro_id", "fecha_prestamo", "activo"],
    "properties": {
        "persona_id":       {"bsonType": "string"},
        "libro_id":         {"bsonType": "string"},
        "fecha_prestamo":   {"bsonType": "date"},
        "fecha_devolucion": {"bsonType": ["date", "null"]},
        "activo":           {"bsonType": "bool"},
    },
}

ESQUEMAS = {"libros": ESQUEMA_LIBROS, "personas": ESQUEMA_PERSONAS, "prestamos": ESQUEMA_PRESTAMOS}


# Índices justificados por las consultas que más hace la aplicación.
# (nombre, coleccion, llaves, opciones, justificación)
INDICES = [
    ("idx_genero_anio", "libros", [("genero", ASCENDING), ("anio", ASCENDING)], {},
     "Filtro del catálogo por género y rango de años (y por género solo: prefijo)."),
    ("idx_disponible", "libros", [("disponible", ASCENDING)], {},
     "Filtro del catálogo por disponibilidad (libros que se pueden prestar)."),
    ("idx_persona_activo", "prestamos", [("persona_id", ASCENDING), ("activo", ASCENDING)], {},
     "Contar préstamos activos de una persona (límite de 3), devoluciones y el $lookup."),
    ("idx_libro_activo_unico", "prestamos", [("libro_id", ASCENDING)],
     {"unique": True, "partialFilterExpression": {"activo": True}},
     "Integridad: un libro no puede tener dos préstamos activos al mismo tiempo."),
]


def aplicar_esquemas(db):
    """Crea las colecciones con su validador o actualiza el validador si ya existen."""
    existentes = set(db.list_collection_names())
    for nombre, esquema in ESQUEMAS.items():
        validador = {"$jsonSchema": esquema}
        if nombre in existentes:
            db.command("collMod", nombre, validator=validador,
                       validationLevel="strict", validationAction="error")
        else:
            try:
                db.create_collection(nombre, validator=validador,
                                     validationLevel="strict", validationAction="error")
            except CollectionInvalid:
                pass


def crear_indices(db):
    for nombre, coleccion, llaves, opciones, _ in INDICES:
        db[coleccion].create_index(llaves, name=nombre, **opciones)


def inicializar(db):
    aplicar_esquemas(db)
    crear_indices(db)
