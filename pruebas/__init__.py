"""Pruebas automáticas del proyecto.

Corren sobre una base AISLADA (biblioteca_pruebas + Chroma y llave temporales),
así que nunca tocan los datos reales. Se configuran aquí, antes de que
cualquier prueba importe config/bd.

Uso:  python -m unittest discover pruebas -v
"""
import atexit
import os
import sys
import tempfile

_temp = tempfile.mkdtemp(prefix="biblioteca_pruebas_")
os.environ["MONGO_DB"] = "biblioteca_pruebas"
os.environ["CHROMA_PATH"] = os.path.join(_temp, "chroma")
os.environ["ARCHIVO_LLAVE"] = os.path.join(_temp, "llave_pruebas.key")
os.environ.setdefault("HF_HUB_OFFLINE", "1")  # el modelo ya está descargado
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")


@atexit.register
def _cerrar_conexion():
    if "bd" in sys.modules:
        sys.modules["bd"].cliente.close()
