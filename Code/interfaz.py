import json
import os
import queue
import time
import threading
from tkinter import filedialog, messagebox

import customtkinter as ctk

import cerebro
import prompts
import seguridad

ctk.set_appearance_mode("dark")

# lo que ve el usuario  ->  el nombre interno del modo (ESTADO)
MODOS = {"General": "primero", "Voz": "segundo", "Consejos": "tercero", "Trabajo": "cuarto", "Enseñanza": "quinto"}
ETIQUETAS = {estado: etiqueta for etiqueta, estado in MODOS.items()}

# tipos de archivo que el cerebro sabe leer (los mismos de encontrar_rutas_existentes en cerebro.py)
EXTENSIONES = ("pdf", "docx", "jpg", "jpeg", "png", "bmp", "txt", "json", "py", "md", "csv")
CARPETA = os.path.dirname(os.path.abspath(__file__))


class FormularioPerfil(ctk.CTkToplevel):
    """Ventana de Introducción (primera vez) y de Ajustes (después). Es la misma, con otro título."""

    def __init__(self, padre, datos, al_guardar, primera_vez=False):
        super().__init__(padre)
        self.datos, self.al_guardar, self.primera_vez = datos, al_guardar, primera_vez
        self.title("Bienvenido a Vaini" if primera_vez else "Ajustes")
        self.geometry("460x640" if primera_vez else "460x560")
        self.resizable(False, False)
        self.transient(padre)
        self.after(150, self.grab_set)   # bloquea la ventana de atrás hasta cerrar esta
        self.protocol("WM_DELETE_WINDOW", self._cerrar)

        if primera_vez:
            ctk.CTkLabel(self, text="¡Hola! Soy Vaini", font=ctk.CTkFont(size=22, weight="bold")).pack(pady=(18, 2))
            ctk.CTkLabel(self, text="Tu asistente: abre apps, lee archivos y páginas, y te ayuda a estudiar.\n"
                                    "Cuéntame lo básico para empezar.", justify="center", text_color="gray").pack(pady=(0, 10))
        else:
            ctk.CTkLabel(self, text="Ajustes", font=ctk.CTkFont(size=20, weight="bold")).pack(pady=(18, 10))

        marco = ctk.CTkFrame(self, fg_color="transparent")
        marco.pack(fill="x", padx=24)
        ctk.CTkLabel(marco, text="Tu nombre", anchor="w").pack(fill="x")
        self.nombre = ctk.CTkEntry(marco); self.nombre.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(marco, text="Tu edad", anchor="w").pack(fill="x")
        self.edad = ctk.CTkEntry(marco); self.edad.pack(fill="x", pady=(0, 8))
        self.ignorar_edad = ctk.CTkSwitch(marco, text="No tener en cuenta mi edad"); self.ignorar_edad.pack(anchor="w", pady=(0, 8))
        ctk.CTkLabel(marco, text="Idioma", anchor="w").pack(fill="x")
        self.idioma = ctk.CTkSegmentedButton(marco, values=["Español", "English"]); self.idioma.pack(fill="x", pady=(0, 8))
        self.voz = ctk.CTkSwitch(marco, text="Vaini habla en voz alta"); self.voz.pack(anchor="w", pady=2)
        self.mic = ctk.CTkSwitch(marco, text="Usar micrófono (botón Hablar)"); self.mic.pack(anchor="w", pady=(2, 8))
        ctk.CTkLabel(marco, text="Clave de Gemini (API key)", anchor="w").pack(fill="x")
        self.clave = ctk.CTkEntry(marco, show="•"); self.clave.pack(fill="x")
        ctk.CTkLabel(marco, text="Se guarda solo en tu computador (user_info.json).", anchor="w",
                     text_color="gray", font=ctk.CTkFont(size=11)).pack(fill="x", pady=(2, 0))

        self.error = ctk.CTkLabel(self, text="", text_color="#e5534b")
        self.error.pack(pady=(8, 0))
        ctk.CTkButton(self, text="Empezar" if primera_vez else "Guardar", command=self._guardar).pack(pady=8)

        d = datos
        self.nombre.insert(0, d.get("name", ""))
        self.edad.insert(0, str(d.get("age", "")))
        (self.ignorar_edad.select if d.get("ignore") == "yes" else self.ignorar_edad.deselect)()
        self.idioma.set("English" if d.get("language") == "en" else "Español")
        (self.voz.select if d.get("listentovaini") == "yes" else self.voz.deselect)()
        (self.mic.select if d.get("usemicrophone") == "yes" else self.mic.deselect)()
        self.clave.insert(0, d.get("api_key", ""))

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
        self.destroy()
        self.al_guardar(nuevos)


class VentanaVaini(ctk.CTk):
    def __init__(self):
        super().__init__(className="vaini")   # el nombre de clase ayuda al escritorio a unir la ventana con el lanzador
        self.title("Vaini")
        self.geometry("900x700")
        self.minsize(700, 500)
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

        # ---- barra lateral: cada modo es un "chat" de la lista, como en la app de Claude ----
        lateral = ctk.CTkFrame(self, width=220, corner_radius=0)
        lateral.grid(row=0, column=0, sticky="nsew")
        lateral.grid_propagate(False)   # que conserve su ancho
        ctk.CTkLabel(lateral, text="Vaini", anchor="w", font=ctk.CTkFont(size=22, weight="bold")
                     ).pack(fill="x", padx=16, pady=(16, 6))
        ctk.CTkLabel(lateral, text="Chats", anchor="w", text_color="gray").pack(fill="x", padx=16, pady=(10, 2))
        self.botones_modo = {}
        for etiqueta, estado in MODOS.items():
            boton_modo = ctk.CTkButton(lateral, text=etiqueta, anchor="w", height=34,
                                       fg_color="transparent", text_color=("gray10", "gray90"),
                                       hover_color=("gray80", "gray28"),
                                       command=lambda e=etiqueta: self._al_elegir_modo(e))
            boton_modo.pack(fill="x", padx=8, pady=1)
            self.botones_modo[estado] = boton_modo
        self.voz = ctk.CTkSwitch(lateral, text="Voz de Vaini", command=self._al_cambiar_voz)
        self.voz.pack(side="bottom", anchor="w", padx=16, pady=(8, 16))
        self.boton_ajustes = ctk.CTkButton(lateral, text="Ajustes", anchor="w", height=34, fg_color="transparent",
                                           text_color=("gray10", "gray90"), hover_color=("gray80", "gray28"),
                                           command=self._abrir_ajustes)
        self.boton_ajustes.pack(side="bottom", fill="x", padx=8)

        # ---- zona principal: chat + línea para escribir ----
        principal = ctk.CTkFrame(self, fg_color="transparent")
        principal.grid(row=0, column=1, sticky="nsew")

        self.chat = ctk.CTkTextbox(principal, wrap="word", state="disabled", font=ctk.CTkFont(size=14))
        self.chat.pack(fill="both", expand=True, padx=10, pady=(10, 5))

        self.estado_txt = ctk.CTkLabel(principal, text="", anchor="w", text_color="gray")
        self.estado_txt.pack(fill="x", padx=12)

        # barra de adjuntos: solo se ve cuando hay archivos elegidos
        self.barra_adjuntos = ctk.CTkFrame(principal, fg_color="transparent")
        self.texto_adjuntos = ctk.CTkLabel(self.barra_adjuntos, text="", anchor="w", text_color="gray")
        self.texto_adjuntos.pack(side="left", fill="x", expand=True, padx=(4, 0))
        ctk.CTkButton(self.barra_adjuntos, text="Quitar", width=60, height=24, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.quitar_adjuntos).pack(side="right")

        marco = ctk.CTkFrame(principal)
        marco.pack(fill="x", padx=10, pady=(5, 10))
        self.marco_entrada = marco
        self.archivo = ctk.CTkButton(marco, text="Archivo", width=70, command=self.adjuntar)
        self.archivo.pack(side="left", padx=(0, 5))
        self.mic = ctk.CTkButton(marco, text="Hablar", width=70, command=self.escuchar_una_vez)
        self.mic.pack(side="left", padx=(0, 5))
        self.entrada = ctk.CTkEntry(marco, placeholder_text="Escribe aquí... (o /micon, /vozoff, /tercero)")
        self.entrada.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self.entrada.bind("<Return>", lambda evento: self.enviar())
        self.entrada.bind("<Control-v>", self._al_pegar)   # Ctrl+V: si hay imagen o archivo copiado, se adjunta
        self.entrada.bind("<Control-V>", self._al_pegar)
        self.boton = ctk.CTkButton(marco, text="Enviar", width=80, command=self.enviar)
        self.boton.pack(side="right")

        # le decimos al cerebro y a las herramientas cómo hablar con ESTA pantalla
        cerebro.avisar = lambda mensaje: self.cola.put(("aviso", mensaje))
        seguridad.confirmar = self._confirmar_desde_hilo

        self.after(200, self._cargar_sesion)   # un instante después, para que la ventana ya exista
        self.after(100, self._revisar_cola)   # empieza a mirar el buzón cada 100 ms

    # ---------- arranque ----------
    def _poner_icono(self):
        # si hay un icono.png junto a ui.py, se usa; si no, queda el de por defecto
        ruta = os.path.join(CARPETA, "icono.png")
        if os.path.exists(ruta):
            try:
                import tkinter as tk
                self._icono = tk.PhotoImage(file=ruta)   # se guarda en self para que Python no lo borre
                self.iconphoto(True, self._icono)
            except Exception:
                pass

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
        if self.sesion:
            self.mostrar("Vaini", f"¡Mucho gusto, {datos['name']}! Elige un chat a la izquierda, escribe o adjunta un archivo. "
                                  "Con /micon activas el micrófono y con Ajustes cambias tus datos cuando quieras.")

    def _abrir_ajustes(self):
        if self.ocupado or (self.formulario is not None and self.formulario.winfo_exists()):
            return
        self.formulario = FormularioPerfil(self, self.user_data, self._guardar_ajustes)

    def _guardar_ajustes(self, nuevos):
        clave_cambio = nuevos["api_key"] != self.user_data.get("api_key", "")
        self.user_data.update(nuevos)   # se actualiza EL MISMO diccionario que usa el cerebro
        cerebro.guardar_user_data(self.user_data)
        if clave_cambio:
            self._iniciar_sesion()   # con otra clave hay que crear otra conexión
        self._refrescar_controles()
        self.mostrar("•", "Ajustes guardados.")

    # ---------- archivos ----------
    def adjuntar(self):
        if self.sesion is None or self.ocupado:
            return
        patron = " ".join(f"*.{e}" for e in EXTENSIONES)
        rutas = filedialog.askopenfilenames(parent=self, title="Elige archivos para Vaini",
                                            filetypes=[("Archivos que Vaini lee", patron), ("Todos", "*.*")])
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
            self.barra_adjuntos.pack(fill="x", padx=10, before=self.marco_entrada)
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
        self.chat.insert("end", f"{quien}: {texto}\n\n")
        self.chat.configure(state="disabled")
        self.chat.see("end")

    def _poner_modo(self):
        self.modo_mostrado = cerebro.ESTADO
        self.title(f"Vaini — modo {ETIQUETAS.get(cerebro.ESTADO, cerebro.ESTADO)}")
        for estado, boton_modo in self.botones_modo.items():   # el chat abierto queda resaltado
            boton_modo.configure(fg_color=("gray75", "gray25") if estado == cerebro.ESTADO else "transparent")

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
        self.estado_txt.configure(text=texto if valor else "")
        self._refrescar_controles()
        if not valor:
            self.entrada.focus()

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