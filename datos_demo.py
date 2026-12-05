"""Carga datos de demostración en la base real.

- Libros: datos/libros_espacio.csv (70 libros) a MongoDB y Chroma.
- 5 personas ficticias con fotografía (avatar generado) y datos cifrados.
- Préstamos de ejemplo (incluye una persona en el límite de 3 y una devolución).

Es idempotente: se puede ejecutar varias veces sin duplicar personas ni préstamos.
Uso:  python datos_demo.py
"""
import csv
import io

from PIL import Image, ImageDraw, ImageFont

import bd

PERSONAS = [
    {"_id": "1", "nombre": "María Fernanda", "apellido_paterno": "Ruiz", "apellido_materno": "Ortega",
     "fecha_nacimiento": "2002-03-14", "genero": "Mujer", "correo": "maria.ruiz@correo.com",
     "telefono": "2221034567", "calle_numero": "Av. Juárez 120", "colonia": "Centro", "ciudad": "Puebla",
     "estado": "Puebla", "codigo_postal": "72000", "ocupacion": "Estudiante", "tipo_usuario": "Alumno"},
    {"_id": "2", "nombre": "Carlos Alberto", "apellido_paterno": "Méndez", "apellido_materno": "Soto",
     "fecha_nacimiento": "1985-11-02", "genero": "Hombre", "correo": "carlos.mendez@correo.com",
     "telefono": "5523456789", "calle_numero": "Calle Pino 45", "colonia": "Del Valle",
     "ciudad": "Ciudad de México", "estado": "Ciudad de México", "codigo_postal": "03100",
     "ocupacion": "Docente", "tipo_usuario": "Profesor"},
    {"_id": "3", "nombre": "Sofía", "apellido_paterno": "Hernández", "apellido_materno": "",
     "fecha_nacimiento": "1999-07-21", "genero": "Mujer", "correo": "sofia.hernandez@correo.com",
     "telefono": "3312345678", "calle_numero": "Av. Vallarta 2300", "colonia": "Arcos",
     "ciudad": "Guadalajara", "estado": "Jalisco", "codigo_postal": "44130",
     "ocupacion": "Empleado", "tipo_usuario": "Externo"},
    {"_id": "4", "nombre": "Luis Ángel", "apellido_paterno": "Torres", "apellido_materno": "Vega",
     "fecha_nacimiento": "2004-01-09", "genero": "Hombre", "correo": "luis.torres@correo.com",
     "telefono": "8187654321", "calle_numero": "Calle Morelos 88", "colonia": "Obispado",
     "ciudad": "Monterrey", "estado": "Nuevo León", "codigo_postal": "64060",
     "ocupacion": "Estudiante", "tipo_usuario": "Alumno"},
    {"_id": "5", "nombre": "Alex", "apellido_paterno": "Ramírez", "apellido_materno": "Cruz",
     "fecha_nacimiento": "1990-05-30", "genero": "Prefiero no decir", "correo": "alex.ramirez@correo.com",
     "telefono": "9991122334", "calle_numero": "Calle 60 #455", "colonia": "Centro", "ciudad": "Mérida",
     "estado": "Yucatán", "codigo_postal": "97000", "ocupacion": "Otro", "tipo_usuario": "Externo"},
]

# persona -> libros a prestar
PRESTAMOS = {
    "1": ["libro01", "libro19", "libro31"],  # queda en el límite de 3
    "2": ["libro25", "libro26"],
    "4": ["libro38"],
}
# Sofía pide un libro, lo devuelve (queda en el historial) y luego pide otro
DEVOLUCION = ("3", "libro45", "libro61")

COLORES = ["#3b6ea5", "#a5523b", "#3ba56e", "#8a3ba5", "#a58f3b"]


def avatar(iniciales, color):
    """Fotografía de ejemplo: círculo de color con las iniciales."""
    img = Image.new("RGB", (300, 300), "white")
    d = ImageDraw.Draw(img)
    d.ellipse((10, 10, 290, 290), fill=color)
    try:
        fuente = ImageFont.truetype("arial.ttf", 120)
    except OSError:
        fuente = ImageFont.load_default()
    d.text((150, 150), iniciales, fill="white", font=fuente, anchor="mm")
    salida = io.BytesIO()
    img.save(salida, "JPEG", quality=85)
    return salida.getvalue()


def main():
    aviso = bd.inicializar()
    if aviso:
        print("AVISO:", aviso)

    with open("datos/libros_espacio.csv", encoding="utf-8-sig", newline="") as f:
        cargados, errores = bd.cargar_lote(list(csv.DictReader(f)))
    print(f"Libros cargados: {cargados}" + (f" (errores: {errores})" if errores else ""))

    for p, color in zip(PERSONAS, COLORES):
        if bd.existe_persona(p["_id"]):
            print(f"Persona {p['_id']} ya existe, se omite")
            continue
        iniciales = p["nombre"][0] + p["apellido_paterno"][0]
        bd.guardar_persona({**p, "acepta_aviso_privacidad": True, "foto": avatar(iniciales, color)})
        print(f"Persona registrada: {p['_id']} - {p['nombre']} {p['apellido_paterno']}")

    for id_per, libros in PRESTAMOS.items():
        if bd.libros_prestados(id_per):
            print(f"Persona {id_per} ya tiene préstamos, se omite")
            continue
        print(f"Persona {id_per}: {bd.realizar_prestamo(id_per, libros)}")

    id_per, devuelto, nuevo = DEVOLUCION
    if not bd.prestamos.find_one({"persona_id": id_per}):
        bd.realizar_prestamo(id_per, [devuelto])
        bd.devolver_libros(id_per, [devuelto])
        bd.realizar_prestamo(id_per, [nuevo])
        print(f"Persona {id_per}: prestó y devolvió {devuelto}; ahora tiene {nuevo}")

    print(f"\nTotal: {bd.libros.count_documents({})} libros, {bd.personas.count_documents({})} personas, "
          f"{bd.prestamos.count_documents({'activo': True})} préstamos activos, "
          f"{bd.prestamos.count_documents({'activo': False})} devueltos")


if __name__ == "__main__":
    main()
