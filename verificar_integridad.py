"""Verifica la integridad de la base REAL (solo lectura, no modifica nada).

Revisa que MongoDB y Chroma estén sincronizados, que los préstamos y la
disponibilidad de los libros coincidan, que se respete el límite de 3, que
los tipos de datos sean correctos y que los datos personales estén cifrados.

Uso:  python verificar_integridad.py
"""
from collections import Counter

import bd
import config
import security

resultados = []


def revisar(descripcion, problemas):
    """problemas: lista vacía si todo está bien."""
    resultados.append(not problemas)
    print(("  ✔ " if not problemas else "  ✘ ") + descripcion)
    for p in problemas[:10]:
        print("      -", p)
    if len(problemas) > 10:
        print(f"      ... y {len(problemas) - 10} más")


def main():
    bd.cliente.admin.command("ping")
    libros = {d["_id"]: d for d in bd.libros.find({}, {"portada": 0})}
    personas = {d["_id"]: d for d in bd.personas.find()}
    prestamos = list(bd.prestamos.find())
    activos = [p for p in prestamos if p["activo"]]
    chroma = bd.coleccion_sinopsis.get(include=["metadatas", "documents"])
    ids_chroma = set(chroma["ids"])

    print(f"\nBase '{bd.db.name}': {len(libros)} libros, {len(personas)} personas, "
          f"{len(activos)} préstamos activos, {len(prestamos) - len(activos)} devueltos, "
          f"{len(ids_chroma)} vectores en Chroma\n")

    print("LIBROS (MongoDB + Chroma)")
    revisar("Todo libro de MongoDB tiene su vector en Chroma",
            sorted(set(libros) - ids_chroma))
    revisar("Todo vector de Chroma tiene su ficha en MongoDB",
            sorted(ids_chroma - set(libros)))
    revisar("El metadato 'id' de Chroma coincide con su id",
            [i for i, m in zip(chroma["ids"], chroma["metadatas"]) if (m or {}).get("id") != i])
    revisar("Ninguna sinopsis está vacía",
            [i for i, doc in zip(chroma["ids"], chroma["documents"]) if not (doc or "").strip()])
    tipos = {"anio": int, "paginas": int, "calificacion": float, "disponible": bool}
    revisar("Tipos correctos (anio/paginas int, calificacion float, disponible bool)",
            [f"{i}.{campo}={d[campo]!r}" for i, d in libros.items() for campo, t in tipos.items()
             if campo in d and type(d[campo]) is not t])

    print("\nPRÉSTAMOS Y LIBROS BLOQUEADOS")
    prestados = Counter(p["libro_id"] for p in activos)
    revisar("Ningún libro tiene dos préstamos activos",
            [f"{l} ({n} préstamos)" for l, n in prestados.items() if n > 1])
    revisar("Todo libro prestado está marcado como NO disponible",
            [l for l in prestados if l in libros and libros[l]["disponible"]])
    revisar("Todo libro NO disponible tiene un préstamo activo (ninguno bloqueado sin razón)",
            [i for i, d in libros.items() if not d["disponible"] and i not in prestados])
    por_persona = Counter(p["persona_id"] for p in activos)
    revisar(f"Nadie excede el límite de {config.LIMITE_PRESTAMOS} libros",
            [f"persona {p}: {n}" for p, n in por_persona.items() if n > config.LIMITE_PRESTAMOS])
    revisar("Todo préstamo apunta a una persona y un libro existentes",
            [f"{p['_id']}: persona {p['persona_id']} / libro {p['libro_id']}" for p in prestamos
             if p["persona_id"] not in personas or p["libro_id"] not in libros])
    revisar("Los préstamos devueltos tienen fecha de devolución",
            [str(p["_id"]) for p in prestamos if not p["activo"] and not p.get("fecha_devolucion")])
    lookup = {r["id"]: r["total"] for r in bd.personas_con_prestamos()}
    revisar("El $lookup de personas con préstamos coincide con los préstamos activos",
            [] if lookup == dict(por_persona) else [f"$lookup={lookup} vs préstamos={dict(por_persona)}"])

    print("\nPERSONAS (cifrado LFPDPPP)")
    revisar("Los datos personales están cifrados en la base",
            [f"{i}.{c}" for i, d in personas.items() for c in security.CAMPOS_CIFRADOS
             if c in d and not str(d[c]).startswith("gAAAAA")])
    revisar("Todos los datos cifrados se pueden descifrar con la llave actual",
            [f"{i}.{c}" for i, d in personas.items() for c in security.CAMPOS_CIFRADOS
             if c in d and security.desencriptar_texto(d[c]) == "[Error de desencriptación]"])
    revisar("Las fotografías están cifradas y se pueden descifrar",
            [i for i, d in personas.items() if d.get("foto") is not None and
             (bytes(d["foto"]).startswith(b"\xff\xd8") or security.desencriptar_bytes(d["foto"]) is None)])
    revisar("Teléfono (10 dígitos) y CP (5 dígitos) se guardan como texto",
            [i for i, d in personas.items()
             if not (isinstance(d["codigo_postal"], str) and len(d["codigo_postal"]) == 5
                     and len(security.desencriptar_texto(d["telefono"])) == 10)])
    revisar("Todas aceptaron el aviso de privacidad",
            [i for i, d in personas.items() if d.get("acepta_aviso_privacidad") is not True])

    print("\nESTRUCTURA DE LA BASE")
    revisar("Validación $jsonSchema activa en libros, personas y préstamos",
            [c for c in ("libros", "personas", "prestamos")
             if "$jsonSchema" not in (bd.db.command("listCollections", filter={"name": c})
                                      ["cursor"]["firstBatch"][0]["options"].get("validator", {}))])
    indices = set(bd.libros.index_information()) | set(bd.prestamos.index_information())
    revisar("Índices creados", [i for i in ("idx_genero_anio", "idx_disponible", "idx_persona_activo",
                                            "idx_libro_activo_unico") if i not in indices])
    revisar("MongoDB corre como replica set (necesario para transacciones)",
            [] if "setName" in bd.cliente.admin.command("hello") else ["no es replica set"])

    ok = sum(resultados)
    print(f"\nResultado: {ok}/{len(resultados)} verificaciones correctas")
    return ok == len(resultados)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
