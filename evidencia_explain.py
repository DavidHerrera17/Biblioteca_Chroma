"""Evidencia de índices con explain() — ANTES (sin índice) y DESPUÉS (con índice).

Para cada índice:
  1. Se borra el índice y se ejecuta explain("executionStats") -> COLLSCAN
  2. Se vuelve a crear y se ejecuta explain otra vez          -> IXSCAN

Uso:  python evidencia_explain.py
Genera docs/evidencia_explain.md para el documento de entrega.
Requiere datos cargados (lote de libros y al menos un préstamo).
"""
import os

import bd
import esquemas

# (índice, colección, filtro de la consulta, qué pantalla la usa)
CONSULTAS = [
    ("idx_genero_anio", "libros", {"genero": "terror", "anio": {"$gte": 1900, "$lte": 2000}},
     "Catálogo filtrado por género y rango de años"),
    ("idx_disponible", "libros", {"disponible": False},
     "Catálogo filtrado por disponibilidad (Prestados)"),
    ("idx_persona_activo", "prestamos", {"persona_id": "1", "activo": True},
     "Límite de 3 préstamos / devoluciones / $lookup personas-préstamos"),
    ("idx_libro_activo_unico", "prestamos", {"libro_id": "libro02", "activo": True},
     "Verificar si un libro tiene préstamo activo (borrar libro)"),
]


def etapas(plan):
    """Recorre el árbol del plan ganador y regresa las etapas (FETCH -> IXSCAN, etc.)."""
    nombres = []
    while plan:
        nombre = plan.get("stage", "?")
        if nombre == "IXSCAN":
            nombre += f" ({plan.get('indexName')})"
        nombres.append(nombre)
        plan = plan.get("inputStage")
    return " -> ".join(nombres)


def explicar(coleccion, filtro):
    exp = bd.db.command("explain", {"find": coleccion, "filter": filtro}, verbosity="executionStats")
    stats = exp["executionStats"]
    plan = exp["queryPlanner"]["winningPlan"]
    plan = plan.get("queryPlan", plan)  # MongoDB 7+ con motor SBE
    return {"plan": etapas(plan), "devueltos": stats["nReturned"],
            "llaves": stats["totalKeysExamined"], "docs": stats["totalDocsExamined"],
            "ms": stats["executionTimeMillis"]}


def main():
    bd.inicializar()
    definiciones = {i[0]: i for i in esquemas.INDICES}
    lineas = ["# Evidencia de explain(): antes y después de los índices", "",
              f"Base: `{bd.db.name}` — libros: {bd.libros.count_documents({})}, "
              f"préstamos: {bd.prestamos.count_documents({})}", ""]

    for nombre, coleccion, filtro, uso in CONSULTAS:
        _, _, llaves, opciones, justificacion = definiciones[nombre]
        bd.db[coleccion].drop_index(nombre)
        antes = explicar(coleccion, filtro)
        bd.db[coleccion].create_index(llaves, name=nombre, **opciones)
        despues = explicar(coleccion, filtro)

        lineas += [f"## {nombre}", "",
                   f"- **Colección:** `{coleccion}` — **Llaves:** `{dict(llaves)}` {opciones or ''}",
                   f"- **Consulta:** `db.{coleccion}.find({filtro})`",
                   f"- **La usa:** {uso}", f"- **Justificación:** {justificacion}", "",
                   "| | Plan ganador | Docs devueltos | Llaves examinadas | Docs examinados |",
                   "|---|---|---|---|---|",
                   f"| Antes | {antes['plan']} | {antes['devueltos']} | {antes['llaves']} | {antes['docs']} |",
                   f"| Después | {despues['plan']} | {despues['devueltos']} | {despues['llaves']} | {despues['docs']} |",
                   ""]
        print(f"{nombre:24} ANTES: {antes['plan']:28} docs examinados={antes['docs']:3}   "
              f"DESPUÉS: {despues['plan']:45} docs examinados={despues['docs']}")

    os.makedirs("docs", exist_ok=True)
    with open("docs/evidencia_explain.md", "w", encoding="utf-8") as f:
        f.write("\n".join(lineas))
    print("\nTabla guardada en docs/evidencia_explain.md")


if __name__ == "__main__":
    main()
