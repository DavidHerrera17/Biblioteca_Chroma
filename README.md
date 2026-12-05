# Administrador de Biblioteca — MongoDB + Chroma

Aplicación de escritorio (tkinter) que administra el catálogo de una biblioteca, sus
usuarios y sus préstamos con dos bases NoSQL:

| Base | Guarda | Por qué |
|---|---|---|
| **MongoDB** (documental) | Ficha completa del libro **con su portada**, personas (datos personales **cifrados**, con **fotografía cifrada**) y préstamos | Consultas por clave, filtros, relaciones (`$lookup`), transacciones y validación de esquema |
| **Chroma** (vectorial) | Solo la sinopsis convertida en vector + el id del libro (como id y en metadatos) | Búsqueda semántica por parecido |

El **id del libro** es el puente: Chroma devuelve ids ordenados por parecido y MongoDB devuelve sus fichas.

## Estructura

```
main.py               Punto de entrada: conecta, aplica esquemas e índices, abre la GUI
gui.py                Interfaz tkinter/ttk (libros, personas, préstamos)
bd.py                 Capa de datos MongoDB + Chroma (sincronización, transacciones, $lookup)
esquemas.py           Validadores $jsonSchema e índices
embeddings.py         Modelo de embeddings (multilingual-e5-base)
security.py           Cifrado Fernet de datos personales y fotografías
imagenes.py           Reducción de imágenes y conversión para tkinter
aviso.py              Texto del aviso de privacidad (LFPDPPP)
config.py             Conexiones, modelo y listas cerradas
evidencia_explain.py  Evidencia de explain() antes/después de los índices
d_modelo.py           Descarga previa del modelo (opcional)
datos/libros.csv      Archivo de carga por lote (32 libros, todos los campos)
datos/libros_espacio.csv  Archivo de carga por lote (70 libros, todos los campos)
datos_demo.py         Carga libros, 5 personas y préstamos de demostración
verificar_integridad.py  Verificación de solo lectura de la base real
pruebas/              Pruebas automáticas por módulo (base aislada)
```

## Instalación

Requisitos: Python 3.10 o superior y Docker Desktop.

```powershell
pip install -r requirements.txt
```

```powershell
python d_modelo.py
```

`d_modelo.py` es opcional: descarga el modelo (~1.1 GB) para que la primera búsqueda no tarde.

## Levantar MongoDB como replica set (necesario para las transacciones)

Las transacciones de MongoDB solo funcionan en un *replica set*. Basta con uno de un solo nodo.

1. Crear el contenedor con `--replSet`:

```powershell
docker run -d --name mongo-biblioteca -p 27018:27017 -v mongo_biblioteca_data:/data/db mongodb/mongodb-community-server:latest --replSet rs0 --bind_ip_all
```

2. Iniciar el replica set. Solo se hace una vez:

```powershell
docker exec mongo-biblioteca mongosh --quiet --eval "rs.initiate({_id:'rs0',members:[{_id:0,host:'localhost:27017'}]})"
```

3. Verificar. Debe responder `1`:

```powershell
docker exec mongo-biblioteca mongosh --quiet --eval "rs.status().ok"
```

En siguientes sesiones solo hay que encenderlo:

```powershell
docker start mongo-biblioteca
```

La app se conecta a `mongodb://localhost:27018/?directConnection=true`, base `biblioteca`.
Para usar otro servidor, define la variable de entorno `MONGO_URI` antes de ejecutar.

## Ejecución

```powershell
python main.py
```

Al arrancar, la app crea las colecciones con su validador `$jsonSchema` y los índices.
Si MongoDB no es replica set, avisa que los préstamos no funcionarán.

1. **Libros → Cargar lote (CSV)** → `datos/libros.csv` (escribe en MongoDB y en Chroma).
2. Escribe una descripción en *Búsqueda semántica* (p. ej. "un astronauta abandonado en otro planeta").
3. **Personas → Registrar** muestra primero el aviso de privacidad. Sin aceptarlo no se captura nada.
4. **Préstamos → Registrar préstamo** presta hasta 3 libros dentro de una transacción.

### Formato del CSV de carga

`id,isbn,titulo,autor,anio,editorial,genero,tema,idioma,pasta,paginas,calificacion,disponible,sinopsis,portada`

`portada` es opcional: la ruta de una imagen, relativa a la carpeta del CSV (por ejemplo `portadas/libro01.jpg`).
Los ISBN y editoriales del archivo de ejemplo son ilustrativos.

## Datos de demostración

```powershell
python datos_demo.py
```

Carga `datos/libros_espacio.csv` (70 libros), 5 personas ficticias con fotografía y préstamos de ejemplo:
una persona en el límite de 3 libros y una devolución en el historial. Se puede ejecutar varias veces sin duplicar.

## Pruebas e integridad

Pruebas automáticas por módulo (cifrado, imágenes, `$jsonSchema`, libros, personas y préstamos).
Corren sobre una base **aislada** (`biblioteca_pruebas`) y nunca tocan los datos reales:

```powershell
python -m unittest discover pruebas -v
```

Verificación de la base real. Solo lee: revisa la sincronía MongoDB–Chroma, los libros bloqueados contra
los préstamos activos, el límite de 3, los tipos de datos, el cifrado, los esquemas y los índices:

```powershell
python verificar_integridad.py
```

## Evidencia de índices

```powershell
python evidencia_explain.py
```

Borra cada índice, ejecuta `explain("executionStats")` (sale **COLLSCAN**), lo vuelve a crear y repite (sale **IXSCAN**).
Deja la tabla en `docs/evidencia_explain.md`. Hazlo después de cargar los libros y registrar al menos un préstamo.

## Cifrado (LFPDPPP)

- La llave se genera sola en `llave_secreta.key` la primera vez. **No se sube al repositorio** (.gitignore).
  Si se pierde, los datos personales ya guardados no se pueden recuperar.
- Campos cifrados: nombre, apellidos, fecha de nacimiento, correo, teléfono, calle y número, colonia y fotografía.
- El `$jsonSchema` exige que esos campos tengan forma de token Fernet (`^gAAAAA...`), así que
  MongoDB rechaza un dato personal guardado en claro.
