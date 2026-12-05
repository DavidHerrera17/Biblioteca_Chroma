# Administrador de Biblioteca con MongoDB y Chroma — Documento técnico

*Borrador: revisar, completar con capturas y ajustar a máximo 4 cuartillas.*

## 1. Modelo de embeddings

| | Visto en clase | Elegido |
|---|---|---|
| Modelo | `hiiamsid/sentence_similarity_spanish_es` | `intfloat/multilingual-e5-base` |
| Arquitectura | BERT en español (BETO), ajustado para similitud de oraciones | XLM-RoBERTa base, preentrenado con contraste en ~1,000 millones de pares de texto |
| Máx. tokens | 512 | 512 (más de 128, como pide el requisito) |
| Dimensiones | 768 | 768 |
| Idiomas | Solo español | ~100, incluido español |
| Tipo de búsqueda | Simétrica (oración contra oración) | **Asimétrica**: consulta corta (`query:`) contra texto largo (`passage:`) |

**Por qué lo elegimos.** Nuestro caso es asimétrico: el usuario escribe una frase corta
("payaso que asusta a niños") y la compara con sinopsis de 70 a 110 tokens. E5 se entrenó justo para
eso. Por eso a la sinopsis se le antepone `passage:` y a la consulta `query:`; esos vectores los
calcula `embeddings.py` y se le pasan a Chroma ya hechos. Además admite 512 tokens, así que las sinopsis
largas no se truncan. Ojo: `paraphrase-multilingual-*` corta en 128 tokens y no cumplía el requisito.

**Comparación con nuestro catálogo** (32 sinopsis, 10 consultas en lenguaje natural con un libro
esperado; MRR = promedio de 1/posición del libro correcto):

| Modelo | Libro correcto en 1.er lugar | MRR |
|---|---|---|
| Visto en clase | 8 / 10 | 0.90 |
| multilingual-e5-base | **10 / 10** | **1.00** |

## 2. Método de cifrado

Se usa **Fernet** (librería `cryptography`): cifrado simétrico autenticado con **AES-128-CBC + HMAC-SHA256**.

- **Por qué:** el HMAC detecta si alguien alteró el dato cifrado, y en ese caso el descifrado falla.
  Cada cifrado lleva un IV aleatorio, así que el mismo nombre produce textos distintos. Es estándar y no
  requiere MongoDB Enterprise ni Atlas, cosa que sí pide el cifrado automático por campo (CSFLE/Queryable Encryption).
- **Qué se cifra:** los datos que identifican o permiten localizar a la persona: nombre, apellidos,
  fecha de nacimiento, correo, teléfono, calle y número, colonia, y la **fotografía** (bytes JPEG cifrados y
  guardados como BinData).
- **Qué queda en claro y por qué:** género, ciudad, estado, CP, ocupación y tipo de usuario. Son listas
  cerradas o datos poco identificables por sí solos, y dejarlos en claro permite que el `$jsonSchema` los valide.
- **La base obliga al cifrado:** el `$jsonSchema` exige que los campos personales cumplan el patrón
  `^gAAAAA…` de los tokens Fernet. Si alguien intenta insertar un nombre en claro desde mongosh, MongoDB lo rechaza.
- **Llave:** se guarda en `llave_secreta.key`, separada de la base y fuera del repositorio. Un respaldo de
  MongoDB sin la llave no revela los datos (art. 19 LFPDPPP, medidas de seguridad).
- **Aviso de privacidad:** se muestra *antes* de abrir el formulario de captura. Si no se acepta, no se captura
  nada, y además `acepta_aviso_privacidad` debe ser `true` según el esquema.

## 3. Qué vive en cada base y por qué

| Dato | Base | Razón |
|---|---|---|
| Ficha del libro (isbn, título, autor, año, género…) | MongoDB `libros` | Se consulta por id, se filtra (género/año/disponibilidad) y se ordena. Los tipos son reales: `int`, `double`, `bool` |
| **Portada del libro** | MongoDB, campo `portada` (BinData) | Es parte de la ficha y se pide junto con ella. Chroma solo admite metadatos str/int/float/bool y las imágenes no se buscan por parecido. Se reduce a JPEG ≤400×600 (~30-80 KB), muy lejos del límite de 16 MB por documento; por eso no hizo falta GridFS |
| Sinopsis (texto + vector) | Chroma | Es lo único que se busca por significado |
| id del libro | Ambas | Puente: `_id` en MongoDB, id y metadato `id` en Chroma |
| Personas + **fotografía cifrada** | MongoDB `personas` | Datos personales cifrados. La foto se cifra igual que el texto |
| Préstamos (uno por libro) | MongoDB `prestamos` | Se relacionan con personas y libros (`$lookup`) y requieren transacciones |

**Sincronización entre bases:**

- **Alta:** se inserta en MongoDB y luego en Chroma. Si Chroma falla, se borra de MongoDB.
- **Actualización:** se recalcula el vector **solo si cambió la sinopsis**. Si solo cambian metadatos, se actualiza MongoDB.
- **Borrado:** se elimina de ambas. No se permite borrar un libro prestado.

**Transacción de préstamo:** dentro de `with_transaction` se cuentan los préstamos activos (máx. 3), cada
libro se marca `disponible: false` solo si seguía disponible y se insertan los préstamos. Si falla un
libro, MongoDB deshace todo. Probado: al pedir `libro03` y `libro02` (prestado), `libro03` sigue disponible.

**Esquemas (`$jsonSchema`):** en `libros`, `personas` y `prestamos` con `validationLevel: strict`. Por
ejemplo, `anio: "2011"` (texto) o `disponible: "True"` son rechazados con el código 121, *Document failed validation*.

## 4. Índices y evidencia `explain()`

| Índice | Colección | Consulta que acelera |
|---|---|---|
| `idx_genero_anio` `{genero:1, anio:1}` | libros | Filtro del catálogo por género y rango de años |
| `idx_disponible` `{disponible:1}` | libros | Filtro por disponibilidad |
| `idx_persona_activo` `{persona_id:1, activo:1}` | prestamos | Límite de 3, devoluciones y el `$lookup` personas→préstamos |
| `idx_libro_activo_unico` `{libro_id:1}` único parcial (`activo: true`) | prestamos | Saber si un libro está prestado. Además impide dos préstamos activos del mismo libro |

Resultado de `python evidencia_explain.py` en la base de prueba (31 libros). Al final, **regenerar con los datos reales**:

| Índice | Antes | Docs examinados | Después | Docs examinados |
|---|---|---|---|---|
| idx_genero_anio | COLLSCAN | 31 | FETCH → IXSCAN | 2 |
| idx_disponible | COLLSCAN | 31 | FETCH → IXSCAN | 1 |
| idx_persona_activo | COLLSCAN | 2 | FETCH → IXSCAN | 1 |
| idx_libro_activo_unico | COLLSCAN | 2 | FETCH → IXSCAN | 1 |
