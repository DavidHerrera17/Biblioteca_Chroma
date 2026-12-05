"""Modelo de embeddings para las sinopsis.

Se usa intfloat/multilingual-e5-base:
- Admite hasta 512 tokens (el requisito pide más de 128).
- Multilingüe con buen desempeño en español.
- Está entrenado para búsqueda asimétrica: la sinopsis se codifica como
  "passage: ..." y la consulta del usuario como "query: ...". Por eso
  calculamos los vectores aquí y se los pasamos a Chroma ya hechos.

El modelo se carga la primera vez que se necesita (tarda unos segundos).
"""
import config

_modelo = None


def _cargar():
    global _modelo
    if _modelo is None:
        from sentence_transformers import SentenceTransformer
        _modelo = SentenceTransformer(config.MODELO_EMBEDDINGS)
        _modelo.max_seq_length = 512
    return _modelo


def _usa_prefijos():
    return "e5" in config.MODELO_EMBEDDINGS.lower()


def vectorizar_sinopsis(textos):
    """Lista de sinopsis -> lista de vectores (normalizados para coseno)."""
    if _usa_prefijos():
        textos = [f"passage: {t}" for t in textos]
    return _cargar().encode(textos, normalize_embeddings=True).tolist()


def vectorizar_consulta(texto):
    if _usa_prefijos():
        texto = f"query: {texto}"
    return _cargar().encode([texto], normalize_embeddings=True).tolist()
