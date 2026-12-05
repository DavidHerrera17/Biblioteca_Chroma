# Jimenez Herrera Jose David 23091115
# Escudero Saavedra Jesus Eduardo 23090931
# Diego Marín Aparicio  23090977
import sys
import tkinter as tk
from tkinter import messagebox

import bd
from gui import AplicacionBiblioteca

if __name__ == "__main__":
    root = tk.Tk()
    try:
        # Verifica MongoDB y aplica $jsonSchema + índices al arrancar
        aviso = bd.inicializar()
    except Exception as e:
        root.withdraw()
        messagebox.showerror("Sin conexión a MongoDB",
                             f"No se pudo conectar a MongoDB.\n\n{e}\n\nRevisa el README para levantarlo.")
        sys.exit(1)
    if aviso:
        messagebox.showwarning("MongoDB", aviso)

    app = AplicacionBiblioteca(root)
    root.mainloop()
