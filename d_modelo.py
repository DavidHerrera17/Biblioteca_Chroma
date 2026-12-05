"""Descarga previa del modelo de embeddings (opcional).

Ejecutarlo una vez evita que la primera búsqueda de la app tarde en descargar
el modelo (~1.1 GB).
"""
from sentence_transformers import SentenceTransformer

import config

print(f"Descargando {config.MODELO_EMBEDDINGS} desde Hugging Face...")
modelo = SentenceTransformer(config.MODELO_EMBEDDINGS)
print(f"Listo. Máx. tokens: {modelo.max_seq_length}, dimensiones: {modelo.get_sentence_embedding_dimension()}")
