"""Capa de datos: MongoDB (documental) + Chroma (vectorial).

    MongoDB -> ficha completa de cada libro (con portada), personas (cifradas,
               con foto) y préstamos. Todo lo que se consulta por clave, se
               filtra o se relaciona.
    Chroma  -> SOLO la sinopsis de cada libro convertida en vector, más el id
               (como id del registro y en sus metadatos) para volver a MongoDB.

El id del libro (_id en MongoDB, id en Chroma) es el puente entre ambas bases.
"""
import datetime
import math

import chromadb
from bson.binary import Binary
from pymongo import MongoClient, ReplaceOne
from pymongo.errors import BulkWriteError, DuplicateKeyError, PyMongoError

import config
import embeddings
import esquemas
import security

# =========================================================
# 1. CONEXIONES
# =========================================================
cliente = MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=5000, tz_aware=False)
db = cliente[config.MONGO_DB]
libros = db["libros"]
personas = db["personas"]
prestamos = db["prestamos"]

chroma_client = chromadb.PersistentClient(path=config.CHROMA_PATH)
# embedding_function=None: los vectores los calculamos nosotros (embeddings.py)
# porque el modelo E5 necesita prefijos distintos para sinopsis y consulta.
coleccion_sinopsis = chroma_client.get_or_create_collection(
    name=config.CHROMA_COLECCION,
    embedding_function=None,
    metadata={"hnsw:space": "cosine", "modelo": config.MODELO_EMBEDDINGS},
)

# Proyección para listados: la portada no se trae salvo que se necesite.
SIN_PORTADA = {"portada": 0}


class ErrorNegocio(Exception):
    """Error de una regla de la biblioteca (se muestra tal cual al usuario)."""


def inicializar():
    """Verifica que MongoDB responda y aplica esquemas + índices.

    Regresa un aviso (str) si MongoDB no es replica set, o None si todo está bien.
    """
    cliente.admin.command("ping")
    esquemas.inicializar(db)
    hello = cliente.admin.command("hello")
    if "setName" not in hello:
        return ("MongoDB no está corriendo como replica set: los préstamos "
                "(transacciones) no funcionarán. Revisa el README.")
    return None


def _id_numerico(id_str, prefijo=""):
    resto = str(id_str)[len(prefijo):] if str(id_str).startswith(prefijo) else str(id_str)
    return int(resto) if resto.isdigit() else -1


def orden_por_id(doc):
    digitos = "".join(c for c in str(doc.get("_id", "")) if c.isdigit())
    return (0, int(digitos)) if digitos else (1, str(doc.get("_id", "")))


# =========================================================
# 2. LIBROS (MONGODB + CHROMA)
# =========================================================
CAMPOS_LIBRO = ["isbn", "titulo", "autor", "anio", "editorial", "genero", "tema",
                "idioma", "pasta", "paginas", "calificacion", "disponible"]


def _a_bool(valor):
    if isinstance(valor, bool):
        return valor
    return str(valor).strip().lower() in ("true", "1", "si", "sí", "yes", "verdadero")


def preparar_libro(id_libro, datos):
    """Convierte datos crudos (texto de la GUI o del CSV) al documento tipado.

    anio y paginas -> int, calificacion -> float, disponible -> bool.
    Los campos opcionales vacíos no se guardan. Lanza ValueError con un
    mensaje claro si algo no cumple.
    """
    id_libro = str(id_libro or "").strip()
    if not id_libro:
        raise ValueError("El id del libro es obligatorio.")
    doc = {"_id": id_libro}
    texto = lambda k: str(datos.get(k) or "").strip()

    for k in ("titulo", "autor", "genero", "tema"):
        if not texto(k):
            raise ValueError(f"El campo '{k}' es obligatorio.")
        doc[k] = texto(k)
    doc["genero"] = doc["genero"].lower()

    try:
        doc["anio"] = int(texto("anio"))
    except ValueError:
        raise ValueError("El año debe ser un número entero (ej. 2011; negativo si es a.C.).")
    if not -3000 <= doc["anio"] <= 2100:
        raise ValueError("El año debe estar entre -3000 y 2100.")

    for k in ("isbn", "editorial"):
        if texto(k):
            doc[k] = texto(k)
    if texto("idioma"):
        doc["idioma"] = texto("idioma").lower()
        if doc["idioma"] not in config.IDIOMAS:
            raise ValueError(f"Idioma no válido. Opciones: {', '.join(config.IDIOMAS)}")
    if texto("pasta"):
        doc["pasta"] = texto("pasta").lower()
        if doc["pasta"] not in config.PASTAS:
            raise ValueError("La pasta debe ser blanda, dura o digital.")
    if texto("paginas"):
        try:
            doc["paginas"] = int(texto("paginas"))
        except ValueError:
            raise ValueError("Las páginas deben ser un número entero.")
    if texto("calificacion"):
        try:
            calif = float(texto("calificacion"))
        except ValueError:
            raise ValueError("La calificación debe ser un número (ej. 4.3).")
        if not 0 <= calif <= 5 or math.isnan(calif):
            raise ValueError("La calificación debe estar entre 0 y 5.")
        doc["calificacion"] = calif

    doc["disponible"] = _a_bool(datos.get("disponible", True))
    return doc


def generos_libro():
    """Géneros sugeridos + los que ya existen en el catálogo (para combos y filtros)."""
    return sorted(set(config.GENEROS_LIBRO) | set(libros.distinct("genero")))


def siguiente_id_libro():
    maximo = 0
    for d in libros.find({}, {"_id": 1}):
        maximo = max(maximo, _id_numerico(d["_id"], "libro"))
    return f"libro{maximo + 1:02d}"


def _guardar_vector(id_libro, sinopsis):
    vector = embeddings.vectorizar_sinopsis([sinopsis])
    coleccion_sinopsis.upsert(ids=[id_libro], embeddings=vector, documents=[sinopsis],
                              metadatas=[{"id": id_libro}])


def crear_libro(doc, sinopsis, portada=None):
    """Alta: escribe en MongoDB y en Chroma. Si Chroma falla, deshace MongoDB."""
    if not sinopsis.strip():
        raise ValueError("La sinopsis es obligatoria: es lo que se busca semánticamente.")
    if portada:
        doc["portada"] = Binary(portada)
    try:
        libros.insert_one(doc)
    except DuplicateKeyError:
        raise ErrorNegocio(f"Ya existe un libro con id '{doc['_id']}'.")
    try:
        _guardar_vector(doc["_id"], sinopsis.strip())
    except Exception:
        libros.delete_one({"_id": doc["_id"]})  # compensación: ambas o ninguna
        raise


PORTADA_SIN_CAMBIO = object()


def actualizar_libro(doc, sinopsis, portada=PORTADA_SIN_CAMBIO):
    """Modifica un libro. Regresa True si se recalculó el vector.

    - Si la sinopsis cambió: se recalcula el embedding y se actualiza Chroma.
    - Si solo cambiaron metadatos: únicamente se toca MongoDB.
    - portada: bytes nuevos, None para quitarla o PORTADA_SIN_CAMBIO.
    - disponible no se edita aquí: lo controlan los préstamos.
    """
    anterior = libros.find_one({"_id": doc["_id"]})
    if not anterior:
        raise ErrorNegocio("El libro ya no existe.")
    doc["disponible"] = anterior["disponible"]
    if portada is PORTADA_SIN_CAMBIO:
        if "portada" in anterior:
            doc["portada"] = anterior["portada"]
    elif portada:
        doc["portada"] = Binary(portada)

    sinopsis = sinopsis.strip()
    cambia_sinopsis = bool(sinopsis) and sinopsis != obtener_sinopsis(doc["_id"])
    vector = embeddings.vectorizar_sinopsis([sinopsis]) if cambia_sinopsis else None

    libros.replace_one({"_id": doc["_id"]}, doc)
    if cambia_sinopsis:
        try:
            coleccion_sinopsis.upsert(ids=[doc["_id"]], embeddings=vector, documents=[sinopsis],
                                      metadatas=[{"id": doc["_id"]}])
        except Exception:
            libros.replace_one({"_id": doc["_id"]}, anterior)
            raise
    return cambia_sinopsis


def borrar_libro(id_libro):
    """Elimina de AMBAS bases. No se permite si el libro está prestado."""
    if prestamos.find_one({"libro_id": id_libro, "activo": True}):
        raise ErrorNegocio("El libro está prestado. Registra su devolución antes de borrarlo.")
    anterior = libros.find_one({"_id": id_libro})
    if not anterior:
        raise ErrorNegocio("El libro ya no existe.")
    libros.delete_one({"_id": id_libro})
    try:
        coleccion_sinopsis.delete(ids=[id_libro])
    except Exception:
        libros.insert_one(anterior)
        raise


def obtener_libro(id_libro, con_portada=True):
    return libros.find_one({"_id": id_libro}, None if con_portada else SIN_PORTADA)


def obtener_portada(id_libro):
    d = libros.find_one({"_id": id_libro}, {"portada": 1})
    return d.get("portada") if d else None


def obtener_sinopsis(id_libro):
    try:
        r = coleccion_sinopsis.get(ids=[id_libro], include=["documents"])
        if r["documents"]:
            return r["documents"][0] or ""
    except Exception:
        pass
    return ""


def filtro_catalogo(genero=None, anio_min=None, anio_max=None, disponible=None):
    filtro = {}
    if genero:
        filtro["genero"] = genero
    if anio_min is not None or anio_max is not None:
        filtro["anio"] = {}
        if anio_min is not None:
            filtro["anio"]["$gte"] = anio_min
        if anio_max is not None:
            filtro["anio"]["$lte"] = anio_max
    if disponible is not None:
        filtro["disponible"] = disponible
    return filtro


def listar_libros(genero=None, anio_min=None, anio_max=None, disponible=None):
    filtro = filtro_catalogo(genero, anio_min, anio_max, disponible)
    return sorted(libros.find(filtro, SIN_PORTADA), key=orden_por_id)


def _busqueda_semantica(texto, n_chroma, filtro_mongo=None):
    """Chroma regresa ids ordenados por parecido -> MongoDB regresa las fichas (con filtro opcional)."""
    total = coleccion_sinopsis.count()
    if total == 0:
        return []
    r = coleccion_sinopsis.query(query_embeddings=embeddings.vectorizar_consulta(texto),
                                 n_results=min(n_chroma, total), include=["distances", "metadatas"])
    ids = [m.get("id", i) for i, m in zip(r["ids"][0], r["metadatas"][0])]
    distancias = dict(zip(ids, r["distances"][0]))
    fichas = {d["_id"]: d for d in libros.find({"_id": {"$in": ids}, **(filtro_mongo or {})}, SIN_PORTADA)}
    resultado = []
    for id_libro in ids:  # conservamos el orden de parecido de Chroma
        if id_libro in fichas:
            ficha = fichas[id_libro]
            ficha["similitud"] = round(1 - distancias[id_libro], 3)
            resultado.append(ficha)
    return resultado


def buscar_libro_semantico(texto, n=config.RESULTADOS_BUSQUEDA):
    return _busqueda_semantica(texto, n)


def buscar_disponibles_semantico(texto, n=10):
    """Búsqueda semántica solo entre libros disponibles (ventana de préstamo).

    La disponibilidad vive en MongoDB, no en Chroma: se ordena todo el catálogo
    por parecido y MongoDB deja solo los disponibles; se regresan los n mejores.
    """
    return _busqueda_semantica(texto, coleccion_sinopsis.count(), {"disponible": True})[:n]


def cargar_lote(filas, obtener_portada_fila=None):
    """Carga masiva. `filas` son dicts con todos los campos (incluye id y sinopsis).

    Valida todo primero, calcula los vectores en un solo lote y luego escribe
    en MongoDB (bulk_write) y en Chroma (upsert). Regresa (cargados, errores).
    """
    docs, sinopsis, errores = [], [], []
    for n, fila in enumerate(filas, start=2):  # fila 1 = encabezados del CSV
        try:
            doc = preparar_libro(fila.get("id"), fila)
            texto = str(fila.get("sinopsis") or "").strip()
            if not texto:
                raise ValueError("sin sinopsis")
            if obtener_portada_fila:
                portada = obtener_portada_fila(fila)
                if portada:
                    doc["portada"] = Binary(portada)
            docs.append(doc)
            sinopsis.append(texto)
        except Exception as e:
            errores.append(f"Fila {n}: {e}")
    if not docs:
        return 0, errores

    ids = [d["_id"] for d in docs]
    prestados = {p["libro_id"] for p in prestamos.find({"libro_id": {"$in": ids}, "activo": True})}
    for d in docs:
        if d["_id"] in prestados:
            d["disponible"] = False  # no "liberar" un libro que está prestado

    # 1) MongoDB. ordered=False: si un documento es rechazado (p. ej. por el
    #    $jsonSchema) los demás sí se escriben; los rechazados se reportan.
    rechazados = set()
    try:
        libros.bulk_write([ReplaceOne({"_id": d["_id"]}, d, upsert=True) for d in docs], ordered=False)
    except BulkWriteError as e:
        for err in e.details.get("writeErrors", []):
            rechazados.add(err["index"])
            errores.append(f"{docs[err['index']]['_id']}: no cumple el formato requerido por la base de datos")

    # 2) Chroma: SOLO los que quedaron en MongoDB, para que ambas bases coincidan
    ok = [i for i in range(len(docs)) if i not in rechazados]
    if ok:
        vectores = embeddings.vectorizar_sinopsis([sinopsis[i] for i in ok])
        coleccion_sinopsis.upsert(ids=[ids[i] for i in ok], embeddings=vectores,
                                  documents=[sinopsis[i] for i in ok],
                                  metadatas=[{"id": ids[i]} for i in ok])
    return len(ok), errores


# =========================================================
# 3. PERSONAS (MONGODB, DATOS PERSONALES CIFRADOS)
# =========================================================
def siguiente_id_persona():
    maximo = 0
    for d in personas.find({}, {"_id": 1}):
        maximo = max(maximo, _id_numerico(d["_id"]))
    return str(maximo + 1)


def guardar_persona(datos):
    """Alta o actualización. `datos` viene en claro (incluye foto en bytes)."""
    if datos.get("acepta_aviso_privacidad") is not True:
        raise ErrorNegocio("Sin aceptar el aviso de privacidad no se pueden guardar los datos.")
    doc = security.cifrar_persona(datos)
    if doc.get("foto"):
        doc["foto"] = Binary(doc["foto"])
    anterior = personas.find_one({"_id": doc["_id"]}, {"fecha_registro": 1})
    doc["fecha_registro"] = anterior["fecha_registro"] if anterior else datetime.datetime.now()
    personas.replace_one({"_id": doc["_id"]}, doc, upsert=True)


def existe_persona(id_persona):
    return personas.count_documents({"_id": id_persona}, limit=1) == 1


def obtener_persona(id_persona):
    """Persona descifrada (incluye la foto en bytes)."""
    return security.descifrar_persona(personas.find_one({"_id": id_persona}))


def listar_personas():
    """Personas descifradas, sin foto (para la tabla)."""
    docs = personas.find({}, {"foto": 0})
    return sorted((security.descifrar_persona(d) for d in docs), key=orden_por_id)


def nombre_completo(p):
    return " ".join(x for x in [p.get("nombre"), p.get("apellido_paterno"), p.get("apellido_materno")] if x)


def calcular_edad(fecha_iso):
    try:
        nac = datetime.date.fromisoformat(fecha_iso)
    except (TypeError, ValueError):
        return None
    hoy = datetime.date.today()
    return hoy.year - nac.year - ((hoy.month, hoy.day) < (nac.month, nac.day))


# =========================================================
# 4. PRÉSTAMOS (TRANSACCIONES DE MONGODB)
# =========================================================
def realizar_prestamo(id_persona, ids_libros):
    """Presta hasta 3 libros a una persona en UNA transacción.

    Dentro de la transacción: se valida el límite, se marca cada libro como no
    disponible y se registran los préstamos. Si algo falla, MongoDB deshace
    todo (abort): o se hace todo o no se hace nada.
    """
    ids_libros = list(dict.fromkeys(i.strip() for i in ids_libros if i.strip()))
    if not ids_libros:
        raise ErrorNegocio("Indica al menos un libro.")
    if not existe_persona(id_persona):
        raise ErrorNegocio(f"No existe ninguna persona con el ID '{id_persona}'.")

    def operacion(sesion):
        activos = prestamos.count_documents({"persona_id": id_persona, "activo": True}, session=sesion)
        if activos + len(ids_libros) > config.LIMITE_PRESTAMOS:
            raise ErrorNegocio(f"Límite excedido: la persona ya tiene {activos} libro(s) y el máximo es "
                               f"{config.LIMITE_PRESTAMOS}.")
        ahora = datetime.datetime.now()
        for id_libro in ids_libros:
            # Solo cambia si sigue disponible (evita prestar dos veces el mismo libro)
            r = libros.update_one({"_id": id_libro, "disponible": True},
                                  {"$set": {"disponible": False}}, session=sesion)
            if r.matched_count == 0:
                raise ErrorNegocio(f"El libro '{id_libro}' no existe o no está disponible.")
        prestamos.insert_many([{"persona_id": id_persona, "libro_id": i, "fecha_prestamo": ahora,
                                "fecha_devolucion": None, "activo": True} for i in ids_libros],
                              session=sesion)

    with cliente.start_session() as sesion:
        sesion.with_transaction(operacion)
    return f"Préstamo de {len(ids_libros)} libro(s) registrado."


def devolver_libros(id_persona, ids_libros):
    """Devolución en una transacción: cierra los préstamos y libera los libros."""
    if not ids_libros:
        raise ErrorNegocio("Marca al menos un libro para devolver.")

    def operacion(sesion):
        ahora = datetime.datetime.now()
        for id_libro in ids_libros:
            r = prestamos.update_one({"persona_id": id_persona, "libro_id": id_libro, "activo": True},
                                     {"$set": {"activo": False, "fecha_devolucion": ahora}}, session=sesion)
            if r.matched_count == 0:
                raise ErrorNegocio(f"La persona no tiene prestado el libro '{id_libro}'.")
            libros.update_one({"_id": id_libro}, {"$set": {"disponible": True}}, session=sesion)

    with cliente.start_session() as sesion:
        sesion.with_transaction(operacion)
    return f"Se devolvieron {len(ids_libros)} libro(s) al catálogo."


def prestamos_activos_por_persona():
    """{persona_id: número de libros que tiene prestados ahora}."""
    pipeline = [{"$match": {"activo": True}}, {"$group": {"_id": "$persona_id", "n": {"$sum": 1}}}]
    return {d["_id"]: d["n"] for d in prestamos.aggregate(pipeline)}


def libros_prestados(id_persona):
    """[{id, titulo, autor, fecha_prestamo}] de los préstamos activos de la persona."""
    pipeline = [
        {"$match": {"persona_id": id_persona, "activo": True}},
        {"$lookup": {"from": "libros", "localField": "libro_id", "foreignField": "_id",
                     "pipeline": [{"$project": {"titulo": 1, "autor": 1}}], "as": "libro"}},
        {"$unwind": {"path": "$libro", "preserveNullAndEmptyArrays": True}},
        {"$project": {"_id": 0, "id": "$libro_id", "titulo": {"$ifNull": ["$libro.titulo", "(borrado)"]},
                      "autor": {"$ifNull": ["$libro.autor", ""]}, "fecha_prestamo": 1}},
        {"$sort": {"id": 1}},
    ]
    return list(prestamos.aggregate(pipeline))


PIPELINE_PERSONAS_CON_PRESTAMOS = [
    # personas -> prestamos activos ($lookup usa idx_persona_activo)
    {"$lookup": {"from": "prestamos", "localField": "_id", "foreignField": "persona_id",
                 "pipeline": [{"$match": {"activo": True}}], "as": "prestamos"}},
    {"$match": {"prestamos.0": {"$exists": True}}},
    # prestamos -> libros, para mostrar el título
    {"$lookup": {"from": "libros", "localField": "prestamos.libro_id", "foreignField": "_id",
                 "pipeline": [{"$project": {"titulo": 1}}], "as": "libros"}},
    {"$project": {"nombre": 1, "apellido_paterno": 1, "apellido_materno": 1, "tipo_usuario": 1,
                  "libros": 1, "total": {"$size": "$prestamos"},
                  "primer_prestamo": {"$min": "$prestamos.fecha_prestamo"}}},
]


def personas_con_prestamos():
    """Resuelto con el pipeline de agregación ($lookup personas -> prestamos -> libros)."""
    resultado = []
    for d in personas.aggregate(PIPELINE_PERSONAS_CON_PRESTAMOS):
        resultado.append({
            "id": d["_id"],
            "nombre": nombre_completo({k: security.desencriptar_texto(d.get(k, ""))
                                       for k in ("nombre", "apellido_paterno", "apellido_materno")}),
            "tipo_usuario": d.get("tipo_usuario", ""),
            "total": d["total"],
            "libros": [f"{l['_id']} - {l.get('titulo', '')}" for l in sorted(d["libros"], key=orden_por_id)],
            "fecha": d["primer_prestamo"],
        })
    return sorted(resultado, key=lambda x: orden_por_id({"_id": x["id"]}))

