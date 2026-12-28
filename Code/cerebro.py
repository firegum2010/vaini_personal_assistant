#import some modules
# my own modules
import subprocess
import sys
import shutil
import socket

import seguridad
import sistema
from apps import abrir_app
from explorador import buscar_en_sitio
#modulo basicos
import os
import re
#modulos de la API nueva de Gemini
from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai import errors
#mdulos de voz y audio
import json
import threading
import time
import speech_recognition as sr
import pyttsx3 as tts
import pyaudio
import tempfile
#modulo matematicos
import numpy as np
#modulos de lectura de archivos
import pytesseract
if os.name == "nt":
    #por si el usuario tiene Windows, se le indica la ruta de tesseract.exe
    pytesseract.pytesseract.tesseract_cmd = r'C:\ruta\a\tesseract.exe'
from pypdf import PdfReader
from docx import Document
from PIL import Image, ImageGrab
#modulos de paginas web
import re
from urllib.parse import urlparse
import requests
import bs4
import trafilatura
from contextlib import contextmanager

#incia motor de voz ya no necesario usamos piper


# NOMBRE DEL MODELO: con la librería nueva se pasa el nombre del modelo en cada llamada,
# no una sola vez al crear un "GenerativeModel" como antes.
# Lista de respaldo: si uno da 503 (saturado), 429 (cuota) o 404 (retirado), se prueba el siguiente.
# Probados con tu clave. Los 3.5 y 3.6 a veces dan 503, por eso van primero pero con respaldo.
MODELOS = [
    "gemini-3.5-flash-lite","gemini-3.6-flash",
    "gemini-3.8-flash","gemini-3.7-flash",
    "gemini-3.5-flash", "gemini-flash-latest",
    "gemini-3.1-flash-lite", "gemini-flash-lite-latest",
]
# errores que son culpa del MODELO (no de tu mensaje): con estos se pasa al siguiente
ERRORES_DE_MODELO = (500, 503, 429, 404)
EMBED_MODEL_NAME = "gemini-embedding-001"


ESTADO = "primero" # el ESTADO inicial de la app, puede ser primero, segundo, tercero, cuarto o quinto
CODIGOS_ESTADOS = [
    {"codigo": "3*3*3/", "estado": "tercero"},
    {"codigo": "4*4*4/", "estado": "cuarto"},
    {"codigo": "5*5*5/", "estado": "quinto"},
    {"codigo": "2*2*2/", "estado": "segundo"},
    {"codigo": "1*1*1/", "estado": "primero"},
]
VOICE_PROMPT = "" # el prompt de voz inicial para el llamado de la app
# prompt general: solo arma el chat inicial. Dentro de main() cada ESTADO tiene su propio prompt (se recalcula en cada vuelta)
SYSTEM_PROMPT = ("Eres un asistente personal llamado Vaini. "
                 "Usan una cosmovicion cristiana para consejos de vida, pero no es necesario citar la biblia si el tema no lo amerita. "
                "Estado segundo: es para responder a prompts de voz y dar respuestas cortas y concisas, o sea para pedir un favor; si el usuario mencionó algo simple que tiene que ver con los otros modos, no lo cambies. "
                "Estado primero: es para responder a prompts de texto, y para dar respuestas largas y detalladas. "
                "Estado tercero: es para dar consejos, y para dar respuestas largas y detalladas. "
                "Estado cuarto: es para dar consejos de trabajo o proyectos, y para dar respuestas largas y detalladas. "
                "Estado quinto: es para dar consejos de enseñanza o aprendizaje, y para dar respuestas largas y detalladas. "
                "IMPORTANTE NUNCA OLVIDAR: mira qué intención tiene el usuario para saber qué ESTADO definir. Si es un ESTADO de tercero pon este código al final 3*3*3/, cuarto pon 4*4*4/, quinto pon 5*5*5/, y si es un ESTADO de segundo pon 2*2*2/. ")
DIAS_SEMANA = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
def fecha_hora_actual():
    # fecha y hora REALES del computador, con el día de la semana en español (la IA no tiene reloj propio)
    ahora = time.localtime()
    return f"{DIAS_SEMANA[ahora.tm_wday]} {time.strftime('%Y-%m-%d %H:%M:%S', ahora)}"
# ---------- utilidades ----------
MAX_CHARS_VOZ = 9999999999999999999999999999999999999999999999999999999999999999999999999999999999999
MAX_CHARS_WEB = 0   # máximo de caracteres que Vaini lee en voz alta (0 = leer todo)
#Variables para voz
CARPETA_VOCES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voces")
VOZ_PIPER = "es_AR-daniela-high"
VOZ_PIPER_EN = "en_US-amy-medium"
# respaldo (solo si Piper falla)
VOZ_ES = "es-419+f3"
VOZ_EN = "en-us+f3"
VELOCIDAD_VOZ = 150
#funcion para poder mostrar que el sistema esta trabajando
def avisar(mensaje):
    pass                      # por defecto no hace nada


def _patron_codigo(codigo):
    # "3*3*3/" -> acepta también "3 * 3 * 3 /", "3\*3\*3/" (markdown escapado) y envuelto en negrita **...**
    partes = codigo.rstrip("/").split("*")
    return r"\**[ \t]*" + r"\s*\\?\*\s*".join(re.escape(p) for p in partes) + r"[ \t]*/[ \t]*\**"

def sacar_codigo_estado(texto):
    # Busca los códigos de CODIGOS_ESTADOS en la respuesta de la IA.
    # Devuelve (texto sin códigos, estado encontrado o None). Si hay varios, gana el primero de la lista.
    encontrado = None
    for item in CODIGOS_ESTADOS:
        patron = _patron_codigo(item["codigo"])
        if re.search(patron, texto):
            if encontrado is None:
                encontrado = item["estado"]
            texto = re.sub(patron, " ", texto)
    texto = re.sub(r"[ \t]{2,}", " ", texto)   # el código se cambia por un espacio para no pegar palabras
    return texto.strip(), encontrado

def quitar_codigos(texto):
    return sacar_codigo_estado(texto)[0]

def si_no(respuesta):
    # normaliza lo que escribe el usuario a "yes" / "no"
    return "yes" if respuesta.strip().lower() in ("yes", "y", "si", "sí", "s") else "no"

def guardar_user_data(user_data):
    with open("user_info.json", "w", encoding="utf-8") as f:
        json.dump(user_data, f, ensure_ascii=False, indent=2)

#funcion de cargar el chat, que devuelve una lista de types.Content (formato que espera client.chats.create)
def cargar_chat():
    # cada ESTADO tiene su propia conversación: "primero" usa chat_history.json y los demás chat_history_<estado>.json
    archivo = "chat_history.json" if ESTADO == "primero" else f"chat_history_{ESTADO}.json"
    if not os.path.exists(archivo):
        return []   # primera vez en este modo: conversación vacía
    try:
        with open(archivo, "r", encoding="utf-8") as f:
            chat_history_json = json.load(f)
    except (json.JSONDecodeError, OSError):
        avisar(f"No pude leer {archivo}, empiezo con el chat vacío.")
        return []
    historial = []
    for mensaje in chat_history_json:
        if mensaje.get("role") not in ("user", "model"):
            continue   # mensajes con role null (restos de llamadas a funciones) rompen el chat
        textos = [t for t in mensaje.get("parts", []) if t]  # ignora partes vacías/null
        # limpia el "eco" viejo: ese par ahora va dentro del system_instruction
        textos = [t for t in textos
                  if not (t.startswith("User: ") and "Ignore Age:" in t)
                  and t != "Entendido, tendré esto en cuenta."]
        textos = [quitar_codigos(t) for t in textos]   # limpia códigos de estado que hayan quedado guardados
        textos = [t for t in textos if t]
        if not textos:
            continue
        partes = [types.Part(text=t) for t in textos]
        if historial and historial[-1].role == mensaje["role"]:
            historial[-1].parts.extend(partes)   # dos turnos seguidos del mismo rol se juntan (Gemini los quiere alternados)
        else:
            historial.append(types.Content(role=mensaje["role"], parts=partes))
    while historial and historial[0].role != "user":
        historial.pop(0)   # el historial siempre debe empezar con un mensaje del usuario
    return historial
# funcion para guardar el chat, que recibe un objeto chat y guarda su historial en un archivo JSON
def guardar_chat(chat):
    # chat.get_history() devuelve la lista de types.Content de la sesión actual
    chat_history = []
    for message in chat.get_history():
        if message.role not in ("user", "model"):
            continue
        #cada parte es un types.Part, el texto está en parte.text; se quitan los códigos de estado
        partes = [quitar_codigos(parte.text) for parte in message.parts if parte.text is not None]
        partes = [p for p in partes if p]
        if partes:
            chat_history.append({"role": message.role, "parts": partes})
    #si hay un estado guardelo en un json diferente
    if ESTADO != "primero":
        archivo = f"chat_history_{ESTADO}.json"
    else:
        archivo = "chat_history.json"
    with open(archivo, "w", encoding="utf-8") as f:
        json.dump(chat_history, f, ensure_ascii=False, indent=2)

def _juntar(historial, nuevos):
    # agrega mensajes al historial; si dos seguidos tienen el mismo rol los junta (Gemini los quiere alternados)
    for c in nuevos:
        if historial and historial[-1].role == c.role:
            historial[-1].parts.extend(c.parts)
        else:
            historial.append(c)
    return historial

def _ultimo_intercambio(chat):
    # el último mensaje del usuario y su respuesta, sin códigos de estado
    h = chat.get_history()[-2:]
    if len(h) < 2 or h[0].role != "user":
        return []
    copia = []
    for c in h:
        partes = [types.Part(text=quitar_codigos(p.text)) for p in c.parts if p.text]
        partes = [p for p in partes if p.text]
        if partes:
            copia.append(types.Content(role=c.role, parts=partes))
    return copia

def cambiar_de_estado(nuevo_estado, chat, client, instruccion, llevar_contexto=False):
    # Cada ESTADO tiene su propia conversación. Al cambiar: se guarda la del estado que se deja,
    # se carga la del estado nuevo (vacía si es la primera vez) y se devuelve el chat nuevo.
    # llevar_contexto=True copia el último intercambio, para que el modo nuevo sepa de qué venían hablando.
    global ESTADO
    if nuevo_estado == ESTADO:
        return chat
    if chat.get_history():
        guardar_chat(chat)   # se guarda con el ESTADO viejo (todavía no se ha cambiado)
    ultimo = _ultimo_intercambio(chat) if llevar_contexto else []
    ESTADO = nuevo_estado
    historial = _juntar(cargar_chat(), ultimo)
    return crear_chat(client, MODELOS[0], instruccion, historial)

# personalidad de Vaini, cada una para cada ESTADO (antes estaba dentro de main)
# funcion para armar la instruccion del sistema, que recibe los datos del usuario y devuelve un string con la instruccion completa
def armar_instruccion(user_data):
    # los datos del usuario van aquí, una sola vez por sesión y sin guardarse en chat_history.json
    return (SYSTEM_PROMPT +
            f"Datos del usuario: nombre {user_data['name']}, edad {user_data['age']}, "
            f"ignorar edad: {user_data['ignore']}.")
# funcion para crear un chat, que recibe el cliente, el modelo, la instruccion y el historial, y devuelve un objeto chat
def limpiar_historial(historial):
    # Gemini solo acepta roles "user" y "model", alternados, y empezando por "user".
    # Aquí se tiran los mensajes con role None / vacíos y se juntan los que se repiten.
    limpio = []
    for c in historial or []:
        if getattr(c, "role", None) not in ("user", "model") or not c.parts:
            continue
        if not limpio and c.role != "user":
            continue
        if limpio and limpio[-1].role == c.role:
            limpio[-1] = types.Content(role=c.role, parts=list(limpio[-1].parts) + list(c.parts))
        else:
            limpio.append(types.Content(role=c.role, parts=list(c.parts)))
    return limpio

def crear_chat(client, modelo, instruccion, historial):
    historial = limpiar_historial(historial)
    # el chat queda amarrado al modelo con el que se crea, por eso hay que recrearlo para cambiar de modelo
    # (la hora NO va aquí: client.chats.create no tiene ese parámetro; viaja dentro de la instruccion)
    return client.chats.create(
        model=modelo,
        config=types.GenerateContentConfig(system_instruction=instruccion, tools=[abrir_app, buscar_en_sitio, *sistema.HERRAMIENTAS]), # aqui van las extenciones de otros coidgo para funciones que peude usar la ia
        history=historial,
    )
# funcion para idenificar el error y si de modelo usa otro modelo de respaldo
def enviar_con_fallback(client, chat, instruccion, mensaje):
    # Devuelve (respuesta, chat). Si TODOS los modelos fallan devuelve (None, chat) y NO corta el programa.
    historial = chat.get_history()   # copia de la conversación hasta ahora
    for modelo in MODELOS:
        try:
            chat_nuevo = crear_chat(client, modelo, instruccion, historial)
            respuesta = chat_nuevo.send_message(mensaje)
            if modelo != MODELOS[0]:
                avisar(f"El modelo {MODELOS[0]} dio error, se usó {modelo} como respaldo.")
                 # responde con otro modelo de respaldo, no el principal
            return respuesta, chat_nuevo
        except errors.APIError as e:
            if e.code in ERRORES_DE_MODELO:
                avisar(f"El modelo {modelo} no está disponible (error {e.code}), probando otro...")
                time.sleep(1)
                continue
            raise   # otro error (clave mala, mensaje inválido...): cambiar de modelo no lo arregla
    return None, chat

# definir funcion que genera el embedding (vector numérico) de un texto/prompt
def conoceme(client, prompt):
    #genera el embedding del prompt actual del usuario, usando la funcion embedding de gemini (API nueva)
    resultado = client.models.embed_content(model=EMBED_MODEL_NAME, contents=prompt)
    # la nueva API devuelve resultado.embeddings, una lista (por si mandás varios textos a la vez);
    # como mandamos uno solo, usamos el primero y sacamos sus valores numéricos
    return resultado.embeddings[0].values

#con esta funcion podemos guardar el embedding del prompt actual en un archivo json, para poder compararlo con futuros prompts y ver si son similares o no
def guardar_embedding(embedding, texto):
    try:
        with open("notas.json", "r", encoding="utf-8") as f:
            resultado = json.load(f)
    except FileNotFoundError:
        resultado = []
    resultado.append({
        "texto": texto,
        # convertimos a lista normal de Python por si el embedding viene en otro tipo de dato
        "embedding": list(embedding)
    })
    with open("notas.json", "w", encoding="utf-8") as f:
        json.dump(resultado, f, ensure_ascii=False, indent=2)
    return resultado

#aqui podemos cargar los embeddings guardados en el archivo json, para poder compararlo con futuros prompts y ver si son similares o no
def cargar_embeddings():
    try:
        with open("notas.json", "r", encoding="utf-8") as f:
            resultado = json.load(f)
    except FileNotFoundError:
        resultado = []
    return resultado

#con esta funcion con el moudlo numpy podemos comparar el embedding del prompt actual con los embeddings guardados en el archivo json, y ver si son similares o no
def comparar_embeddings(embedding_actual, embeddings_guardados):
    # si todavía no hay ninguna nota guardada, no hay nada que comparar
    if not embeddings_guardados:
        return None, 0
    similitud = []
    for item in embeddings_guardados:
        embedding_guardado = np.array(item["embedding"])
        nsimilitud = np.dot(embedding_actual, embedding_guardado) / (np.linalg.norm(embedding_actual) * np.linalg.norm(embedding_guardado))
        similitud.append((nsimilitud, item))
    similitud_sorteada = sorted(similitud, key=lambda x: x[0], reverse=True)
    #devolvemos la nota mas alta similitud, que es la primera en la lista ordenada
    return similitud_sorteada[0][1]["texto"], similitud_sorteada[0][0]  # devuelve el texto y la similitud del embedding más similar
# funcion para identificar tipo de archivo
def encontrar_rutas_existentes(texto):
    extensiones = r"(?:pdf|docx|jpg|jpeg|png|bmp|txt|json|py|md|csv)"
    # Windows: C:\carpeta\archivo.ext   |   Linux/Mac: /carpeta/archivo.ext
    patron = (
        r'[A-Za-z]:\\[^\r\n"<>|?*]*?\.' + extensiones + r'\b'
        r'|/(?:[^/\r\n"]+/)*[^/\r\n"]*?\.' + extensiones + r'\b'
    )
    rutas = [m.group(0) for m in re.finditer(patron, texto, flags=re.IGNORECASE)]
    rutas_existentes = [ruta for ruta in rutas if os.path.exists(ruta)]
    return rutas, rutas_existentes
#funcion para identificar el tipo de archivo, que recibe la ruta y devuelve el tipo de archivo (pdf, docx, imagen o desconocido)
def identificar_archivo(ruta):
    extension = os.path.splitext(ruta)[1].lower()
    if extension == ".pdf":
        return "pdf"
    elif extension == ".docx":
        return "docx"
    elif extension in [".jpg", ".jpeg", ".png", ".bmp"]:
        return "imagen"
    else:
        return "desconocido"
#funcion que lee archivos si hay de los disponibles lo lee ocn su modulo, pero si no, lo lee como texto planoy devuelve eso
def leer_archivos(ruta):
    tipo = identificar_archivo(ruta)
    if tipo == "pdf":
        reader = PdfReader(ruta)
        texto = ""
        for page in reader.pages:
            texto += page.extract_text() + "\n"
        return texto
    elif tipo == "docx":
        doc = Document(ruta)
        texto = ""
        for para in doc.paragraphs:
            texto += para.text + "\n"
        return texto
    elif tipo == "imagen":
        imagen = Image.open(ruta)
        if imagen is not None:
            texto = pytesseract.image_to_string(imagen, lang='spa')  # Cambia 'spa' a 'eng' si quieres inglés
            return texto
    elif tipo == "desconocido":
        # esto es para leer otro tipo de archivos
        try:
            with open(ruta, 'r', encoding='utf-8') as f:
                texto = f.read()
                if texto.strip() == "":
                    return "El archivo está vacío."
                return texto
            
        except Exception as e:  
            avisar(f"Error al intentar leer el archivo: {e}")
            return "No se pudo leer el archivo."
    else:
        return "Tipo de archivo no soportado."
#funcion para ajustar el volumen del motor de voz
#funcion para que hable usa hablar(tu texto aqui)
def limpiar_para_voz(texto):
    # quita lo que suena mal al leerlo en voz alta: códigos de estado, markdown, emojis y textos larguísimos
    texto = quitar_codigos(texto)
    texto = re.sub(r"[*#_`>~|]", "", texto)
    texto = re.sub(r"[\U00010000-\U0010FFFF☀-➿️‍]", "", texto)
    texto = re.sub(r"\s+", " ", texto).strip()
    if MAX_CHARS_VOZ and len(texto) > MAX_CHARS_VOZ:
        # corta en el último punto/signo antes del límite para no dejar frases a medias
        corte = max(texto.rfind(".", 0, MAX_CHARS_VOZ), texto.rfind("?", 0, MAX_CHARS_VOZ), texto.rfind("!", 0, MAX_CHARS_VOZ))
        texto = texto[:corte + 1] if corte > MAX_CHARS_VOZ // 3 else texto[:MAX_CHARS_VOZ]
    return texto
def _hablar_piper(texto, voz):
    # True si habló con Piper; False si algo falló (así hablar() pasa al respaldo)
    modelo = os.path.join(CARPETA_VOCES, voz + ".onnx")
    reproductor = shutil.which("paplay") or shutil.which("aplay")
    if not os.path.exists(modelo) or not reproductor:
        return False
    fd, ruta_wav = tempfile.mkstemp(suffix=".wav")   # archivo temporal REAL: aquí nace ruta_wav
    os.close(fd)
    try:
        r = subprocess.run(
            [sys.executable, "-m", "piper", "-m", voz, "--data-dir", CARPETA_VOCES,
             "-f", ruta_wav, "--", texto],
            capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            avisar(f"Piper falló: {r.stderr.strip()[-200:]}")
            return False
        subprocess.run([reproductor, ruta_wav], timeout=120)
        return True
    except (subprocess.TimeoutExpired, OSError) as e:
        avisar(f"Piper no pudo hablar: {e}")
        return False
    finally:
        if os.path.exists(ruta_wav):
            os.remove(ruta_wav)

def _hablar_espeak(texto, idioma):
    if not shutil.which("espeak-ng"):
        return False
    voz = VOZ_ES if idioma == "es" else VOZ_EN
    try:
        r = subprocess.run(["espeak-ng", "-v", voz, "-s", str(VELOCIDAD_VOZ), "--", texto], timeout=120)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return r.returncode == 0

def _hablar_pyttsx3(texto):
    try:
        engine = tts.init()
        voices = engine.getProperty('voices')
        engine.setProperty('voice', (voices[1] if len(voices) > 1 else voices[0]).id)
        engine.setProperty('rate', 165)
        engine.say(texto)
        engine.runAndWait()
    except Exception as e:
        avisar(f"La voz de respaldo (pyttsx3) no está disponible: {e}")


def hablar(texto):
    try:
        with open("user_info.json", "r", encoding="utf-8") as f:
            user_data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        user_data = {}  # todavía no hay archivo: es un usuario nuevo
    if user_data.get("listentovaini") not in ("yes", "sí", "si"):
        return  # el usuario no quiere escuchar la voz (o aún no eligió)
    texto = limpiar_para_voz(texto)
    if not texto:
        return
    idioma = user_data.get("language", "es")
    voz = VOZ_PIPER if idioma == "es" else VOZ_PIPER_EN
    if _hablar_piper(texto, voz):
        return
    if _hablar_espeak(texto, idioma):               # 2. espeak-ng
        return
    _hablar_pyttsx3(texto)                          # 3. pyttsx3

def hay_internet():
    # True si se puede llegar al servidor de Gemini (DNS + conexión)
    try:
        socket.create_connection(("generativelanguage.googleapis.com", 443), timeout=3).close()
        return True
    except OSError:
        return False
@contextmanager
def silenciar_stderr():
    # ALSA/JACK escriben en el canal de errores del sistema (descriptor 2), no en el de Python
    sys.stderr.flush()
    copia = os.dup(2)
    nulo = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(nulo, 2)
        yield
    finally:
        os.dup2(copia, 2)
        os.close(copia)
        os.close(nulo)

# funcion de escuchar r siendo el reconocedor de voz y source siendo el micrófono,
#  y configurando el microfono para escuchar y reconocer la voz del usuario, y devolviendo el texto reconocido
def escuchar(timeout=None):
    # timeout: segundos que espera a que empieces a hablar (None = espera para siempre, como antes)
    r = sr.Recognizer()
    with silenciar_stderr():
        with sr.Microphone() as source:
            r.adjust_for_ambient_noise(source, duration=1)
            try:
                audio = r.listen(source, timeout=timeout)
            except sr.WaitTimeoutError:
                return ""
    try:
        return r.recognize_google(audio, language="es-ES")
    except sr.UnknownValueError:
        return ""
    except sr.RequestError:
        return ""
#algo para quitar los primpt de voz de la IA, para que no se confunda y no repita lo que dice la IA
def detectar_url(texto):
    patron = r'https?://[^\s]+|www\.[^\s]+'

    coincidencia = re.search(patron, texto)

    if coincidencia:
        url = coincidencia.group(0).rstrip(".,!?;:)")

        if url.startswith("www."):
            url = "https://" + url

        try:
            resultado = urlparse(url)

            if resultado.scheme in ("http", "https") and "." in resultado.netloc:
                return {
                    "es_url": True,
                    "url": url
                }
        except Exception:
            pass

    return {
        "es_url": False,
        "url": None
    }
#funcion para extraer el contenido de una pagina web, que recibe la url y devuelve el contenido de la pagina web
def pagina_web(url):
    try:
        response = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
    except requests.exceptions.RequestException as e:
        return f"Error al acceder a la página web: {e}"
    # response.content (bytes) y no response.text: así trafilatura detecta bien las tildes
    contenido = trafilatura.extract(response.content)
    if not contenido:
        return "No se pudo extraer el contenido de la página web."
    if MAX_CHARS_WEB and len(contenido) > MAX_CHARS_WEB:   # 0 = sin límite
        contenido = contenido[:MAX_CHARS_WEB] + "\n[... texto recortado ...]"
    return contenido


# ---------- Sesión: lo que el cerebro tiene que recordar de un mensaje al siguiente ----------

def capturar_pantalla():
    """Captura la pantalla actual y devuelve un objeto PIL.Image (o None si falla)."""
    try:
        img = ImageGrab.grab()
        if img is not None:
            img.thumbnail((1280, 720))
            return img.convert("RGB")
    except Exception:
        pass

    # Respaldo en Linux (X11 / Wayland) usando herramientas del sistema
    fd, ruta_tmp = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        for cmd in (
            ["grim", ruta_tmp],
            ["scrot", "-z", ruta_tmp],
            ["gnome-screenshot", "-f", ruta_tmp],
        ):
            if shutil.which(cmd[0]):
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=8)
                if res.returncode == 0 and os.path.exists(ruta_tmp) and os.path.getsize(ruta_tmp) > 0:
                    with Image.open(ruta_tmp) as im:
                        copia = im.convert("RGB")
                        copia.thumbnail((1280, 720))
                        return copia
    except Exception:
        pass
    finally:
        if os.path.exists(ruta_tmp):
            try:
                os.remove(ruta_tmp)
            except OSError:
                pass
    return None


class Sesion:
    def __init__(self, user_data, estado="primero"):
        # Crea el cliente de Gemini y el chat inicial. Lanza ValueError si no hay clave de API.
        global ESTADO
        ESTADO = estado   # antes de cargar_chat(), que lee el historial de ese estado
        load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
        api_key = user_data.get("api_key") or os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("API key not found. Please set GEMINI_API_KEY in .env or provide it in user_info.json.")
        self.user_data = user_data
        self.client = genai.Client(api_key=api_key)
        self.instruccion = armar_instruccion(user_data)
        self.chat = crear_chat(self.client, MODELOS[0], self.instruccion, cargar_chat())

    def preparar_turno(self, system_prompt, cambiar_estado=False):
        # Arma la instrucción de ESTE turno (prompt del modo + datos + fecha) y recrea el chat conservando el historial
        self.instruccion = (system_prompt +
                            f"Datos del usuario: nombre {self.user_data['name']}, edad {self.user_data['age']}, "
                            f"ignorar edad: {self.user_data['ignore']}."
                            f" Estado actual: {ESTADO}."
                            f" Cambiar de estado?: {cambiar_estado}."
                            f" Fecha y hora actual del usuario: {fecha_hora_actual()}."
                            " Si te preguntan la hora o la fecha, responde con esa; nunca la inventes.")
        self.chat = crear_chat(self.client, MODELOS[0], self.instruccion, self.chat.get_history())

    def cambiar_estado(self, nuevo_estado, llevar_contexto=False):
        self.chat = cambiar_de_estado(nuevo_estado, self.chat, self.client, self.instruccion, llevar_contexto)

    def responder(self, prompt, imagenes_extra=None, contexto_extra=None):
        # Todo lo que pasa entre "el usuario escribió" y "Vaini respondió". Sin print ni input.
        # Devuelve (texto_respuesta, estado_nuevo_o_None), o (None, None) si todos los modelos fallaron.
        seguridad.bloquear(False)
        archi = ""
        imagenes = []
        _, rutas_existentes = encontrar_rutas_existentes(prompt)
        for ruta in rutas_existentes:
            archi += leer_archivos(ruta) + "\n"
            if identificar_archivo(ruta) == "imagen":
                foto = Image.open(ruta)
                foto.thumbnail((1024, 1024))            # la achica para gastar menos cuota
                imagenes.append(foto)
        info_url = detectar_url(prompt)
        if info_url["es_url"]:
            avisar("Leyendo la página...")
            texto_web = pagina_web(info_url["url"])
            archi += (f"\nContenido de la página {info_url['url']}:\n"
                      f"<contenido_web>\n{texto_web}\n</contenido_web>\n")
        if rutas_existentes or info_url["es_url"]:
            seguridad.bloquear(True)

        # embedding del prompt ACTUAL. Si falla (503/429) el chat sigue, solo sin memoria extra
        try:
            embedding_actual = conoceme(self.client, prompt)
        except Exception as e:
            avisar(f"La memoria RAG no está disponible ahora: {e}")
            embedding_actual = None
        texto_relevante, puntaje = None, 0
        if embedding_actual is not None:
            texto_relevante, puntaje = comparar_embeddings(embedding_actual, cargar_embeddings())

        # mensaje final (con contexto extra si el puntaje es alto)
        if texto_relevante is not None and puntaje > 0.8:
            prompt_final = f"Contexto relevante de antes: {texto_relevante}\nPregunta actual: {prompt}"
        else:
            prompt_final = prompt
        if contexto_extra:
            prompt_final = f"Contexto de pantalla / sesión: {contexto_extra}\n{prompt_final}"
        if archi != "":
            prompt_final += "\n\nContenido del archivo:\n" + archi

        fotos_totales = list(imagenes)
        if imagenes_extra:
            for foto in imagenes_extra:
                if foto is not None:
                    copia = foto.copy()
                    copia.thumbnail((1280, 720))
                    fotos_totales.append(copia)

        response, self.chat = enviar_con_fallback(self.client, self.chat, self.instruccion, [prompt_final] + fotos_totales)
        if response is None:
            return None, None
        texto_respuesta = response.text or "No pude generar una respuesta, intenta de nuevo."
        texto_respuesta, nuevo_estado = sacar_codigo_estado(texto_respuesta)
        if not texto_respuesta:
            texto_respuesta = "No pude generar una respuesta, intenta de nuevo."
        guardar_chat(self.chat)   # se guarda ANTES de que la terminal hable: si la voz falla, no se pierde la conversación
        if embedding_actual is not None:
            guardar_embedding(embedding_actual, prompt)
        return texto_respuesta, nuevo_estado