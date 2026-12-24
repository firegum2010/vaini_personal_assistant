import json
import os
import queue
import subprocess
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageTk

import cerebro
import prompts
import segundoplano
import seguridad

ctk.set_appearance_mode("dark")

# Paleta oscura más marcada y tonos para degradados superficiales
FONDO_ABISMO = "#080a0f"
FONDO_LATERAL_TOP = "#0c1018"
FONDO_LATERAL_BOT = "#121826"
FONDO_PANEL = "#0e121b"
FONDO_ELEVADO = "#161c2b"
FONDO_ACTIVO = "#1e273d"
ACENTO_BORDE = "#26324d"

# lo que ve el usuario  ->  el nombre interno del modo (ESTADO)
MODOS = {"General": "primero", "Voz": "segundo", "Consejos": "tercero", "Trabajo": "cuarto", "Enseñanza": "quinto"}
ETIQUETAS = {estado: etiqueta for etiqueta, estado in MODOS.items()}

# tipos de archivo que el cerebro sabe leer (los mismos de encontrar_rutas_existentes en cerebro.py)
EXTENSIONES = ("pdf", "docx", "jpg", "jpeg", "png", "bmp", "txt", "json", "py", "md", "csv")
CARPETA = os.path.dirname(os.path.abspath(__file__))


def _hex_a_rgb(color_hex):
    color_hex = color_hex.lstrip("#")
    return tuple(int(color_hex[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_a_hex(rgb):
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


class DegradadoVertical(tk.Canvas):
    """Dibuja un degradado vertical suave detrás de los widgets sin alterar la lógica."""

    def __init__(self, master, color_arriba, color_abajo, **kwargs):
        kwargs.setdefault("highlightthickness", 0)
        kwargs.setdefault("bd", 0)
        super().__init__(master, **kwargs)
        self._rgb_arriba = _hex_a_rgb(color_arriba)
        self._rgb_abajo = _hex_a_rgb(color_abajo)
        self.bind("<Configure>", self._redibujar)

    def _redibujar(self, _evento=None):
        ancho = max(self.winfo_width(), 1)
        alto = max(self.winfo_height(), 1)
        self.delete("grad")
        pasos = min(alto, 180)
        for i in range(pasos):
            t = i / max(pasos - 1, 1)
            r = int(self._rgb_arriba[0] + (self._rgb_abajo[0] - self._rgb_arriba[0]) * t)
            g = int(self._rgb_arriba[1] + (self._rgb_abajo[1] - self._rgb_arriba[1]) * t)
            b = int(self._rgb_arriba[2] + (self._rgb_abajo[2] - self._rgb_arriba[2]) * t)
            y0 = int((i / pasos) * alto)
            y1 = int(((i + 1) / pasos) * alto) + 1
            self.create_rectangle(0, y0, ancho, y1, fill=_rgb_a_hex((r, g, b)), outline="", tags="grad")
        self.tag_lower("grad")


class FormularioPerfil(ctk.CTkToplevel):
    """Ventana de Introducción (primera vez) y de Ajustes (después). Es la misma, con otro título."""

    def __init__(self, padre, datos, al_guardar, primera_vez=False, isla_activa=False):
        super().__init__(padre, fg_color=FONDO_ABISMO)
        self.datos, self.al_guardar, self.primera_vez = datos, al_guardar, primera_vez
        self.title("Bienvenido a Vaini" if primera_vez else "Ajustes")
        self.geometry("460x720" if primera_vez else "460x640")
        self.resizable(False, False)
        self.transient(padre)
        self.after(150, self.grab_set)   # bloquea la ventana de atrás hasta cerrar esta
        self.protocol("WM_DELETE_WINDOW", self._cerrar)

        cabecera = DegradadoVertical(self, FONDO_LATERAL_BOT, FONDO_ABISMO, height=92)
        cabecera.pack(fill="x")
        cabecera.pack_propagate(False)

        if primera_vez:
            ctk.CTkLabel(cabecera, text="¡Hola! Soy Vaini", fg_color=FONDO_LATERAL_BOT,
                         font=ctk.CTkFont(size=22, weight="bold")).pack(pady=(16, 2))
            ctk.CTkLabel(cabecera, text="Tu asistente: abre apps, lee archivos y páginas, y te ayuda a estudiar.\n"
                                        "Cuéntame lo básico para empezar.", fg_color=FONDO_PANEL,
                         justify="center", text_color="#9aa5b8").pack(pady=(0, 8))
        else:
            ctk.CTkLabel(cabecera, text="Ajustes", fg_color=FONDO_LATERAL_BOT,
                         font=ctk.CTkFont(size=20, weight="bold")).pack(pady=(24, 10))

        marco = ctk.CTkFrame(self, fg_color=FONDO_PANEL, corner_radius=12, border_width=1, border_color=ACENTO_BORDE)
        marco.pack(fill="x", padx=20, pady=(4, 0))
        interno = ctk.CTkFrame(marco, fg_color="transparent")
        interno.pack(fill="x", padx=14, pady=12)

        ctk.CTkLabel(interno, text="Tu nombre", anchor="w").pack(fill="x")
        self.nombre = ctk.CTkEntry(interno, fg_color=FONDO_ELEVADO, border_color=ACENTO_BORDE)
        self.nombre.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(interno, text="Tu edad", anchor="w").pack(fill="x")
        self.edad = ctk.CTkEntry(interno, fg_color=FONDO_ELEVADO, border_color=ACENTO_BORDE)
        self.edad.pack(fill="x", pady=(0, 8))

        self.ignorar_edad = ctk.CTkSwitch(interno, text="No tener en cuenta mi edad")
        self.ignorar_edad.pack(anchor="w", pady=(0, 8))

        ctk.CTkLabel(interno, text="Idioma", anchor="w").pack(fill="x")
        self.idioma = ctk.CTkSegmentedButton(interno, values=["Español", "English"],
                                             fg_color=FONDO_ELEVADO, selected_color=FONDO_ACTIVO,
                                             selected_hover_color=ACENTO_BORDE)
        self.idioma.pack(fill="x", pady=(0, 8))

        self.voz = ctk.CTkSwitch(interno, text="Vaini habla en voz alta")
        self.voz.pack(anchor="w", pady=2)
        self.mic = ctk.CTkSwitch(interno, text="Usar micrófono (botón Hablar)")
        self.mic.pack(anchor="w", pady=(2, 8))
        self.isla = ctk.CTkSwitch(interno, text="Vaini en segundo plano (di «Vaini» y aparece la isla)")
        self.isla.pack(anchor="w", pady=(2, 2))
        ctk.CTkLabel(interno, text="Arranca sola al iniciar sesión. Usa el micrófono (la voz se reconoce en Google).", anchor="w",
                     text_color="#8b95a7", font=ctk.CTkFont(size=11)).pack(fill="x", pady=(0, 8))
        self.pantalla = ctk.CTkSwitch(interno, text="La isla puede ver mi pantalla cuando la llamo")
        self.pantalla.pack(anchor="w", pady=(2, 2))
        ctk.CTkLabel(interno, text="Solo se envía a la IA si pides algo sobre la pantalla («mira esto»). Nunca se guarda.", anchor="w",
                     text_color="#8b95a7", font=ctk.CTkFont(size=11)).pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(interno, text="Clave de Gemini (API key)", anchor="w").pack(fill="x")
        self.clave = ctk.CTkEntry(interno, show="•", fg_color=FONDO_ELEVADO, border_color=ACENTO_BORDE)
        self.clave.pack(fill="x")
        ctk.CTkLabel(interno, text="Se guarda solo en tu computador (user_info.json).", anchor="w",
                     text_color="#8b95a7", font=ctk.CTkFont(size=11)).pack(fill="x", pady=(2, 0))

        self.error = ctk.CTkLabel(self, text="", text_color="#f0645c")
        self.error.pack(pady=(8, 0))
        ctk.CTkButton(self, text="Empezar" if primera_vez else "Guardar",
                      fg_color=FONDO_ACTIVO, hover_color=ACENTO_BORDE,
                      command=self._guardar).pack(pady=8)

        d = datos
        self.nombre.insert(0, d.get("name", ""))
        self.edad.insert(0, str(d.get("age", "")))
        (self.ignorar_edad.select if d.get("ignore") == "yes" else self.ignorar_edad.deselect)()
        self.idioma.set("English" if d.get("language") == "en" else "Español")
        (self.voz.select if d.get("listentovaini") == "yes" else self.voz.deselect)()
        (self.mic.select if d.get("usemicrophone") == "yes" else self.mic.deselect)()
        self.clave.insert(0, d.get("api_key", ""))
        (self.isla.select if isla_activa else self.isla.deselect)()
        (self.pantalla.deselect if d.get("verpantalla") == "no" else self.pantalla.select)()

    def _cerrar(self):
        if self.primera_vez:   # sin perfil no se puede usar: cerrar la introducción cierra la app
            self.master.destroy()
        else:
            self.destroy()

    def _guardar(self):
        nombre, clave = self.nombre.get().strip(), self.clave.get().strip()
        edad = self.edad.get().strip()
        if not nombre:
            self.error.configure(text="Escribe tu nombre."); return
        if edad and not edad.isdigit():
            self.error.configure(text="La edad debe ser un número."); return
        if not clave and not os.getenv("GEMINI_API_KEY"):
            self.error.configure(text="Falta la clave de Gemini."); return
        nuevos = {
            "name": nombre, "age": edad,
            "ignore": "yes" if self.ignorar_edad.get() else "no",
            "language": "en" if self.idioma.get() == "English" else "es",
            "listentovaini": "yes" if self.voz.get() else "no",
            "usemicrophone": "yes" if self.mic.get() else "no",
            "api_key": clave,
        }
        if self.isla.get():
            nuevos["usemicrophone"] = "yes"   # la isla necesita el micrófono
        nuevos["verpantalla"] = "yes" if self.pantalla.get() else "no"
        nuevos["background"] = "yes" if self.isla.get() else "no"
        self.destroy()
        self.al_guardar(nuevos)


class VentanaVaini(ctk.CTk):
    def __init__(self):
        super().__init__(className="vaini", fg_color=FONDO_ABISMO)   # el nombre de clase ayuda al escritorio a unir la ventana con el lanzador
        self.title("Vaini")
        self.geometry("900x700")
        self.minsize(700, 500)
        self._icono_chat = None
        self._icono_chat_tk = None
        self._poner_icono()

        # BUZÓN: los hilos de trabajo NUNCA tocan la ventana; dejan aquí lo que quieren mostrar
        # y la ventana lo recoge sola (ver _revisar_cola). Tkinter solo es seguro desde el hilo principal.
        self.cola = queue.Queue()
        self.sesion = None
        self.user_data = {}
        self.ocupado = False
        self.modo_mostrado = None   # el modo que la pantalla muestra ahora
        self.adjuntos = []          # rutas de archivos listos para mandar con el próximo mensaje
        self.formulario = None

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # ---- barra lateral con degradado oscuro marcado ----
        lateral = ctk.CTkFrame(self, width=224, corner_radius=0, fg_color=FONDO_LATERAL_TOP)
        lateral.grid(row=0, column=0, sticky="nsew")
        lateral.grid_propagate(False)   # que conserve su ancho

        degradado_lat = DegradadoVertical(lateral, FONDO_LATERAL_TOP, FONDO_LATERAL_BOT)
        degradado_lat.place(relx=0, rely=0, relwidth=1, relheight=1)

        ctk.CTkLabel(lateral, text="Vaini", anchor="w", fg_color=FONDO_LATERAL_TOP,
                     font=ctk.CTkFont(size=22, weight="bold")).pack(fill="x", padx=16, pady=(16, 6))
        ctk.CTkLabel(lateral, text="Chats", anchor="w", fg_color=FONDO_LATERAL_TOP,
                     text_color="#8b95a7").pack(fill="x", padx=16, pady=(10, 2))
        self.botones_modo = {}
        for etiqueta, estado in MODOS.items():
            boton_modo = ctk.CTkButton(lateral, text=etiqueta, anchor="w", height=34,
                                       fg_color="transparent", text_color="#dce3f0",
                                       hover_color=FONDO_ELEVADO,
                                       command=lambda e=etiqueta: self._al_elegir_modo(e))
            boton_modo.pack(fill="x", padx=8, pady=1)
            self.botones_modo[estado] = boton_modo

        self.voz = ctk.CTkSwitch(lateral, text="Voz de Vaini", fg_color=FONDO_ELEVADO,
                                 progress_color=FONDO_ACTIVO)
        self.voz.configure(command=self._al_cambiar_voz)
        self.voz.pack(side="bottom", anchor="w", padx=16, pady=(8, 16))

        self.boton_ajustes = ctk.CTkButton(lateral, text="Ajustes", anchor="w", height=34,
                                           fg_color=FONDO_PANEL, text_color="#dce3f0",
                                           hover_color=FONDO_ELEVADO,
                                           command=self._abrir_ajustes)
        self.boton_ajustes.pack(side="bottom", fill="x", padx=8, pady=(0, 4))

        # ---- zona principal: chat + línea para escribir ----
        principal = ctk.CTkFrame(self, fg_color=FONDO_ABISMO)
        principal.grid(row=0, column=1, sticky="nsew")

        degradado_top = DegradadoVertical(principal, FONDO_LATERAL_BOT, FONDO_ABISMO, height=18)
        degradado_top.pack(fill="x", padx=10, pady=(8, 0))

        self.chat = ctk.CTkTextbox(principal, wrap="word", state="disabled",
                                   fg_color=FONDO_PANEL, border_width=1, border_color=ACENTO_BORDE,
                                   font=ctk.CTkFont(size=14))
        self.chat.pack(fill="both", expand=True, padx=10, pady=(2, 5))

        self.estado_txt = ctk.CTkLabel(principal, text="", anchor="w", text_color="#8b95a7")
        self.estado_txt.pack(fill="x", padx=12)
        # barra de carga: solo se ve mientras Vaini trabaja
        self.progreso = ctk.CTkProgressBar(principal, mode="indeterminate", height=4,
                                           fg_color=FONDO_ELEVADO, progress_color="#4b6cb7")
        self._puntos_n = 0
        self._texto_base = ""

        # barra de adjuntos: solo se ve cuando hay archivos elegidos
        self.barra_adjuntos = ctk.CTkFrame(principal, fg_color=FONDO_ELEVADO, corner_radius=8,
                                           border_width=1, border_color=ACENTO_BORDE)
        self.texto_adjuntos = ctk.CTkLabel(self.barra_adjuntos, text="", anchor="w", text_color="#b8c2d4")
        self.texto_adjuntos.pack(side="left", fill="x", expand=True, padx=(10, 4), pady=4)
        ctk.CTkButton(self.barra_adjuntos, text="Quitar", width=60, height=24,
                      fg_color=FONDO_PANEL, border_width=1, border_color=ACENTO_BORDE,
                      hover_color=FONDO_ACTIVO, text_color="#dce3f0",
                      command=self.quitar_adjuntos).pack(side="right", padx=(0, 6), pady=4)

        marco = ctk.CTkFrame(principal, fg_color=FONDO_PANEL, corner_radius=10,
                             border_width=1, border_color=ACENTO_BORDE)
        marco.pack(fill="x", padx=10, pady=(5, 10))
        self.marco_entrada = marco
        self.archivo = ctk.CTkButton(marco, text="Archivo", width=74,
                                    fg_color=FONDO_ELEVADO, hover_color=FONDO_ACTIVO,
                                    command=self.adjuntar)
        self.archivo.pack(side="left", padx=(8, 5), pady=8)
        self.mic = ctk.CTkButton(marco, text="Hablar", width=74,
                                 fg_color=FONDO_ELEVADO, hover_color=FONDO_ACTIVO,
                                 command=self.escuchar_una_vez)
        self.mic.pack(side="left", padx=(0, 5), pady=8)
        self.entrada = ctk.CTkEntry(marco, placeholder_text="Escribe aquí... (o /micon, /vozoff, /tercero)",
                                    fg_color=FONDO_ABISMO, border_color=ACENTO_BORDE)
        self.entrada.pack(side="left", fill="x", expand=True, padx=(0, 5), pady=8)
        self.entrada.bind("<Return>", lambda evento: self.enviar())
        self.entrada.bind("<Control-v>", self._al_pegar)   # Ctrl+V: si hay imagen o archivo copiado, se adjunta
        self.entrada.bind("<Control-V>", self._al_pegar)
        self.boton = ctk.CTkButton(marco, text="Enviar", width=84,
                                   fg_color=FONDO_ACTIVO, hover_color=ACENTO_BORDE,
                                   command=self.enviar)
        self.boton.pack(side="right", padx=(0, 8), pady=8)

        # le decimos al cerebro y a las herramientas cómo hablar con ESTA pantalla
        cerebro.avisar = lambda mensaje: self.cola.put(("aviso", mensaje))
        seguridad.confirmar = self._confirmar_desde_hilo

        self.after(200, self._cargar_sesion)   # un instante después, para que la ventana ya exista
        self.after(100, self._revisar_cola)   # empieza a mirar el buzón cada 100 ms

    # ---------- arranque ----------
    def _poner_icono(self):
        # si hay un icono.png junto a ui.py, se usa en la ventana y como avatar de Vaini al responder
        ruta = os.path.join(CARPETA, "icono.png")
        if os.path.exists(ruta):
            try:
                self._icono = tk.PhotoImage(file=ruta)   # se guarda en self para que Python no lo borre
                self.iconphoto(True, self._icono)
            except Exception:
                pass
            try:
                img = Image.open(ruta).convert("RGBA").resize((22, 22), Image.Resampling.LANCZOS)
                self._icono_chat = ctk.CTkImage(light_image=img, dark_image=img, size=(22, 22))
                self._icono_chat_tk = ImageTk.PhotoImage(img)
            except Exception:
                self._icono_chat = None
                self._icono_chat_tk = None

    def _cargar_sesion(self):
        try:
            with open("user_info.json", "r", encoding="utf-8") as f:
                self.user_data = json.load(f)
        except FileNotFoundError:
            self.formulario = FormularioPerfil(self, {"language": "es", "listentovaini": "yes"},
                                               self._terminar_introduccion, primera_vez=True)
            return
        except ValueError as e:
            self._bloquear_con(f"user_info.json está dañado: {e}")
            return
        self._iniciar_sesion()

    def _iniciar_sesion(self):
        try:
            self.sesion = cerebro.Sesion(self.user_data)
        except Exception as e:
            self.sesion = None
            self._bloquear_con(f"No pude iniciar: {e}\nRevisa tu clave en Ajustes.")
            return
        self._desbloquear()
        self._poner_modo()
        self._dibujar_historial()
        self._refrescar_controles()
        self.entrada.focus()

    def _terminar_introduccion(self, datos):
        self.user_data = datos
        cerebro.guardar_user_data(self.user_data)
        self._iniciar_sesion()
        self._aplicar_segundo_plano(datos.get("background") == "yes")
        if self.sesion:
            self.mostrar("Vaini", f"¡Mucho gusto, {datos['name']}! Elige un chat a la izquierda, escribe o adjunta un archivo. "
                                  "Con /micon activas el micrófono y con Ajustes cambias tus datos cuando quieras.")

    def _abrir_ajustes(self):
        if self.ocupado or (self.formulario is not None and self.formulario.winfo_exists()):
            return
        self.formulario = FormularioPerfil(self, self.user_data, self._guardar_ajustes,
                                           isla_activa=segundoplano.isla_activa())

    def _guardar_ajustes(self, nuevos):
        clave_cambio = nuevos["api_key"] != self.user_data.get("api_key", "")
        self.user_data.update(nuevos)   # se actualiza EL MISMO diccionario que usa el cerebro
        cerebro.guardar_user_data(self.user_data)
        if clave_cambio:
            self._iniciar_sesion()   # con otra clave hay que crear otra conexión
        self._refrescar_controles()
        self.mostrar("•", "Ajustes guardados.")
        self._aplicar_segundo_plano(nuevos.get("background") == "yes")

    def _aplicar_segundo_plano(self, quiere):
        # enciende o apaga la isla (autoinicio + arrancarla/detenerla ahora) según el interruptor de Ajustes
        try:
            if quiere and not segundoplano.isla_activa():
                segundoplano.activar_isla(CARPETA)
                self.mostrar("•", "Isla activada: ya escucha «Vaini» y arrancará sola al iniciar sesión.")
            elif not quiere and segundoplano.isla_activa():
                segundoplano.desactivar_isla()
                self.mostrar("•", "Isla desactivada.")
        except Exception as e:
            self.mostrar("•", f"No pude cambiar el segundo plano: {e}")

    # ---------- archivos ----------
    def _elegir_archivos_nativo(self):
        """Intenta abrir el selector moderno del escritorio (GTK/GNOME via zenity o KDE via kdialog)."""
        patron = " ".join(f"*.{e}" for e in EXTENSIONES)
        # 1. Zenity (GTK/GNOME - aspecto moderno oscuro como el de tu captura)
        try:
            res = subprocess.run(
                [
                    "zenity", "--file-selection", "--multiple", "--separator=\n",
                    "--title=Elige archivos para Vaini",
                    f"--filename={os.path.join(CARPETA, '')}",
                    f"--file-filter=Archivos que Vaini lee | {patron}",
                    "--file-filter=Todos los archivos | *",
                ],
                capture_output=True, text=True, check=False,
            )
            if res.returncode == 0:
                return [r for r in res.stdout.splitlines() if r.strip()]
            if res.returncode == 1:
                return []   # el usuario canceló
        except FileNotFoundError:
            pass

        # 2. KDialog (si usas KDE Plasma)
        try:
            res = subprocess.run(
                [
                    "kdialog", "--getopenfilename", "--multiple", "--separate-output",
                    "--title", "Elige archivos para Vaini",
                    CARPETA,
                    f"{patron}|Archivos que Vaini lee",
                ],
                capture_output=True, text=True, check=False,
            )
            if res.returncode == 0:
                return [r for r in res.stdout.splitlines() if r.strip()]
            if res.returncode == 1:
                return []
        except FileNotFoundError:
            pass

        # 3. Respaldo clásico de Tk (Windows / macOS / Linux sin zenity ni kdialog)
        return list(filedialog.askopenfilenames(
            parent=self,
            title="Elige archivos para Vaini",
            initialdir=CARPETA,
            filetypes=[("Archivos que Vaini lee", patron), ("Todos", "*.*")],
        ))

    def adjuntar(self):
        if self.sesion is None or self.ocupado:
            return
        rutas = self._elegir_archivos_nativo()
        for ruta in rutas:
            if ruta.rsplit(".", 1)[-1].lower() not in EXTENSIONES:
                self.mostrar("•", f"No sé leer «{os.path.basename(ruta)}». Tipos: {', '.join(EXTENSIONES)}.")
            elif ruta not in self.adjuntos:
                self.adjuntos.append(ruta)
        self._refrescar_adjuntos()

    def _al_pegar(self, evento=None):
        # Ctrl+V: miramos si el portapapeles trae una imagen o archivos; si trae texto normal, se pega como siempre
        if self.sesion is None or self.ocupado:
            return None
        try:
            from PIL import ImageGrab
            contenido = ImageGrab.grabclipboard()
        except Exception:
            return None   # sin xclip / wl-clipboard o sin nada útil: pegado normal de texto
        if contenido is None:
            return None
        if isinstance(contenido, list):   # archivos copiados desde el explorador
            for ruta in contenido:
                if ruta.rsplit(".", 1)[-1].lower() in EXTENSIONES and os.path.isfile(ruta):
                    if ruta not in self.adjuntos:
                        self.adjuntos.append(ruta)
                else:
                    self.mostrar("•", f"No sé leer «{os.path.basename(ruta)}». Tipos: {', '.join(EXTENSIONES)}.")
        else:   # una imagen (captura de pantalla, copiar imagen...): se guarda en la carpeta "pegados"
            os.makedirs("pegados", exist_ok=True)
            ruta = os.path.abspath(os.path.join("pegados", f"pegado_{time.strftime('%Y%m%d_%H%M%S')}.png"))
            contenido.convert("RGB").save(ruta)
            self.adjuntos.append(ruta)
        self._refrescar_adjuntos()
        return "break"   # "break" = ya lo manejé yo, no pegues texto además

    def quitar_adjuntos(self):
        self.adjuntos = []
        self._refrescar_adjuntos()

    def _refrescar_adjuntos(self):
        if self.adjuntos:
            nombres = ", ".join(os.path.basename(r) for r in self.adjuntos)
            self.texto_adjuntos.configure(text=f"Adjunto: {nombres}  (con archivos, Vaini no usa herramientas en este mensaje)")
            self.barra_adjuntos.pack(fill="x", padx=10, pady=(0, 4), before=self.marco_entrada)
        else:
            self.barra_adjuntos.pack_forget()

    def _bloquear_con(self, mensaje):
        self.mostrar("Vaini", mensaje)
        self._poner_controles("disabled", dejar_ajustes=True)

    def _desbloquear(self):
        self._poner_controles("normal")

    def _poner_controles(self, estado, dejar_ajustes=False):
        for w in (self.entrada, self.boton, self.mic, self.voz, self.archivo):
            w.configure(state=estado)
        self._estado_botones_modo(estado)
        self.boton_ajustes.configure(state="normal" if dejar_ajustes else estado)

    # ---------- lo que SOLO corre en el hilo principal ----------
    def mostrar(self, quien, texto):
        self.chat.configure(state="normal")
        if quien == "Vaini" and self._icono_chat_tk is not None:
            self.chat._textbox.image_create("end", image=self._icono_chat_tk, align="center")
            self.chat.insert("end", f" {quien}: {texto}\n\n")
        else:
            self.chat.insert("end", f"{quien}: {texto}\n\n")
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _poner_modo(self):
        self.modo_mostrado = cerebro.ESTADO
        self.title(f"Vaini — modo {ETIQUETAS.get(cerebro.ESTADO, cerebro.ESTADO)}")
        for estado, boton_modo in self.botones_modo.items():   # el chat abierto queda resaltado
            boton_modo.configure(fg_color=FONDO_ACTIVO if estado == cerebro.ESTADO else "transparent")

    def _estado_botones_modo(self, estado):
        for boton_modo in self.botones_modo.values():
            boton_modo.configure(state=estado)

    def _al_elegir_modo(self, etiqueta):
        # el usuario pulsó un botón de modo (esto corre en el hilo principal)
        estado = MODOS[etiqueta]
        if self.sesion is None or self.ocupado or estado == cerebro.ESTADO:
            self._poner_modo()   # deja resaltado el modo real
            return
        self.sesion.cambiar_estado(estado)   # guarda la conversación de este modo y carga la del nuevo
        self._poner_modo()
        self._dibujar_historial()

    @staticmethod
    def _texto_del_usuario(texto):
        # en el historial el mensaje del usuario puede traer contexto y archivos pegados; aquí solo se muestra lo que escribió
        if "Pregunta actual: " in texto:
            texto = texto.split("Pregunta actual: ", 1)[1]
        return texto.split("\n\nContenido del archivo:", 1)[0].strip()

    def _dibujar_historial(self):
        # borra la pantalla y dibuja la conversación guardada del modo actual
        self.chat.configure(state="normal")
        self.chat.delete("1.0", "end")
        self.chat.configure(state="disabled")
        for mensaje in self.sesion.chat.get_history():
            texto = "\n".join(p.text for p in mensaje.parts if getattr(p, "text", None))
            if mensaje.role == "user":
                texto = self._texto_del_usuario(texto)
            if texto:
                self.mostrar("Tú" if mensaje.role == "user" else "Vaini", texto)

    def _estar_ocupado(self, valor, texto="Vaini está pensando…"):
        self.ocupado = valor
        estado = "disabled" if valor else "normal"
        self.entrada.configure(state=estado)
        self.boton.configure(state=estado)
        self.archivo.configure(state=estado)
        self.boton_ajustes.configure(state=estado)
        self._estado_botones_modo(estado)
        self._texto_base = texto.rstrip("… .")
        self.estado_txt.configure(text=texto if valor else "")
        if valor:
            self.progreso.pack(fill="x", padx=12, pady=(2, 0), before=self.marco_entrada)
            self.progreso.start()
            self._animar_puntos()
        else:
            self.progreso.stop()
            self.progreso.pack_forget()
        self._refrescar_controles()
        if not valor:
            self.entrada.focus()

    def _animar_puntos(self):
        # "Vaini está pensando" + . .. ... mientras esté ocupado
        if not self.ocupado:
            return
        self._puntos_n = self._puntos_n % 3 + 1
        self.estado_txt.configure(text=self._texto_base + "." * self._puntos_n)
        self.after(400, self._animar_puntos)

    def _si(self, clave):
        return self.user_data.get(clave) in ("yes", "si", "sí")

    def _refrescar_controles(self):
        # el micrófono solo se puede usar si está activado (/micon) y la ventana no está ocupada
        self.mic.configure(state="normal" if self._si("usemicrophone") and not self.ocupado else "disabled")
        if self._si("listentovaini"):
            self.voz.select()
        else:
            self.voz.deselect()

    def _guardar_ajuste(self, clave, activo):
        self.user_data[clave] = "yes" if activo else "no"
        cerebro.guardar_user_data(self.user_data)   # hablar() lee user_info.json, por eso hay que guardarlo
        self._refrescar_controles()

    def _al_cambiar_voz(self):
        self._guardar_ajuste("listentovaini", bool(self.voz.get()))

    def _comando(self, comando):
        # comandos de la ventana (no se mandan a la IA). Devuelve True si era un comando.
        if comando in ("/micon", "/micoff"):
            self._guardar_ajuste("usemicrophone", comando == "/micon")
            self.mostrar("•", "Micrófono activado: usa el botón Hablar." if comando == "/micon" else "Micrófono desactivado.")
            return True
        if comando in ("/vozon", "/vozoff"):
            self._guardar_ajuste("listentovaini", comando == "/vozon")
            self.mostrar("•", "Voz de Vaini activada." if comando == "/vozon" else "Voz de Vaini desactivada.")
            return True
        if comando[1:] in ETIQUETAS:   # /primero, /segundo, /tercero...
            self._al_elegir_modo(ETIQUETAS[comando[1:]])
            return True
        return False

    def escuchar_una_vez(self):
        if self.sesion is None or self.ocupado or not self._si("usemicrophone"):
            return
        self._estar_ocupado(True, "Escuchando… habla ahora")
        threading.Thread(target=self._escuchar_en_hilo, daemon=True).start()

    def _escuchar_en_hilo(self):
        # hilo de trabajo: no toca widgets, solo deja el resultado en el buzón
        try:
            texto = cerebro.escuchar(timeout=8)   # si nadie habla en 8 s, devuelve ""
        except Exception as e:
            self.cola.put(("error", f"No pude usar el micrófono: {e}"))
            return
        self.cola.put(("dictado", texto))

    def enviar(self):
        if self.sesion is None or self.ocupado:
            return
        texto = self.entrada.get().strip()
        if not texto and not self.adjuntos:
            return
        self.entrada.delete(0, "end")
        if texto.startswith("/") and not self.adjuntos:
            self.mostrar("Tú", texto)
            if self._comando(texto.lower()):
                return
        elif self.adjuntos:
            nombres = ", ".join(os.path.basename(r) for r in self.adjuntos)
            self.mostrar("Tú", f"{texto or 'Léelo y hazme un resumen.'}\n(adjunto: {nombres})")
            texto = (texto or "Léelo y hazme un resumen.") + "\n" + "\n".join(self.adjuntos)   # el cerebro encuentra las rutas en el texto
            self.quitar_adjuntos()
        else:
            self.mostrar("Tú", texto)
        self._estar_ocupado(True)
        # el trabajo pesado (Gemini, archivos, web) va en OTRO hilo para que la ventana no se congele
        threading.Thread(target=self._trabajar, args=(texto,), daemon=True).start()

    def _revisar_cola(self):
        # corre en el hilo principal: vacía el buzón y dibuja lo que los hilos dejaron
        try:
            while True:
                tipo, *datos = self.cola.get_nowait()
                if tipo == "respuesta":
                    self.mostrar("Vaini", datos[0])
                    if cerebro.ESTADO != self.modo_mostrado:   # la IA cambió de modo sola
                        self.mostrar("•", f"Cambié al modo {ETIQUETAS.get(cerebro.ESTADO, cerebro.ESTADO)}.")
                    self._poner_modo()
                    self._estar_ocupado(False)
                elif tipo == "error":
                    self.mostrar("Vaini", datos[0])
                    self._estar_ocupado(False)
                elif tipo == "aviso":
                    self.mostrar("•", datos[0])
                elif tipo == "dictado":
                    self._estar_ocupado(False)
                    if datos[0]:
                        self.entrada.insert(0, datos[0])
                        self.enviar()   # igual que si lo hubieras escrito
                    else:
                        self.mostrar("•", "No te escuché. Pulsa Hablar e inténtalo de nuevo.")
                elif tipo == "confirmar":
                    pregunta, evento, resultado = datos
                    resultado["ok"] = messagebox.askyesno("Vaini pide permiso", pregunta, parent=self)
                    evento.set()   # despierta al hilo que estaba esperando la respuesta
        except queue.Empty:
            pass
        self.after(100, self._revisar_cola)

    # ---------- lo que corre en el HILO DE TRABAJO (aquí NO se toca ningún widget) ----------
    def _trabajar(self, texto):
        es = self.user_data.get("language", "es") == "es"
        try:
            if not cerebro.hay_internet():
                self.cola.put(("error", "Sin internet: no puedo hablar con la IA ahora. Revisa tu wifi."
                               if es else "No internet: I can't reach the AI right now."))
                return
            self.sesion.preparar_turno(prompts.PROMPTS_ESTADO[cerebro.ESTADO])
            respuesta, nuevo_estado = self.sesion.responder(texto)
            if respuesta is None:
                self.cola.put(("error", "Todos los modelos están saturados ahora mismo. Intenta de nuevo en un momento."
                               if es else "All models are busy right now. Try again in a moment."))
                return
            if nuevo_estado is not None and nuevo_estado != cerebro.ESTADO:
                self.sesion.cambiar_estado(nuevo_estado, llevar_contexto=True)
        except Exception as e:
            self.cola.put(("error", f"La IA falló. Error: {e}" if es else f"The AI failed. Error: {e}"))
            return
        self.cola.put(("respuesta", respuesta))   # el texto aparece YA
        try:
            cerebro.hablar(respuesta)             # y la voz sigue después, sin frenar la ventana
        except Exception as e:
            self.cola.put(("aviso", f"Voz: {e}"))

    def _confirmar_desde_hilo(self, pregunta):
        # las herramientas (sistema.py) llaman esto desde el hilo de trabajo; el cuadro de diálogo
        # tiene que dibujarlo el hilo principal, así que pedimos permiso por el buzón y esperamos
        evento = threading.Event()
        resultado = {"ok": False}
        self.cola.put(("confirmar", pregunta, evento, resultado))
        evento.wait(timeout=120)   # si nadie contesta en 2 minutos, es un NO
        return resultado["ok"]


if __name__ == "__main__":
    # los archivos del proyecto (user_info.json, chats) se buscan en la carpeta actual:
    # nos movemos a la carpeta donde vive ui.py, o a la que indique la variable VAINI_CARPETA
    os.chdir(os.environ.get("VAINI_CARPETA", CARPETA))
    VentanaVaini().mainloop()