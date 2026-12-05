"""Cifrado de datos personales (LFPDPPP).

Método: Fernet (librería `cryptography`), cifrado simétrico autenticado:
AES-128 en modo CBC + HMAC-SHA256. El HMAC detecta si alguien alteró el dato
cifrado. Se cifra en la aplicación ANTES de enviar a MongoDB, así que la base
(y cualquiera que lea su disco o un respaldo) solo ve texto ilegible.

La llave vive en un archivo fuera de la base de datos (llave_secreta.key) y
está en .gitignore. Sin ese archivo los datos no se pueden recuperar.
"""
import os
from cryptography.fernet import Fernet, InvalidToken

import config

# Campos de la persona que se guardan cifrados en MongoDB.
# Son los que identifican o permiten localizar a la persona.
CAMPOS_CIFRADOS = ["nombre", "apellido_paterno", "apellido_materno", "fecha_nacimiento",
                   "correo", "telefono", "calle_numero", "colonia"]


def cargar_o_generar_llave():
    """Lee la llave maestra; si no existe la crea y la guarda en archivo."""
    if not os.path.exists(config.ARCHIVO_LLAVE):
        llave = Fernet.generate_key()
        with open(config.ARCHIVO_LLAVE, "wb") as f:
            f.write(llave)
        print("Nueva llave de cifrado generada y guardada.")
    else:
        with open(config.ARCHIVO_LLAVE, "rb") as f:
            llave = f.read()
    return Fernet(llave)


cifrador = cargar_o_generar_llave()


# ---------------------------- Texto ---------------------------------------
def encriptar_texto(texto):
    """str -> token Fernet (str). Todo token empieza con 'gAAAAA'."""
    if not texto:
        return ""
    return cifrador.encrypt(texto.encode("utf-8")).decode("utf-8")


def desencriptar_texto(texto_cifrado):
    """Token Fernet (str) -> str legible."""
    if not texto_cifrado:
        return ""
    try:
        return cifrador.decrypt(texto_cifrado.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError):
        return "[Error de desencriptación]"


# ---------------------------- Bytes (fotografías) -------------------------
def encriptar_bytes(datos):
    """bytes (p. ej. un JPG) -> bytes cifrados. Se guardan como BinData."""
    if not datos:
        return None
    return cifrador.encrypt(bytes(datos))


def desencriptar_bytes(datos_cifrados):
    if not datos_cifrados:
        return None
    try:
        return cifrador.decrypt(bytes(datos_cifrados))
    except (InvalidToken, ValueError):
        return None


# ---------------------------- Persona completa ----------------------------
def cifrar_persona(datos):
    """Recibe la persona en claro y regresa una copia lista para MongoDB."""
    doc = dict(datos)
    for campo in CAMPOS_CIFRADOS:
        valor = doc.get(campo)
        if valor:
            doc[campo] = encriptar_texto(valor)
        else:
            doc.pop(campo, None)  # opcional vacío: no se guarda
    if doc.get("foto"):
        doc["foto"] = encriptar_bytes(doc["foto"])
    else:
        doc.pop("foto", None)
    return doc


def descifrar_persona(doc):
    """Recibe el documento de MongoDB y regresa la persona legible."""
    if not doc:
        return None
    datos = dict(doc)
    for campo in CAMPOS_CIFRADOS:
        datos[campo] = desencriptar_texto(doc.get(campo, ""))
    datos["foto"] = desencriptar_bytes(doc.get("foto"))
    return datos


if __name__ == "__main__":
    original = "David Herrera, Tel: 7771234567"
    cifrado = encriptar_texto(original)
    print("Original:   ", original)
    print("En MongoDB: ", cifrado)
    print("Descifrado: ", desencriptar_texto(cifrado))
