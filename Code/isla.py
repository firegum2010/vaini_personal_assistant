"""Vaini en segundo plano: espera que digas "Vaini" y aparece una isla (como la Dynamic Island del iPhone).

Uso:   python isla.py            (déjalo corriendo; o créalo con instalar_lanzador.py --isla)
       python isla.py --debug    (muestra en la terminal lo que cree haber escuchado, para ajustar la palabra clave)
       python isla.py --probar-captura   (prueba una por una las herramientas de captura de pantalla y dice cuál funciona)
Necesita: speech_recognition + PyAudio (ya los usa cerebro.py), y opcional python-xlib para las esquinas redondas.
"""
import contextlib
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import unicodedata

import speech_recognition as sr
from PIL import Image, ImageTk

import cerebro
import prompts
import seguridad

CARPETA = os.path.dirname(os.path.abspath(__file__))
DEBUG = "--debug" in sys.argv

# Lo que Google suele "oír" cuando dices Vaini. Si no te entiende, corre con --debug y agrega aquí lo que salga.
PALABRAS_CLAVE = (
    "vaini", "baini", "vayni", "bayni", "vainy", "bainy",
    "vaynee", "vaine", "baine", "vainie", "bainie", "baynee",
    "guaini", "vainilla",
)

# Paleta oscura profunda con degradado y acentos a juego con ui.py
FONDO_TOP = "#080a0f"
FONDO_BOT = "#121826"
FONDO_BORDE = "#26324d"
TEXTO = "#eef2f8"
GRIS = "#8b95a7"
ROJO = "#f0645c"
VERDE = "#30d158"
AZUL = "#4b6cb7"   # barra de carga

RADIO = 24
ANCHO_CHICO, ALTO_CHICO = 160, 42
ANCHO_GRANDE = 490


def _hex_a_rgb(color_hex):
    color_hex = color_hex.lstrip("#")
    return tuple(int(color_hex[i:i + 2], 16) for i in (0, 2, 4))


def _rgb_a_hex(rgb):
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def limpiar(texto):
    # minúsculas y sin tildes, para comparar fácil
    t = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def separar_palabra_clave(texto):
    """Si el texto trae 'vaini', devuelve (True, lo_que_dijo_después). Si no, (False, '')."""
    t = limpiar(texto)
    m = re.search(r"\b(" + "|".join(PALABRAS_CLAVE) + r")\b", t)
    if not m:
        return False, ""
    return True, t[m.end():].strip(" ,.;:!?¡¿")


class Isla(tk.Tk):
    def __init__(self, user_data, sesion):
        super().__init__(className="vaini-isla")
        self.user_data, self.sesion = user_data, sesion
        self.cola = queue.Queue()
        self.ancho, self.alto = ANCHO_CHICO, ALTO_CHICO
        self.visible = False
        self.temporizador = None
        self.pulso_activo = False
        self._color_punto = VERDE
        self._rgb_top = _hex_a_rgb(FONDO_TOP)
        self._rgb_bot = _hex_a_rgb(FONDO_BOT)
        self._icono_tk = None
        self._cargar_icono()

        self.xdisp = None
        try:
            from Xlib import display
            self.xdisp = display.Display()
        except Exception:
            pass   # sin python-xlib la isla sale con esquinas cuadradas, pero funciona igual

        self.overrideredirect(True)          # sin barra de título ni bordes
        self.attributes("-topmost", True)    # encima de todo (en GNOME/Wayland puede no respetarse)
        self.configure(bg=FONDO_TOP)
        self.withdraw()

        # Fondo con degradado vertical + borde sutil
        self.fondo_canvas = tk.Canvas(self, bg=FONDO_TOP, highlightthickness=0, bd=0)
        self.fondo_canvas.place(x=0, y=0, relwidth=1, relheight=1)

        # Cabecera: punto de estado / icono de Vaini + texto de estado
        self.punto = tk.Canvas(self, width=14, height=14, bg=FONDO_TOP, highlightthickness=0)
        self.icono_lbl = tk.Label(self, bg=FONDO_TOP, bd=0)
        if self._icono_tk is not None:
            self.icono_lbl.configure(image=self._icono_tk)

        self.estado = tk.Label(self, text="", bg=FONDO_TOP, fg=TEXTO,
                               font=("Sans", 11, "bold"), anchor="w")
        self.cuerpo = tk.Label(self, text="", bg=FONDO_BOT, fg="#dce3f0",
                               font=("Sans", 11), justify="left", anchor="nw")
        self.confirmacion = tk.Frame(self, bg=FONDO_BOT)
        self.confirmacion_texto = tk.Text(
            self.confirmacion, bg=FONDO_BOT, fg="#dce3f0",
            font=("Sans", 11), wrap="word", relief="flat", bd=0,
            highlightthickness=0, padx=0, pady=0,
        )
        self.confirmacion_scroll = tk.Scrollbar(
            self.confirmacion, orient="vertical", command=self.confirmacion_texto.yview,
        )
        self.confirmacion_texto.configure(yscrollcommand=self.confirmacion_scroll.set)
        self.confirmacion_texto.pack(side="left", fill="both", expand=True)
        self.confirmacion_scroll.pack(side="right", fill="y")
        self.barra = tk.Canvas(self, height=4, bg="#161c2b", highlightthickness=0)   # barra de carga
        self.carga_id = 0

        self.botones = tk.Frame(self, bg=FONDO_BOT)
        for texto, valor, color, hover in (
            ("Sí", True, VERDE, "#0b3e18"),
            ("No", False, ROJO, "#ff5e00"),
        ):
            btn = tk.Button(
                self.botones, text=texto, width=9, pady=4,
                bg=color, fg="#080a0f", font=("Sans", 10, "bold"),
                relief="flat", bd=0, cursor="hand2",
                activebackground=hover, activeforeground="#080a0f",
                command=lambda v=valor: self._responder_confirmacion(v),
            )
            btn.pack(side="left", padx=8)

        self.punto.place(x=18, y=14)
        self.estado.place(x=42, y=10)
        self.bind("<Button-1>", lambda e: self.ocultar())   # un clic la cierra

        cerebro.avisar = lambda m: None
        seguridad.confirmar = self._confirmar_desde_hilo
        self._pendiente = None
        self.after(60, self._revisar_cola)

    def _cargar_icono(self):
        ruta = os.path.join(CARPETA, "icono.png")
        if os.path.exists(ruta):
            try:
                img = Image.open(ruta).convert("RGBA").resize((22, 22), Image.Resampling.LANCZOS)
                self._icono_tk = ImageTk.PhotoImage(img)
            except Exception:
                self._icono_tk = None

    def _dibujar_fondo(self, w, h):
        self.fondo_canvas.delete("grad")
        pasos = min(max(h, 1), 60)
        for i in range(pasos):
            t = i / max(pasos - 1, 1)
            r = int(self._rgb_top[0] + (self._rgb_bot[0] - self._rgb_top[0]) * t)
            g = int(self._rgb_top[1] + (self._rgb_bot[1] - self._rgb_top[1]) * t)
            b = int(self._rgb_top[2] + (self._rgb_bot[2] - self._rgb_top[2]) * t)
            y0 = int((i / pasos) * h)
            y1 = int(((i + 1) / pasos) * h) + 1
            self.fondo_canvas.create_rectangle(0, y0, w, y1, fill=_rgb_a_hex((r, g, b)), outline="", tags="grad")
        # Sutil línea superior de acento
        self.fondo_canvas.create_line(16, 1, max(w - 16, 17), 1, fill=FONDO_BORDE, width=1, tags="grad")
        self.fondo_canvas.tag_lower("grad")

    # ---------- forma y animación ----------
    def _forma(self, w, h):
        if not self.xdisp:
            return
        try:
            from Xlib.ext import shape
            try:
                wid = int(self.wm_frame(), 16)
            except Exception:
                wid = self.winfo_id()
            ventana = self.xdisp.create_resource_object("window", wid)
            mapa = ventana.create_pixmap(w, h, 1)
            gc = mapa.create_gc(foreground=0, background=0)
            mapa.fill_rectangle(gc, 0, 0, w, h)
            gc.change(foreground=1)
            r = min(RADIO, h // 2, w // 2)
            mapa.fill_rectangle(gc, r, 0, w - 2 * r, h)
            mapa.fill_rectangle(gc, 0, r, w, h - 2 * r)
            for x, y in ((0, 0), (w - 2 * r, 0), (0, h - 2 * r), (w - 2 * r, h - 2 * r)):
                mapa.fill_arc(gc, x, y, 2 * r, 2 * r, 0, 360 * 64)
            ventana.shape_mask(shape.SO.Set, shape.SK.Bounding, 0, 0, mapa)
            self.xdisp.sync()
            mapa.free()
            gc.free()
        except Exception:
            self.xdisp = None   # si falla una vez, no insistimos

    def _poner_tamano(self, w, h):
        self.ancho, self.alto = int(w), int(h)
        x = (self.winfo_screenwidth() - self.ancho) // 2
        self.geometry(f"{self.ancho}x{self.alto}+{x}+12")
        self._dibujar_fondo(self.ancho, self.alto)
        self.update_idletasks()
        self._forma(self.ancho, self.alto)

    def _animar_a(self, w, h, pasos=10):
        # va de la forma actual a la nueva en varios pasos (la "elasticidad" de la isla)
        w0, h0 = self.ancho, self.alto

        def paso(i):
            t = i / pasos
            t = 1 - (1 - t) ** 3   # frena al final
            self._poner_tamano(w0 + (w - w0) * t, h0 + (h - h0) * t)
            if i < pasos:
                self.after(16, paso, i + 1)

        paso(1)

    # ---------- qué muestra ----------
    def _animar_carga(self, token, base, puntos=0, paso=0):
        # mientras dura la carga: puntos que cambian en el texto y una barrita que va y viene
        if token != self.carga_id:
            return   # llegó otro estado: esta animación se termina sola
        w = max(self.barra.winfo_width(), 10)
        seg = w * 0.34
        ciclo = paso % 60
        x = ciclo / 30 if ciclo <= 30 else (60 - ciclo) / 30   # ida y vuelta
        self.barra.delete("all")
        self.barra.create_rectangle(x * (w - seg), 0, x * (w - seg) + seg, 4, fill=AZUL, outline="")
        if paso % 13 == 0:
            puntos = puntos % 3 + 1
            self.estado.configure(text=base + "." * puntos)
        self.after(30, self._animar_carga, token, base, puntos, paso + 1)

    def _mostrar(self, estado, cuerpo="", color=VERDE, pulsa=False, botones=False, segundos=None, carga=False, usar_icono=False):
        self.carga_id += 1   # invalida cualquier animación de carga anterior
        self.barra.place_forget()
        if self.temporizador:
            self.after_cancel(self.temporizador)
            self.temporizador = None

        self.estado.configure(text=estado)
        self.cuerpo.configure(text=cuerpo)

        # Mostrar icono.png en respuestas de Vaini si está disponible; si no, punto de estado
        if usar_icono and self._icono_tk is not None:
            self.punto.place_forget()
            self.icono_lbl.place(x=16, y=10)
            self.estado.place(x=44, y=10)
            self.pulso_activo = False
        else:
            self.icono_lbl.place_forget()
            self.punto.place(x=18, y=14)
            self.estado.place(x=40, y=10)
            self.punto.delete("all")
            self._color_punto = color
            self.punto.create_oval(2, 2, 12, 12, fill=color, outline="", tags="p")
            self.pulso_activo = pulsa
            if pulsa:
                self._pulsar()

        self.botones.place_forget()
        self.cuerpo.place_forget()
        self.confirmacion.place_forget()
        if cuerpo:
            ancho = ANCHO_GRANDE
            if botones:
                self.confirmacion_texto.configure(state="normal")
                self.confirmacion_texto.delete("1.0", "end")
                self.confirmacion_texto.insert("1.0", cuerpo)
                self.confirmacion_texto.configure(state="disabled")
                alto_texto = 230
                y_botones = 44 + alto_texto + 12
                self.confirmacion.place(x=24, y=44, width=ancho - 48, height=alto_texto)
                self.botones.place(x=ancho // 2 - 96, y=y_botones)
                alto = y_botones + 50
            else:
                self.cuerpo.configure(wraplength=ancho - 48)
                self.cuerpo.place(x=24, y=44)
                self.update_idletasks()
                alto = min(max(44 + self.cuerpo.winfo_reqheight() + 20, 96), 440)
        else:
            ancho, alto = 230, ALTO_CHICO + 4
        if carga:
            alto += 16
            self.barra.place(x=22, y=alto - 14, width=ancho - 44)
        if not self.visible:
            self._poner_tamano(ANCHO_CHICO, ALTO_CHICO)
            self.deiconify()
            self.visible = True
            self.attributes("-topmost", True)
            self.lift()
        self._animar_a(ancho, alto)
        if carga:
            self.after(60, self._animar_carga, self.carga_id, estado.rstrip("… ."))
        if segundos:
            self.temporizador = self.after(int(segundos * 1000), self.ocultar)

    def _pulsar(self, grande=True):
        if not self.pulso_activo:
            return
        self.punto.delete("p")
        a = 1 if grande else 3
        self.punto.create_oval(a, a, 14 - a, 14 - a, fill=self._color_punto, outline="", tags="p")
        self.after(450, self._pulsar, not grande)

    def _completar_ocultar(self):
        if not self.visible and not self._pendiente:
            self.withdraw()

    def ocultar(self):
        if not self.visible or self._pendiente:
            return   # con una pregunta abierta no se cierra sola
        self.pulso_activo = False
        self.visible = False
        if self.temporizador:
            self.after_cancel(self.temporizador)
            self.temporizador = None
        self._animar_a(ANCHO_CHICO, ALTO_CHICO)
        self.after(230, self._completar_ocultar)

    # ---------- buzón (el hilo de escucha nunca toca la ventana) ----------
    def _revisar_cola(self):
        try:
            while True:
                tipo, *d = self.cola.get_nowait()
                if tipo == "listo":
                    self._mostrar("Dime…", "", VERDE, pulsa=True)
                elif tipo == "oyendo":
                    self._mostrar("Escuchando…", "", VERDE, pulsa=True)
                elif tipo == "pensando":
                    nota = {
                        "vista": "\n(mirando tu pantalla)",
                        "fallo": "\n(no pude ver tu pantalla: mira vaini.log o corre isla.py --probar-captura)",
                    }.get(d[1] if len(d) > 1 else None, "")
                    self._mostrar(
                        "Pensando…",
                        d[0] + nota,
                        GRIS,
                        pulsa=True,
                        carga=True,
                    )
                elif tipo == "respuesta":
                    texto = d[0]
                    self._mostrar("Vaini", texto, VERDE, segundos=max(12, min(45, len(texto) / 12)), usar_icono=True)
                elif tipo == "error":
                    self._mostrar("Vaini", d[0], ROJO, segundos=8)
                elif tipo == "ocultar":
                    self.ocultar()
                elif tipo == "confirmar":
                    pregunta, evento, resultado = d
                    self._pendiente = (evento, resultado)
                    self._mostrar("¿Me das permiso?", pregunta, ROJO, botones=True)
        except queue.Empty:
            pass
        self.after(60, self._revisar_cola)

    def _responder_confirmacion(self, valor):
        evento, resultado = self._pendiente
        self._pendiente = None
        resultado["ok"] = valor
        evento.set()
        self.ocultar()

    def _confirmar_desde_hilo(self, pregunta):
        evento, resultado = threading.Event(), {"ok": False}
        self.cola.put(("confirmar", pregunta, evento, resultado))
        evento.wait(timeout=120)
        if not resultado["ok"] and self._pendiente:   # nadie contestó: es un NO
            self._pendiente = None
            self.cola.put(("ocultar",))
        return resultado["ok"]


# ---------- la pantalla ----------
# programas que sacan capturas, en orden de preferencia (en Wayland se usa el portal de escritorio)
CAPTURADORES = (
    ["gnome-screenshot", "-f", "{}"],
    ["grim", "{}"],
    ["spectacle", "-b", "-n", "-f", "-o", "{}"],
    ["scrot", "-o", "{}"],
    ["import", "-window", "root", "{}"],
)
CARPETA_CAPTURAS = os.path.join(CARPETA, "capturas")
# si en la orden dices algo de esto, la captura se le manda a la IA; si no, se borra sin enviarla
PIDE_PANTALLA = re.compile(
    r"\b(pantalla|ventana|captura|ves|veo|mira|mirar|esto|aqui|aca|leer|lee|traduc\w+|resum\w+|error|abierto|screen|dice|significa|sale|pasa)\b"
)


def quiere_pantalla():
    # el interruptor de Ajustes (se lee cada vez, así un cambio vale al instante)
    try:
        with open("user_info.json", "r", encoding="utf-8") as f:
            return json.load(f).get("verpantalla", "yes") in ("yes", "si", "sí")
    except Exception:
        return True


def _no_es_negra(ruta):
    # en Wayland algunos programas sacan una imagen toda negra: no sirve
    try:
        return max(hi for _, hi in Image.open(ruta).convert("RGB").getextrema()) > 0
    except Exception:
        return True


def borrar_captura(ruta):
    try:
        if ruta and os.path.exists(ruta):
            os.remove(ruta)   # la captura no se queda guardada: se borra al terminar la llamada
    except OSError:
        pass


def _es_wayland():
    return bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"


def _capturar_con_screencast():
    interprete = "/usr/bin/python3"
    ayudante = os.path.join(CARPETA, "captura_portal.py")
    res = subprocess.run(
        [interprete, ayudante],
        capture_output=True,
        text=True,
        timeout=95,
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "el portal de capturas rechazó la solicitud")
    ruta = res.stdout.strip()
    if not os.path.isfile(ruta) or os.path.getsize(ruta) == 0:
        raise RuntimeError("el portal no creó la imagen de captura")
    return ruta


def capturar_pantalla():
    """Saca una foto de la pantalla ANTES de mostrar la isla (para que no salga en la imagen).
    Devuelve la ruta, o "" si no pudo (el motivo queda en vaini.log)."""
    os.makedirs(CARPETA_CAPTURAS, exist_ok=True)
    ruta = os.path.join(CARPETA_CAPTURAS, f"pantalla_{os.getpid()}.png")
    if _es_wayland():
        try:
            ruta_portal = _capturar_con_screencast()
            if not _no_es_negra(ruta_portal):
                borrar_captura(ruta_portal)
                raise RuntimeError("ScreenCast devolvió una imagen toda negra")
            return ruta_portal
        except (OSError, subprocess.SubprocessError, RuntimeError) as e:
            print(f"[isla] no pude capturar la pantalla con ScreenCast -> {e}", file=sys.stderr, flush=True)
            return ""

    borrar_captura(ruta)
    motivos = []
    for plantilla in CAPTURADORES:
        nombre = plantilla[0]
        if not shutil.which(nombre):
            motivos.append(f"{nombre}: no instalado")
            continue
        try:
            subprocess.run(
                [p.replace("{}", ruta) for p in plantilla],
                check=True,
                timeout=8,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError) as e:
            motivos.append(f"{nombre}: falló ({type(e).__name__})")
            continue
        if not (os.path.exists(ruta) and os.path.getsize(ruta) > 0):
            motivos.append(f"{nombre}: no creó el archivo")
            continue
        if not _no_es_negra(ruta):
            motivos.append(f"{nombre}: la imagen salió toda negra")
            continue
        return ruta
    borrar_captura(ruta)
    print("[isla] no pude capturar la pantalla -> " + " | ".join(motivos) +
          "   (prueba: python isla.py --probar-captura)", file=sys.stderr, flush=True)
    return ""


def probar_captura():
    """Diagnóstico: prueba cada herramienta de captura y dice cuál sirve en TU escritorio."""
    os.makedirs(CARPETA_CAPTURAS, exist_ok=True)
    print("Sesión:", os.environ.get("XDG_SESSION_TYPE", "?"), "| Escritorio:", os.environ.get("XDG_CURRENT_DESKTOP", "?"), "\n")
    if _es_wayland():
        try:
            ruta = _capturar_con_screencast()
        except (OSError, subprocess.SubprocessError, RuntimeError) as e:
            print(f"  - ScreenCast: falló: {e}")
            return
        if not _no_es_negra(ruta):
            borrar_captura(ruta)
            print("  - ScreenCast: la imagen salió TODA NEGRA")
            return
        print(f"  - ScreenCast: FUNCIONA -> {ruta}")
        print("Vaini capturará una imagen y cerrará la sesión de pantalla.")
        return

    funciona = []
    for plantilla in CAPTURADORES:
        nombre = plantilla[0]
        if not shutil.which(nombre):
            print(f"  - {nombre}: NO está instalado")
            continue
        ruta = os.path.join(CARPETA_CAPTURAS, f"prueba_{nombre}.png")
        try:
            r = subprocess.run([p.replace("{}", ruta) for p in plantilla], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError) as e:
            print(f"  - {nombre}: error al ejecutarlo: {e}")
            continue
        if r.returncode != 0:
            print(f"  - {nombre}: falló (código {r.returncode}) {r.stderr.strip()[:200]}")
        elif not (os.path.exists(ruta) and os.path.getsize(ruta) > 0):
            print(f"  - {nombre}: no creó la imagen")
        elif not _no_es_negra(ruta):
            print(f"  - {nombre}: la imagen salió TODA NEGRA (pasa en Wayland con herramientas de X11)")
        else:
            print(f"  - {nombre}: FUNCIONA -> {ruta}")
            funciona.append(nombre)
    print()
    if funciona:
        print(f"Listo: la isla usará {funciona[0]}. Abre las imágenes de la carpeta capturas/ para verlas y bórralas después.")
    else:
        print("Ninguna sirvió. Instala una herramienta de captura compatible con tu escritorio y vuelve a correr esto.")


# ---------- el hilo que escucha ----------
@contextlib.contextmanager
def abrir_microfono():
    with cerebro.silenciar_stderr():
        microfono = sr.Microphone()
        fuente = microfono.__enter__()
    try:
        yield fuente
    finally:
        try:
            microfono.__exit__(None, None, None)   # se cierra SIEMPRE, así no se acumula audio mientras Vaini piensa o habla
        except Exception:
            pass


def esperar_llamada(isla, r, idioma, es):
    """Abre el micrófono, espera 'Vaini' y devuelve (orden, ruta_de_la_captura). El micrófono se cierra al salir."""
    r.pause_threshold = 0.6
    r.non_speaking_duration = 0.4
    r.dynamic_energy_threshold = True
    with abrir_microfono() as fuente:
        r.adjust_for_ambient_noise(fuente, duration=0.4)

        def oir(timeout, limite):
            try:
                audio = r.listen(fuente, timeout=timeout, phrase_time_limit=limite)
                return r.recognize_google(audio, language=idioma)
            except (sr.WaitTimeoutError, sr.UnknownValueError, sr.RequestError):
                return ""   # silencio, no entendió o sin internet: simplemente sigue esperando

        while True:
            oido = oir(timeout=4, limite=5)
            if not oido:
                continue
            if DEBUG:
                print("oí:", oido, flush=True)
            llamado, orden = separar_palabra_clave(oido)
            if not llamado:
                continue
            captura = capturar_pantalla() if quiere_pantalla() else None   # None = apagado en Ajustes, "" = no se pudo
            isla.cola.put(("listo",))
            if not orden:   # dijo solo "Vaini": ahora espera la orden
                orden = oir(timeout=7, limite=15)
                if not orden:
                    borrar_captura(captura)
                    isla.cola.put(("error", "No te escuché." if es else "I didn't hear you."))
                    continue   # vuelve a esperar la palabra clave
            return orden, captura


def armar_prompt(orden, captura):
    """Devuelve (prompt, estado). estado: "vista" (la captura viaja con la orden), "fallo" (la pedías y no se pudo sacar) o None."""
    if captura is not None and PIDE_PANTALLA.search(limpiar(orden)):
        if not captura:
            return orden, "fallo"
        return (
            orden + "\n\n(La imagen adjunta es una captura de la pantalla actual del usuario, tomada justo cuando te llamó. "
            "Es SU pantalla: úsala para responder sobre lo que ve.)\n" + captura
        ), "vista"
    return orden, None


def atender(isla, sesion, orden, es, captura=None):
    prompt, pantalla = armar_prompt(orden, captura)
    isla.cola.put(("pensando", orden, pantalla))
    if not cerebro.hay_internet():
        isla.cola.put(("error", "Sin internet ahora mismo." if es else "No internet right now."))
        return
    sesion.preparar_turno(prompts.PROMPTS_ESTADO["segundo"])
    respuesta, _ = sesion.responder(prompt)
    if respuesta is None:
        isla.cola.put(("error", "Los modelos están saturados. Intenta en un momento."))
        return
    isla.cola.put(("respuesta", respuesta))
    try:
        cerebro.hablar(respuesta)   # el micrófono está cerrado mientras habla: no se oye a sí misma
    except Exception:
        pass


def escuchar_siempre(isla, user_data, sesion):
    # EL CICLO: esperar "Vaini" -> atender UNA llamada -> volver a esperar. Nada que falle lo detiene.
    r = sr.Recognizer()
    es = user_data.get("language", "es") == "es"
    idioma = "es-ES" if es else "en-US"
    while True:
        try:
            orden, captura = esperar_llamada(isla, r, idioma, es)
            try:
                atender(isla, sesion, orden, es, captura)
            finally:
                borrar_captura(captura)
        except Exception as e:
            print(f"[isla] error: {e}", file=sys.stderr, flush=True)   # queda en vaini.log
            isla.cola.put(("error", f"Algo falló: {e}"))
            time.sleep(3)   # y vuelve a intentarlo


def una_sola_copia():
    # un "candado" en el sistema: si otra isla ya lo tiene, esta se cierra
    candado = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        candado.bind("\0vaini-isla")
    except OSError:
        sys.exit("Vaini ya está escuchando en segundo plano.")
    return candado


def main():
    os.chdir(os.environ.get("VAINI_CARPETA", CARPETA))
    if "--probar-captura" in sys.argv:
        probar_captura()
        return
    candado = una_sola_copia()   # se guarda en una variable para que viva mientras corra el programa
    try:
        with open("user_info.json", "r", encoding="utf-8") as f:
            user_data = json.load(f)
    except FileNotFoundError:
        sys.exit("No encuentro user_info.json. Abre primero ui.py o Main.py para crearlo.")
    if user_data.get("usemicrophone") not in ("yes", "si", "sí"):
        sys.exit("El micrófono está desactivado: actívalo en Ajustes (ui.py) o con /micon.")
    try:
        sesion = cerebro.Sesion(user_data, "segundo")
    except ValueError as e:
        sys.exit(str(e))
    isla = Isla(user_data, sesion)
    threading.Thread(target=escuchar_siempre, args=(isla, user_data, sesion), daemon=True).start()
    print("Vaini escucha en segundo plano. Di «Vaini». (Ctrl+C para salir)")
    try:
        isla.mainloop()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()