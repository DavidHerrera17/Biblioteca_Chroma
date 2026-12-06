import csv
import datetime
import os
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from pymongo.errors import PyMongoError, WriteError

import bd
import config
import imagenes
from aviso import AVISO_PRIVACIDAD

TAM_PREVIEW_PORTADA = (180, 270)
TAM_PREVIEW_FOTO = (150, 150)


def mostrar_imagen(label, datos, tam, texto_vacio="Sin imagen"):
    """Pone una imagen (bytes) en un Label; guarda la referencia para que no se pierda."""
    img = imagenes.a_photoimage(datos, tam)
    if img:
        label.configure(image=img, text="")
    else:
        label.configure(image="", text=texto_vacio)
    label.image = img


def solo_id(texto):
    """'libro01 - El marciano' -> 'libro01'."""
    return texto.split(" - ")[0].strip()


class AplicacionBiblioteca:
    def __init__(self, root):
        self.root = root
        self.root.title("Gestor de biblioteca")
        self.root.geometry("1280x780")
        self.root.minsize(900, 550)

        style = ttk.Style()
        style.theme_use('clam')

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill='both', expand=True, padx=10, pady=10)

        self.tab_libros = ttk.Frame(self.notebook)
        self.tab_personas = ttk.Frame(self.notebook)
        self.tab_prestamos = ttk.Frame(self.notebook)

        self.notebook.add(self.tab_libros, text="📚 Gestión de Libros")
        self.notebook.add(self.tab_personas, text="👥 Registro de Personas")
        self.notebook.add(self.tab_prestamos, text="🔄 Préstamos")

        self.construir_tab_libros()
        self.construir_tab_personas()
        self.construir_tab_prestamos()

        self.evento_mostrar_todos_libros()
        self.evento_mostrar_todas_personas()
        self.evento_mostrar_personas_prestamos()

    # =========================================================
    # UTILIDADES
    # =========================================================
    def ejecutar(self, funcion, parent=None, ocupado=False):
        """Ejecuta una operación de BD y traduce los errores a mensajes claros.

        Regresa (True, resultado) o (False, None).
        """
        parent = parent or self.root
        if ocupado:
            parent.configure(cursor="watch")
            parent.update()
        try:
            return True, funcion()
        except bd.ErrorNegocio as e:
            messagebox.showerror("No se pudo completar", str(e), parent=parent)
        except ValueError as e:
            messagebox.showerror("Dato inválido", str(e), parent=parent)
        except WriteError as e:
            # Por ejemplo: el documento no cumplió el $jsonSchema
            messagebox.showerror("Datos no válidos",
                                 "La base de datos rechazó el registro porque no cumple el formato requerido.",
                                 parent=parent)
        except PyMongoError as e:
            messagebox.showerror("Error de base de datos", str(e), parent=parent)
        except Exception as e:
            messagebox.showerror("Error", f"{type(e).__name__}: {e}", parent=parent)
        finally:
            if ocupado:
                parent.configure(cursor="")
        return False, None

    def limpiar_treeview(self, tree):
        tree.delete(*tree.get_children())

    def crear_tabla(self, padre, columnas, **kwargs):
        """columnas: [(clave, encabezado, ancho, anchor)]"""
        frame = ttk.Frame(padre)
        tree = ttk.Treeview(frame, columns=[c[0] for c in columnas], show='headings', **kwargs)
        for clave, texto, ancho, anchor in columnas:
            tree.heading(clave, text=texto)
            tree.column(clave, width=ancho, anchor=anchor)
        sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        return frame, tree

    # =========================================================
    # TAB 1: LIBROS
    # =========================================================
    def construir_tab_libros(self):
        toolbar = ttk.Frame(self.tab_libros)
        toolbar.pack(fill='x', padx=10, pady=(10, 4))
        ttk.Button(toolbar, text="➕ Dar alta", command=lambda: self.abrir_form_libro()).pack(side='left', padx=5)
        ttk.Button(toolbar, text="📁 Cargar lote (CSV)", command=self.evento_carga_lote_libros).pack(side='left', padx=5)
        ttk.Button(toolbar, text="✏️ Modificar", command=self.evento_modificar_libro).pack(side='left', padx=5)
        ttk.Button(toolbar, text="🗑️ Borrar", command=self.evento_borrar_libro).pack(side='left', padx=5)

        # Búsqueda semántica (Chroma -> ids -> MongoDB)
        busqueda = ttk.LabelFrame(self.tab_libros, text="Búsqueda semántica (describe de qué trata el libro)")
        busqueda.pack(fill='x', padx=10, pady=4)
        self.ent_buscar_libro = ttk.Entry(busqueda, width=80)
        self.ent_buscar_libro.pack(side='left', padx=5, pady=6, fill='x', expand=True)
        self.ent_buscar_libro.bind("<Return>", lambda e: self.evento_buscar_libro())
        ttk.Button(busqueda, text="🔍 Buscar", command=self.evento_buscar_libro).pack(side='left', padx=5)

        # Filtros del catálogo (MongoDB, usan idx_genero_anio e idx_disponible)
        filtros = ttk.LabelFrame(self.tab_libros, text="Catálogo completo / filtros")
        filtros.pack(fill='x', padx=10, pady=4)
        ttk.Label(filtros, text="Género:").pack(side='left', padx=(5, 2), pady=6)
        self.cmb_f_genero = ttk.Combobox(filtros, values=["(todos)"], state="readonly", width=16)
        self.cmb_f_genero.set("(todos)")
        self.cmb_f_genero.pack(side='left', padx=2)
        ttk.Label(filtros, text="Año desde:").pack(side='left', padx=(12, 2))
        self.ent_f_anio_min = ttk.Entry(filtros, width=7)
        self.ent_f_anio_min.pack(side='left')
        ttk.Label(filtros, text="hasta:").pack(side='left', padx=(6, 2))
        self.ent_f_anio_max = ttk.Entry(filtros, width=7)
        self.ent_f_anio_max.pack(side='left')
        ttk.Label(filtros, text="Disponibilidad:").pack(side='left', padx=(12, 2))
        self.cmb_f_disp = ttk.Combobox(filtros, values=["(todos)", "Disponibles", "Prestados"], state="readonly", width=12)
        self.cmb_f_disp.set("(todos)")
        self.cmb_f_disp.pack(side='left', padx=2)
        ttk.Button(filtros, text="Aplicar", command=self.evento_mostrar_todos_libros).pack(side='left', padx=(12, 4))
        ttk.Button(filtros, text="Ver todo", command=self.evento_quitar_filtros).pack(side='left', padx=4)
        self.lbl_estado_libros = ttk.Label(filtros, text="", foreground="gray")
        self.lbl_estado_libros.pack(side='right', padx=8)

        cuerpo = ttk.Frame(self.tab_libros)
        cuerpo.pack(fill='both', expand=True, padx=10, pady=(4, 10))

        columnas = [("id", "ID", 80, 'center'), ("titulo", "Título", 280, 'w'), ("autor", "Autor", 180, 'w'),
                    ("anio", "Año", 60, 'center'), ("genero", "Género", 110, 'center'),
                    ("calificacion", "Calif.", 60, 'center'), ("disponible", "Disponible", 80, 'center'),
                    ("similitud", "Similitud", 80, 'center')]
        frame_tabla, self.tree_libros = self.crear_tabla(cuerpo, columnas, selectmode='browse')
        frame_tabla.pack(side='left', fill='both', expand=True)

        # Panel de vista previa: portada (MongoDB) + sinopsis (Chroma)
        panel = ttk.LabelFrame(cuerpo, text="Vista previa", padding=8)
        panel.pack(side='right', fill='y', padx=(10, 0))
        self.lbl_prev_portada = ttk.Label(panel, text="Selecciona un libro", anchor='center', width=26)
        self.lbl_prev_portada.pack(pady=(0, 8))
        self.lbl_prev_titulo = ttk.Label(panel, text="", wraplength=220, font=("Segoe UI", 10, "bold"))
        self.lbl_prev_titulo.pack(anchor='w')
        self.txt_prev_sinopsis = tk.Text(panel, width=30, height=12, wrap='word', relief='flat',
                                         background=ttk.Style().lookup('TFrame', 'background'))
        self.txt_prev_sinopsis.pack(fill='both', expand=True)
        self.txt_prev_sinopsis.configure(state='disabled')

        self.tree_libros.bind("<<TreeviewSelect>>", lambda e: self.actualizar_preview_libro())

        def al_doble_clic_libro(event):
            if self.tree_libros.identify_row(event.y):
                self.evento_modificar_libro()
        self.tree_libros.bind("<Double-1>", al_doble_clic_libro)

    def id_libro_seleccionado(self):
        sel = self.tree_libros.selection()
        return str(self.tree_libros.item(sel[0])['values'][0]) if sel else None

    def actualizar_preview_libro(self):
        id_lib = self.id_libro_seleccionado()
        if not id_lib:
            return
        ok, libro = self.ejecutar(lambda: bd.obtener_libro(id_lib))
        if not ok or not libro:
            return
        mostrar_imagen(self.lbl_prev_portada, libro.get("portada"), TAM_PREVIEW_PORTADA, "Sin portada")
        self.lbl_prev_titulo.configure(text=f"{libro['titulo']}\n{libro['autor']} ({libro['anio']})")
        self.txt_prev_sinopsis.configure(state='normal')
        self.txt_prev_sinopsis.delete("1.0", tk.END)
        self.txt_prev_sinopsis.insert("1.0", bd.obtener_sinopsis(id_lib))
        self.txt_prev_sinopsis.configure(state='disabled')

    def abrir_form_libro(self, libro_data=None):
        editando = libro_data is not None
        ventana = tk.Toplevel(self.root)
        ventana.title("Modificar Libro" if editando else "Alta de Libro Nuevo")
        ventana.resizable(False, False)
        ventana.grab_set()

        contenedor = ttk.Frame(ventana)
        contenedor.pack(fill='both', expand=True, padx=20, pady=(20, 10))
        frame = ttk.LabelFrame(contenedor, text="Datos del Libro", padding=15)
        frame.pack(side='left', fill='both', expand=True)

        vars_libro = {}
        campos = [
            ("ID*:", "id"), ("ISBN:", "isbn"), ("Título*:", "titulo"),
            ("Autor*:", "autor"), ("Año*:", "anio"), ("Editorial:", "editorial"),
            ("Género*:", "genero", bd.generos_libro()),
            ("Tema*:", "tema"), ("Idioma:", "idioma", config.IDIOMAS),
            ("Tipo de Pasta:", "pasta", config.PASTAS),
            ("Páginas:", "paginas"), ("Calificación (0-5):", "calificacion"),
        ]
        for i, item in enumerate(campos):
            fila, columna = divmod(i, 2)
            columna *= 2
            ttk.Label(frame, text=item[0]).grid(row=fila, column=columna, sticky='e', padx=5, pady=8)
            if len(item) == 3:
                # Género: se puede elegir de la lista o escribir uno nuevo
                w = ttk.Combobox(frame, values=item[2], width=22,
                                 state="normal" if item[1] == "genero" else "readonly")
            else:
                w = ttk.Entry(frame, width=25)
            w.grid(row=fila, column=columna + 1, padx=5, pady=8, sticky='w')
            vars_libro[item[1]] = w
            # En MongoDB el id del libro se guarda como _id
            valor = libro_data.get("_id" if item[1] == "id" else item[1]) if editando else None
            if valor is not None:
                w.set(valor) if isinstance(w, ttk.Combobox) else w.insert(0, str(valor))

        if not editando:
            vars_libro["id"].insert(0, bd.siguiente_id_libro())
            vars_libro["idioma"].set("es")
        vars_libro["id"].configure(state='disabled')

        fila = (len(campos) + 1) // 2
        var_disponible = tk.BooleanVar(value=libro_data["disponible"] if editando else True)
        if editando:
            # La disponibilidad la controlan los préstamos (transacción), no este formulario
            estado = "Disponible" if libro_data["disponible"] else "Prestado (se libera al registrar la devolución)"
            ttk.Label(frame, text="Estado:").grid(row=fila, column=0, sticky='e', padx=5, pady=8)
            ttk.Label(frame, text=estado).grid(row=fila, column=1, columnspan=3, sticky='w', padx=5)
        else:
            ttk.Checkbutton(frame, text="Disponible", variable=var_disponible).grid(row=fila, column=1, sticky='w', padx=5)

        fila += 1
        ttk.Label(frame, text="Sinopsis*:").grid(row=fila, column=0, sticky='ne', padx=5, pady=8)
        txt_sinopsis = tk.Text(frame, height=7, width=62, wrap="word")
        txt_sinopsis.grid(row=fila, column=1, columnspan=3, padx=5, pady=8, sticky='w')
        sinopsis_original = bd.obtener_sinopsis(libro_data["_id"]) if editando else ""
        txt_sinopsis.insert("1.0", sinopsis_original)

        # --- Portada ---
        frame_portada = ttk.LabelFrame(contenedor, text="Portada", padding=10)
        frame_portada.pack(side='right', fill='y', padx=(15, 0))
        lbl_portada = ttk.Label(frame_portada, text="Sin portada", anchor='center', width=24)
        lbl_portada.pack(pady=(0, 10))
        estado_portada = {"datos": libro_data.get("portada") if editando else None, "cambio": False}
        mostrar_imagen(lbl_portada, estado_portada["datos"], TAM_PREVIEW_PORTADA, "Sin portada")

        def elegir_portada():
            ruta = filedialog.askopenfilename(parent=ventana, title="Selecciona la portada",
                                              filetypes=imagenes.TIPOS_ARCHIVO)
            if not ruta:
                return
            ok, datos = self.ejecutar(lambda: imagenes.preparar_portada(ruta), ventana)
            if ok:
                estado_portada.update(datos=datos, cambio=True)
                mostrar_imagen(lbl_portada, datos, TAM_PREVIEW_PORTADA, "Sin portada")

        def quitar_portada():
            estado_portada.update(datos=None, cambio=True)
            mostrar_imagen(lbl_portada, None, TAM_PREVIEW_PORTADA, "Sin portada")

        ttk.Button(frame_portada, text="🖼️ Seleccionar imagen", command=elegir_portada).pack(fill='x', pady=2)
        ttk.Button(frame_portada, text="Quitar", command=quitar_portada).pack(fill='x', pady=2)

        def guardar():
            datos = {k: w.get() for k, w in vars_libro.items()}
            datos["disponible"] = var_disponible.get()
            sinopsis = txt_sinopsis.get("1.0", tk.END).strip()
            if not sinopsis:
                messagebox.showerror("Campos incompletos", "La sinopsis es obligatoria.", parent=ventana)
                return

            def operacion():
                doc = bd.preparar_libro(datos["id"], datos)
                if editando:
                    portada = estado_portada["datos"] if estado_portada["cambio"] else bd.PORTADA_SIN_CAMBIO
                    return bd.actualizar_libro(doc, sinopsis, portada)
                bd.crear_libro(doc, sinopsis, estado_portada["datos"])
                return True

            ok, _ = self.ejecutar(operacion, ventana, ocupado=True)
            if not ok:
                return
            messagebox.showinfo("Éxito", "Libro guardado con éxito.", parent=ventana)
            self.evento_mostrar_todos_libros()
            ventana.destroy()

        def limpiar():
            for k, w in vars_libro.items():
                if k != "id":
                    w.set('') if isinstance(w, ttk.Combobox) else w.delete(0, tk.END)
            txt_sinopsis.delete("1.0", tk.END)

        frame_botones = ttk.Frame(ventana)
        frame_botones.pack(fill="x", padx=20, pady=(0, 20))
        ttk.Button(frame_botones, text="Cancelar", command=ventana.destroy).pack(side="right", padx=5)
        ttk.Button(frame_botones, text="💾 Guardar", command=guardar).pack(side="right", padx=5)
        ttk.Button(frame_botones, text="Limpiar", command=limpiar).pack(side="right", padx=5)

    # --- Eventos de libros ---
    def _pintar_libros(self, lista, con_similitud=False):
        self.limpiar_treeview(self.tree_libros)
        for lib in lista:
            self.tree_libros.insert("", tk.END, values=(
                lib["_id"], lib.get("titulo", ""), lib.get("autor", ""), lib.get("anio", ""),
                lib.get("genero", ""), lib.get("calificacion", ""),
                "SÍ" if lib.get("disponible") else "NO",
                f"{lib['similitud']:.3f}" if con_similitud else ""))

    def evento_quitar_filtros(self):
        self.cmb_f_genero.set("(todos)")
        self.cmb_f_disp.set("(todos)")
        self.ent_f_anio_min.delete(0, tk.END)
        self.ent_f_anio_max.delete(0, tk.END)
        self.evento_mostrar_todos_libros()

    def evento_mostrar_todos_libros(self):
        genero = self.cmb_f_genero.get()
        disp = self.cmb_f_disp.get()
        try:
            anio_min = int(self.ent_f_anio_min.get()) if self.ent_f_anio_min.get().strip() else None
            anio_max = int(self.ent_f_anio_max.get()) if self.ent_f_anio_max.get().strip() else None
        except ValueError:
            messagebox.showerror("Filtro inválido", "El año debe ser un número entero.")
            return
        ok, lista = self.ejecutar(lambda: bd.listar_libros(
            genero=None if genero == "(todos)" else genero, anio_min=anio_min, anio_max=anio_max,
            disponible={"Disponibles": True, "Prestados": False}.get(disp)))
        if ok:
            self.cmb_f_genero.configure(values=["(todos)"] + bd.generos_libro())
            self._pintar_libros(lista)
            self.lbl_estado_libros.configure(text=f"{len(lista)} libro(s) en el catálogo")

    def evento_buscar_libro(self):
        texto = self.ent_buscar_libro.get().strip()
        if not texto:
            messagebox.showwarning("Atención", "Escribe de qué trata el libro que buscas.")
            return
        ok, resultados = self.ejecutar(lambda: bd.buscar_libro_semantico(texto), ocupado=True)
        if not ok:
            return
        if not resultados:
            messagebox.showinfo("Sin resultados", "No hay libros con sinopsis en el catálogo.")
            return
        self._pintar_libros(resultados, con_similitud=True)
        self.lbl_estado_libros.configure(text=f"Búsqueda semántica: {len(resultados)} más parecidos")

    def evento_modificar_libro(self):
        id_lib = self.id_libro_seleccionado()
        if not id_lib:
            messagebox.showinfo("Selecciona un libro", "Busca el libro y selecciónalo en la tabla.")
            return
        ok, datos = self.ejecutar(lambda: bd.obtener_libro(id_lib))
        if ok and datos:
            self.abrir_form_libro(datos)

    def evento_borrar_libro(self):
        id_lib = self.id_libro_seleccionado()
        if not id_lib:
            messagebox.showinfo("Selecciona un libro", "Busca el libro y selecciónalo en la tabla.")
            return
        titulo = self.tree_libros.item(self.tree_libros.selection()[0])['values'][1]
        if messagebox.askyesno("Confirmar", f"¿Borrar '{titulo}' ({id_lib}) del catálogo?"):
            ok, _ = self.ejecutar(lambda: bd.borrar_libro(id_lib))
            if ok:
                self.evento_mostrar_todos_libros()

    def evento_carga_lote_libros(self):
        archivo = filedialog.askopenfilename(title="Archivo de carga por lote",
                                             filetypes=[("CSV", "*.csv")])
        if not archivo:
            return
        carpeta = os.path.dirname(archivo)

        def portada_de_fila(fila):
            # Columna opcional 'portada': ruta de imagen relativa al CSV
            ruta = (fila.get("portada") or "").strip()
            if not ruta:
                return None
            ruta = ruta if os.path.isabs(ruta) else os.path.join(carpeta, ruta)
            return imagenes.preparar_portada(ruta) if os.path.exists(ruta) else None

        def operacion():
            with open(archivo, encoding='utf-8-sig', newline='') as f:
                filas = list(csv.DictReader(f))
            return bd.cargar_lote(filas, portada_de_fila)

        ok, resultado = self.ejecutar(operacion, ocupado=True)
        if not ok:
            return
        cargados, errores = resultado
        mensaje = f"Se cargaron {cargados} libros al catálogo."
        if errores:
            mensaje += "\n\nFilas con error (no se cargaron):\n" + "\n".join(errores[:15])
        (messagebox.showwarning if errores else messagebox.showinfo)("Carga por lote", mensaje)
        self.evento_mostrar_todos_libros()

    # =========================================================
    # TAB 2: PERSONAS
    # =========================================================
    def construir_tab_personas(self):
        frame_botones = ttk.Frame(self.tab_personas)
        frame_botones.pack(side="top", fill="x", padx=10, pady=10)
        ttk.Button(frame_botones, text="➕ Registrar Persona", command=self.evento_registrar_persona).pack(side="left", padx=5)
        ttk.Button(frame_botones, text="✏️ Modificar Datos", command=self.evento_modificar_persona).pack(side="left", padx=5)
        ttk.Button(frame_botones, text="🔄 Refrescar Catálogo", command=self.evento_mostrar_todas_personas).pack(side="left", padx=5)
        ttk.Button(frame_botones, text="📚 Ver con Préstamos",
                   command=lambda: self.notebook.select(self.tab_prestamos)).pack(side="left", padx=5)
        ttk.Button(frame_botones, text="📄 Aviso de Privacidad",
                   command=lambda: self.mostrar_aviso_privacidad(solo_lectura=True)).pack(side="right", padx=5)

        cuerpo = ttk.Frame(self.tab_personas)
        cuerpo.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        columnas = [("id", "ID", 70, "center"), ("nombre", "Nombre Completo", 280, "w"),
                    ("edad", "Edad", 60, "center"), ("correo", "Correo", 240, "w"),
                    ("telefono", "Teléfono", 120, "center"), ("tipo", "Tipo de Usuario", 120, "center")]
        frame_tabla, self.tree_personas = self.crear_tabla(cuerpo, columnas, selectmode="browse")
        frame_tabla.pack(side='left', fill='both', expand=True)

        panel = ttk.LabelFrame(cuerpo, text="Fotografía", padding=8)
        panel.pack(side='right', fill='y', padx=(10, 0))
        self.lbl_prev_foto = ttk.Label(panel, text="Selecciona una persona", anchor='center', width=22)
        self.lbl_prev_foto.pack()

        def al_seleccionar(event):
            sel = self.tree_personas.selection()
            if sel:
                id_per = str(self.tree_personas.item(sel[0])['values'][0])
                ok, p = self.ejecutar(lambda: bd.obtener_persona(id_per))
                if ok and p:
                    mostrar_imagen(self.lbl_prev_foto, p.get("foto"), TAM_PREVIEW_FOTO, "Sin fotografía")
        self.tree_personas.bind("<<TreeviewSelect>>", al_seleccionar)

        def al_doble_clic_persona(event):
            if self.tree_personas.identify_row(event.y):
                self.evento_modificar_persona()
        self.tree_personas.bind("<Double-1>", al_doble_clic_persona)

    def mostrar_aviso_privacidad(self, solo_lectura=False):
        """Muestra el aviso. Regresa True solo si la persona eligió 'Acepto'."""
        ventana = tk.Toplevel(self.root)
        ventana.title("Aviso de Privacidad — LFPDPPP")
        ventana.geometry("700x560")
        ventana.grab_set()
        texto = tk.Text(ventana, wrap="word", padx=12, pady=12)
        texto.insert("1.0", AVISO_PRIVACIDAD)
        texto.configure(state="disabled")
        texto.pack(fill="both", expand=True, padx=10, pady=(10, 5))
        resultado = {"acepta": False}
        botones = ttk.Frame(ventana)
        botones.pack(fill="x", padx=10, pady=10)
        if solo_lectura:
            ttk.Button(botones, text="Cerrar", command=ventana.destroy).pack(side="right")
        else:
            def aceptar():
                resultado["acepta"] = True
                ventana.destroy()
            ttk.Button(botones, text="No acepto", command=ventana.destroy).pack(side="right", padx=5)
            ttk.Button(botones, text="✔ Acepto", command=aceptar).pack(side="right", padx=5)
        self.root.wait_window(ventana)
        return resultado["acepta"]

    def evento_registrar_persona(self):
        # El aviso se muestra ANTES de capturar cualquier dato personal
        if self.mostrar_aviso_privacidad():
            self.abrir_form_persona()
        else:
            messagebox.showinfo("Aviso de privacidad",
                                "Sin aceptar el aviso de privacidad no es posible registrar datos personales.")

    def abrir_form_persona(self, persona_data=None):
        editando = persona_data is not None
        ventana = tk.Toplevel(self.root)
        ventana.title("Modificar Persona" if editando else "Registro de Persona Nueva")
        ventana.resizable(False, False)
        ventana.grab_set()

        vars_per = {}
        superior = ttk.Frame(ventana)
        superior.pack(fill="x", padx=15, pady=(10, 0))

        izquierda = ttk.Frame(superior)
        izquierda.pack(side="left", fill="both", expand=True)
        frame_id = ttk.Frame(izquierda)
        frame_id.pack(fill="x")
        ttk.Label(frame_id, text="ID / Matrícula*:").pack(side='left', padx=5)
        vars_per["id"] = ttk.Entry(frame_id, width=25)
        vars_per["id"].pack(side='left', padx=5)
        vars_per["id"].insert(0, persona_data["_id"] if editando else bd.siguiente_id_persona())
        vars_per["id"].configure(state='disabled')

        def entrada(padre, clave, etiqueta, fila, col, ancho=22, valores=None):
            ttk.Label(padre, text=etiqueta).grid(row=fila, column=col, padx=5, pady=8, sticky="e")
            if valores:
                w = ttk.Combobox(padre, values=valores, state="readonly", width=ancho - 3)
            else:
                w = ttk.Entry(padre, width=ancho)
            w.grid(row=fila, column=col + 1, padx=5, pady=8, sticky="w")
            vars_per[clave] = w

        fp = ttk.LabelFrame(izquierda, text="Datos Personales")
        fp.pack(fill="x", pady=10)
        entrada(fp, "nombre", "Nombre(s)*:", 0, 0)
        entrada(fp, "apellido_paterno", "Ap. Paterno*:", 0, 2, 18)
        entrada(fp, "apellido_materno", "Ap. Materno:", 1, 2, 18)
        entrada(fp, "fecha_nacimiento", "Fecha Nac. (YYYY-MM-DD)*:", 1, 0)
        entrada(fp, "genero", "Género*:", 2, 0, valores=config.GENEROS_PERSONA)

        # Fotografía (se cifra antes de guardarse en MongoDB)
        frame_foto = ttk.LabelFrame(superior, text="Fotografía", padding=8)
        frame_foto.pack(side="right", fill="y", padx=(15, 0), pady=(0, 10))
        lbl_foto = ttk.Label(frame_foto, text="Sin fotografía", anchor="center", width=20)
        lbl_foto.pack(pady=(0, 8))
        estado_foto = {"datos": persona_data.get("foto") if editando else None}
        mostrar_imagen(lbl_foto, estado_foto["datos"], TAM_PREVIEW_FOTO, "Sin fotografía")

        def elegir_foto():
            ruta = filedialog.askopenfilename(parent=ventana, title="Selecciona la fotografía",
                                              filetypes=imagenes.TIPOS_ARCHIVO)
            if ruta:
                ok, datos = self.ejecutar(lambda: imagenes.preparar_foto(ruta), ventana)
                if ok:
                    estado_foto["datos"] = datos
                    mostrar_imagen(lbl_foto, datos, TAM_PREVIEW_FOTO, "Sin fotografía")

        def quitar_foto():
            estado_foto["datos"] = None
            mostrar_imagen(lbl_foto, None, TAM_PREVIEW_FOTO, "Sin fotografía")

        ttk.Button(frame_foto, text="📷 Seleccionar", command=elegir_foto).pack(fill="x", pady=2)
        ttk.Button(frame_foto, text="Quitar", command=quitar_foto).pack(fill="x", pady=2)

        fc = ttk.LabelFrame(ventana, text="Contacto")
        fc.pack(fill="x", padx=15, pady=10)
        entrada(fc, "correo", "Correo Electrónico*:", 0, 0, 35)
        entrada(fc, "telefono", "Teléfono (10 dígitos)*:", 0, 2)

        fd = ttk.LabelFrame(ventana, text="Dirección")
        fd.pack(fill="x", padx=15, pady=10)
        entrada(fd, "calle_numero", "Calle y Número:", 0, 0)
        entrada(fd, "colonia", "Colonia:", 0, 2, 20)
        entrada(fd, "ciudad", "Ciudad:", 1, 0)
        entrada(fd, "codigo_postal", "C.P.*:", 1, 2, 20)
        entrada(fd, "estado", "Estado*:", 1, 4, 20, config.ESTADOS_MEXICO)

        fpf = ttk.LabelFrame(ventana, text="Perfil Institucional")
        fpf.pack(fill="x", padx=15, pady=10)
        entrada(fpf, "ocupacion", "Ocupación*:", 0, 0, 22, config.OCUPACIONES)
        entrada(fpf, "tipo_usuario", "Tipo Usuario*:", 0, 2, 22, config.TIPOS_USUARIO)

        if editando:
            for k, w in vars_per.items():
                valor = persona_data.get(k)
                if k != "id" and valor:
                    w.set(valor) if isinstance(w, ttk.Combobox) else w.insert(0, valor)

        frame_acciones = ttk.Frame(ventana)
        frame_acciones.pack(fill="x", padx=15, pady=15)
        var_priv = tk.BooleanVar(value=True)  # ya se aceptó en la ventana del aviso
        ttk.Checkbutton(frame_acciones, variable=var_priv,
                        text="Acepto el Aviso de Privacidad (LFPDPPP) para el tratamiento y cifrado de mis datos*"
                        ).pack(side="top", pady=(0, 15))

        def guardar():
            datos = {k: w.get().strip() for k, w in vars_per.items()}
            obligatorios = ["nombre", "apellido_paterno", "fecha_nacimiento", "genero", "correo",
                            "telefono", "estado", "codigo_postal", "ocupacion", "tipo_usuario"]
            if not all(datos[k] for k in obligatorios):
                messagebox.showerror("Campos Incompletos", "Llena todos los campos marcados con asterisco (*).", parent=ventana)
                return
            try:
                nac = datetime.date.fromisoformat(datos["fecha_nacimiento"])
                if len(datos["fecha_nacimiento"]) != 10 or nac > datetime.date.today():
                    raise ValueError
            except ValueError:
                messagebox.showerror("Error de Formato", "La fecha de nacimiento debe ser una fecha válida YYYY-MM-DD.", parent=ventana)
                return
            if not (datos["codigo_postal"].isdigit() and len(datos["codigo_postal"]) == 5):
                messagebox.showerror("Error de Formato", "El Código Postal debe tener exactamente 5 dígitos.", parent=ventana)
                return
            if not (datos["telefono"].isdigit() and len(datos["telefono"]) == 10):
                messagebox.showerror("Error de Formato", "El teléfono debe tener exactamente 10 dígitos.", parent=ventana)
                return
            correo = datos["correo"]
            if "@" not in correo or "." not in correo.split("@")[-1]:
                messagebox.showerror("Error de Formato", "Ingresa un correo válido (con '@' y un punto después).", parent=ventana)
                return
            if not var_priv.get():
                messagebox.showerror("Aviso de privacidad", "Debe aceptar el Aviso de Privacidad.", parent=ventana)
                return

            datos["_id"] = datos.pop("id")
            datos["acepta_aviso_privacidad"] = True
            datos["foto"] = estado_foto["datos"]
            ok, _ = self.ejecutar(lambda: bd.guardar_persona(datos), ventana)
            if ok:
                messagebox.showinfo("Éxito", "Persona guardada con éxito.", parent=ventana)
                self.evento_mostrar_todas_personas()
                self.evento_mostrar_personas_prestamos()
                ventana.destroy()

        def limpiar():
            for k, w in vars_per.items():
                if k != "id":
                    w.set('') if isinstance(w, ttk.Combobox) else w.delete(0, tk.END)
            quitar_foto()

        ttk.Button(frame_acciones, text="Limpiar", command=limpiar).pack(side="right", padx=5)
        ttk.Button(frame_acciones, text="❌ Cancelar", command=ventana.destroy).pack(side="right", padx=5)
        ttk.Button(frame_acciones, text="💾 Guardar Persona", command=guardar).pack(side="right", padx=5)

    def evento_mostrar_todas_personas(self):
        ok, lista = self.ejecutar(bd.listar_personas)
        if not ok:
            return
        self.limpiar_treeview(self.tree_personas)
        for p in lista:
            edad = bd.calcular_edad(p.get("fecha_nacimiento"))
            self.tree_personas.insert("", tk.END, values=(
                p["_id"], bd.nombre_completo(p), edad if edad is not None else "",
                p.get("correo", ""), p.get("telefono", ""), p.get("tipo_usuario", "")))

    def evento_modificar_persona(self):
        sel = self.tree_personas.selection()
        if not sel:
            messagebox.showinfo("Selecciona una persona", "Selecciona una persona en la tabla.")
            return
        id_per = str(self.tree_personas.item(sel[0])['values'][0])
        ok, datos = self.ejecutar(lambda: bd.obtener_persona(id_per))
        if ok and datos:
            self.abrir_form_persona(datos)

    # =========================================================
    # TAB 3: PRÉSTAMOS
    # =========================================================
    def construir_tab_prestamos(self):
        frame = ttk.LabelFrame(self.tab_prestamos, text="Personas con préstamos activos (agregación $lookup)")
        frame.pack(fill="both", expand=True, padx=10, pady=10)

        barra = ttk.Frame(frame)
        barra.pack(side="top", fill="x", padx=10, pady=5)
        ttk.Button(barra, text="☑ Registrar Préstamo", command=self.abrir_ventana_prestamo).pack(side="left", padx=5)
        ttk.Button(barra, text="↩ Registrar Devolución", command=self.abrir_ventana_devolucion).pack(side="left", padx=5)
        ttk.Button(barra, text="🔄 Actualizar", command=self.evento_mostrar_personas_prestamos).pack(side="right")

        columnas = [("usuario", "ID", 70, "center"), ("nombre", "Nombre", 230, "w"),
                    ("tipo", "Tipo", 90, "center"), ("total", "Libros", 60, "center"),
                    ("libros", "Libros prestados", 480, "w"), ("fecha", "Desde", 130, "center")]
        frame_tabla, self.tabla_prestamos = self.crear_tabla(frame, columnas, selectmode="browse")
        frame_tabla.pack(fill="both", expand=True, padx=10, pady=10)

        def al_doble_clic_prestamo(event):
            fila = self.tabla_prestamos.identify_row(event.y)
            if fila:
                self.abrir_detalle_prestamo(str(self.tabla_prestamos.item(fila)['values'][0]))
        self.tabla_prestamos.bind("<Double-1>", al_doble_clic_prestamo)

    def evento_mostrar_personas_prestamos(self):
        ok, lista = self.ejecutar(bd.personas_con_prestamos)
        if not ok:
            return
        self.limpiar_treeview(self.tabla_prestamos)
        for r in lista:
            self.tabla_prestamos.insert("", tk.END, values=(
                r["id"], r["nombre"], r["tipo_usuario"], r["total"], " | ".join(r["libros"]),
                r["fecha"].strftime("%Y-%m-%d %H:%M") if r["fecha"] else ""))

    def abrir_ventana_prestamo(self, id_usuario=""):
        """Préstamo con el cursor: se elige la persona de una lista y se marcan los libros con clic."""
        ventana = tk.Toplevel(self.root)
        ventana.title("Registrar Préstamo")
        ventana.geometry("1100x620")
        ventana.minsize(900, 500)
        ventana.grab_set()

        limite = config.LIMITE_PRESTAMOS
        activos = bd.prestamos_activos_por_persona()
        personas = [{"id": p["_id"], "nombre": bd.nombre_completo(p), "tipo": p.get("tipo_usuario", ""),
                     "activos": activos.get(p["_id"], 0)} for p in bd.listar_personas()]
        libros = {l["_id"]: l for l in bd.listar_libros(disponible=True)}
        # libros: en el orden en que se marcaron; resultados: ids de la búsqueda (None = todos)
        estado = {"persona": None, "libros": [], "resultados": None}

        def cupo():
            p = next((x for x in personas if x["id"] == estado["persona"]), None)
            return limite - p["activos"] if p else limite

        cuerpo = ttk.Frame(ventana)
        cuerpo.pack(fill="both", expand=True, padx=15, pady=(15, 5))
        cuerpo.columnconfigure(0, weight=2)
        cuerpo.columnconfigure(1, weight=3)
        cuerpo.rowconfigure(0, weight=1)

        # ---------- 1. Persona ----------
        f_per = ttk.LabelFrame(cuerpo, text="1. Elige a la persona", padding=8)
        f_per.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        frame_t, tree_per = self.crear_tabla(f_per, [("id", "ID", 40, "center"), ("nombre", "Nombre", 190, "w"),
                                                      ("tipo", "Tipo", 70, "center"),
                                                      ("prestamos", "Préstamos", 75, "center")],
                                             selectmode="browse")
        frame_t.pack(fill="both", expand=True)
        tree_per.tag_configure("lleno", foreground="gray")

        # ---------- 2. Libros ----------
        f_lib = ttk.LabelFrame(cuerpo, text=f"2. Haz clic en los libros que se lleva (máximo {limite})", padding=8)
        f_lib.grid(row=0, column=1, sticky="nsew")
        fila = ttk.Frame(f_lib)
        fila.pack(fill="x", pady=(0, 6))
        ttk.Label(fila, text="Describe de qué trata:").pack(side="left")
        ent_lib = ttk.Entry(fila)
        ent_lib.pack(side="left", fill="x", expand=True, padx=5)
        ttk.Button(fila, text="🔍 Buscar", command=lambda: buscar_libros()).pack(side="left", padx=(0, 4))
        ttk.Button(fila, text="Ver todos", command=lambda: ver_todos()).pack(side="left")
        frame_t, tree_lib = self.crear_tabla(f_lib, [("marca", "", 30, "center"), ("id", "ID", 65, "center"),
                                                      ("titulo", "Título", 240, "w"), ("autor", "Autor", 150, "w"),
                                                      ("genero", "Género", 105, "center")],
                                             selectmode="none")
        frame_t.pack(fill="both", expand=True)
        tree_lib.tag_configure("marcado", background="#cfe3ff")

        # ---------- Resumen y botones ----------
        lbl_resumen = ttk.Label(ventana, text="", wraplength=1000, justify="left")
        lbl_resumen.pack(fill="x", padx=15, pady=(6, 0))
        botones = ttk.Frame(ventana)
        botones.pack(fill="x", padx=15, pady=(6, 15))
        ttk.Button(botones, text="Cancelar", command=ventana.destroy).pack(side="right", padx=5)
        btn_confirmar = ttk.Button(botones, text="☑ Confirmar Préstamo", state="disabled")
        btn_confirmar.pack(side="right", padx=5)
        ttk.Button(botones, text="Desmarcar libros", command=lambda: desmarcar_todo()).pack(side="right", padx=5)

        def pintar_personas():
            self.limpiar_treeview(tree_per)
            for p in personas:
                tree_per.insert("", tk.END, iid=p["id"], values=(p["id"], p["nombre"], p["tipo"],
                                                                 f"{p['activos']} de {limite}"),
                                tags=("lleno",) if p["activos"] >= limite else ())
            if estado["persona"] and tree_per.exists(estado["persona"]):
                tree_per.selection_set(estado["persona"])
                tree_per.see(estado["persona"])

        def pintar_libros():
            self.limpiar_treeview(tree_lib)
            if estado["resultados"] is None:
                orden = list(libros)
            else:
                # Los ya marcados se quedan arriba aunque no salgan en la búsqueda
                orden = [i for i in estado["libros"] if i not in estado["resultados"]] + estado["resultados"]
            for id_lib in orden:
                l = libros[id_lib]
                marcado = id_lib in estado["libros"]
                tree_lib.insert("", tk.END, iid=id_lib, tags=("marcado",) if marcado else (),
                                values=("☑" if marcado else "☐", id_lib, l["titulo"], l["autor"], l.get("genero", "")))

        def actualizar_resumen(aviso=""):
            p = next((x for x in personas if x["id"] == estado["persona"]), None)
            n = len(estado["libros"])
            if not p:
                texto = "Persona: (ninguna seleccionada)"
            elif cupo() <= 0:
                texto = f"Persona: {p['nombre']} — ya tiene {limite} libros prestados; debe devolver alguno antes."
            elif p["activos"] == 0:
                texto = f"Persona: {p['nombre']} — no tiene libros prestados; puede llevar hasta {cupo()}."
            else:
                texto = f"Persona: {p['nombre']} — tiene {p['activos']} prestado(s); puede llevar {cupo()} más."
            titulos = ", ".join(libros[i]["titulo"] for i in estado["libros"]) or "(ninguno)"
            texto += f"\nLibros seleccionados ({n}): {titulos}"
            if aviso:
                texto += f"\n⚠ {aviso}"
            excede = p is not None and n > cupo()
            lbl_resumen.configure(text=texto, foreground="#b00020" if (aviso or excede or (p and cupo() <= 0)) else "")
            btn_confirmar.configure(state="normal" if p and 1 <= n <= cupo() else "disabled")

        def al_elegir_persona(event=None):
            sel = tree_per.selection()
            estado["persona"] = sel[0] if sel else None
            aviso = ""
            if estado["persona"] and len(estado["libros"]) > cupo():
                aviso = f"Esta persona solo puede llevar {max(cupo(), 0)} libro(s); desmarca los que sobran."
            actualizar_resumen(aviso)

        def alternar_libro(id_lib):
            if id_lib in estado["libros"]:
                estado["libros"].remove(id_lib)
            elif estado["persona"] and cupo() <= 0:
                ventana.bell()  # el resumen ya explica que debe devolver alguno
                return
            elif len(estado["libros"]) >= cupo():
                ventana.bell()
                actualizar_resumen(f"Solo puede llevar {cupo()} libro(s); desmarca uno para cambiarlo."
                                   if estado["persona"] else f"Máximo {limite} libros por persona.")
                return
            else:
                estado["libros"].append(id_lib)
            marcado = id_lib in estado["libros"]
            tree_lib.item(id_lib, tags=("marcado",) if marcado else (),
                          values=("☑" if marcado else "☐", *tree_lib.item(id_lib, "values")[1:]))
            actualizar_resumen()

        def al_clic_libro(event):
            fila_id = tree_lib.identify_row(event.y)
            if fila_id:
                tree_lib.focus(fila_id)
                alternar_libro(fila_id)

        def buscar_libros():
            texto = ent_lib.get().strip()
            if not texto:
                ver_todos()
                return
            ok, encontrados = self.ejecutar(lambda: bd.buscar_disponibles_semantico(texto), ventana, ocupado=True)
            if ok:
                estado["resultados"] = [d["_id"] for d in encontrados if d["_id"] in libros]
                pintar_libros()
                f_lib.configure(text=f"2. Haz clic en los libros que se lleva (máximo {limite}) — "
                                     f"{len(estado['resultados'])} más parecidos a \"{texto}\"")

        def ver_todos():
            ent_lib.delete(0, tk.END)
            estado["resultados"] = None
            pintar_libros()
            f_lib.configure(text=f"2. Haz clic en los libros que se lleva (máximo {limite})")

        def desmarcar_todo():
            estado["libros"].clear()
            pintar_libros()
            actualizar_resumen()

        def confirmar():
            ids = list(estado["libros"])
            ok, msj = self.ejecutar(lambda: bd.realizar_prestamo(estado["persona"], ids), ventana)
            if ok:
                titulos = "\n".join(f"• {libros[i]['titulo']}" for i in ids)
                messagebox.showinfo("Éxito", f"{msj}\n\n{titulos}", parent=ventana)
                self.evento_mostrar_personas_prestamos()
                self.evento_mostrar_todos_libros()
                ventana.destroy()

        btn_confirmar.configure(command=confirmar)
        tree_per.bind("<<TreeviewSelect>>", al_elegir_persona)
        tree_lib.bind("<ButtonRelease-1>", al_clic_libro)
        tree_lib.bind("<space>", lambda e: tree_lib.focus() and alternar_libro(tree_lib.focus()))
        ent_lib.bind("<Return>", lambda e: buscar_libros())

        estado["persona"] = id_usuario if any(p["id"] == id_usuario for p in personas) else None
        pintar_personas()
        pintar_libros()
        actualizar_resumen()
        (ent_lib if estado["persona"] else tree_per).focus_set()

    def abrir_ventana_devolucion(self, id_usuario=""):
        ventana = tk.Toplevel(self.root)
        ventana.title("Registrar Devolución")
        ventana.geometry("520x420")
        ventana.resizable(False, False)
        ventana.grab_set()

        frame = ttk.LabelFrame(ventana, text="Datos de la Devolución", padding=10)
        frame.pack(fill="both", expand=True, padx=15, pady=15)

        ttk.Label(frame, text="Usuario*:").pack(anchor="w", pady=(5, 2))
        fila_usr = ttk.Frame(frame)
        fila_usr.pack(fill="x", pady=(0, 10))
        con_prestamo = [f"{r['id']} - {r['nombre']}" for r in bd.personas_con_prestamos()]
        cmb_usuario = ttk.Combobox(fila_usr, width=40, values=con_prestamo)
        cmb_usuario.pack(side="left")
        cmb_usuario.set(id_usuario)

        ttk.Label(frame, text="Marca los libros que se devuelven:").pack(anchor="w", pady=(10, 2))
        frame_libros = ttk.Frame(frame)
        frame_libros.pack(fill="both", expand=True)
        vars_libros = {}

        def cargar_libros(event=None):
            for w in frame_libros.winfo_children():
                w.destroy()
            vars_libros.clear()
            id_per = solo_id(cmb_usuario.get())
            if not id_per:
                return
            lista = bd.libros_prestados(id_per)
            if not lista:
                ttk.Label(frame_libros, text="Este usuario no tiene libros prestados.").pack(anchor="w")
                return
            for lib in lista:
                var = tk.BooleanVar(value=False)
                vars_libros[lib["id"]] = var
                ttk.Checkbutton(frame_libros, text=f"{lib['id']} - {lib['titulo']}  (desde {lib['fecha_prestamo']:%Y-%m-%d})",
                                variable=var).pack(anchor="w", pady=2)

        cmb_usuario.bind("<<ComboboxSelected>>", cargar_libros)
        cmb_usuario.bind("<Return>", cargar_libros)
        ttk.Button(fila_usr, text="📖 Ver libros", command=cargar_libros).pack(side="left", padx=5)

        def confirmar():
            id_per = solo_id(cmb_usuario.get())
            seleccionados = [i for i, v in vars_libros.items() if v.get()]
            if not id_per or not seleccionados:
                messagebox.showwarning("Atención", "Elige el usuario y marca al menos un libro.", parent=ventana)
                return
            ok, msj = self.ejecutar(lambda: bd.devolver_libros(id_per, seleccionados), ventana)
            self.evento_mostrar_personas_prestamos()
            self.evento_mostrar_todos_libros()
            if ok:
                messagebox.showinfo("Éxito", msj, parent=ventana)
                ventana.destroy()
            else:
                cargar_libros()

        botones = ttk.Frame(ventana)
        botones.pack(fill="x", padx=15, pady=(0, 15))
        ttk.Button(botones, text="Cancelar", command=ventana.destroy).pack(side="right", padx=5)
        ttk.Button(botones, text="↩ Confirmar Devolución", command=confirmar).pack(side="right", padx=5)
        if id_usuario:
            cargar_libros()

    def abrir_detalle_prestamo(self, id_per):
        ventana = tk.Toplevel(self.root)
        ventana.title(f"Préstamos del usuario {id_per}")
        ventana.geometry("680x440")
        ventana.grab_set()

        ok, p = self.ejecutar(lambda: bd.obtener_persona(id_per), ventana)
        superior = ttk.Frame(ventana)
        superior.pack(fill="x", padx=15, pady=(15, 5))
        frame_usr = ttk.LabelFrame(superior, text="Usuario", padding=10)
        frame_usr.pack(side="left", fill="both", expand=True)
        filas = [("ID:", id_per)]
        if ok and p:
            filas += [("Nombre:", bd.nombre_completo(p)), ("Correo:", p.get("correo", "")),
                      ("Teléfono:", p.get("telefono", "")), ("Tipo:", p.get("tipo_usuario", ""))]
        for i, (etq, valor) in enumerate(filas):
            ttk.Label(frame_usr, text=etq).grid(row=i, column=0, sticky="e", padx=5, pady=2)
            ttk.Label(frame_usr, text=valor).grid(row=i, column=1, sticky="w", padx=5, pady=2)
        lbl_foto = ttk.Label(superior, text="Sin fotografía", anchor="center", width=18)
        lbl_foto.pack(side="right", padx=(10, 0))
        mostrar_imagen(lbl_foto, p.get("foto") if p else None, (120, 120), "Sin fotografía")

        frame_lib = ttk.LabelFrame(ventana, text="Libros Prestados", padding=10)
        frame_lib.pack(fill="both", expand=True, padx=15, pady=5)
        frame_t, tabla = self.crear_tabla(frame_lib, [("id", "ID", 80, "center"), ("titulo", "Título", 260, "w"),
                                                       ("autor", "Autor", 160, "w"), ("fecha", "Desde", 110, "center")],
                                          height=4)
        frame_t.pack(fill="both", expand=True)
        for lib in bd.libros_prestados(id_per):
            tabla.insert("", tk.END, values=(lib["id"], lib["titulo"], lib["autor"],
                                             f"{lib['fecha_prestamo']:%Y-%m-%d}"))

        def ir_a_devolucion():
            ventana.destroy()
            self.abrir_ventana_devolucion(id_per)

        botones = ttk.Frame(ventana)
        botones.pack(fill="x", padx=15, pady=(5, 15))
        ttk.Button(botones, text="Cerrar", command=ventana.destroy).pack(side="right", padx=5)
        ttk.Button(botones, text="↩ Registrar Devolución", command=ir_a_devolucion).pack(side="right", padx=5)
