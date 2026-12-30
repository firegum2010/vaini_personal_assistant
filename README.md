# Vaini — asistente personal con IA

Asistente de voz y texto para Linux hecho en Python con **Gemini**. Abre aplicaciones, lee archivos y páginas web, maneja tareas del sistema (con tu permiso), te ayuda a estudiar y vive en segundo plano: dices **«Vaini»** y aparece una isla, como la Dynamic Island del iPhone.

> Proyecto personal de aprendizaje. Probado en Ubuntu con GNOME.

## Qué hace

- **Ventana de chat** (`ui.py`) con cinco modos, cada uno con su propio historial: General, Voz, Consejos, Trabajo y Enseñanza.
- **Isla en segundo plano** (`isla.py`): escucha la palabra clave «Vaini», responde en voz alta y vuelve a esperar. Si pides algo sobre tu pantalla («mira esto»), le manda una captura que se borra al terminar.
- **Archivos**: adjunta PDF, Word, imágenes, texto, CSV, etc. con el botón *Archivo* o pegando con `Ctrl+V` (imágenes y archivos copiados).
- **Páginas web**: pégale un enlace y lo lee.
- **Sistema y apps**: abrir aplicaciones, notas, actualizar o instalar paquetes (con vista previa y permiso por ventana de contraseña de `pkexec`).
- **Voz natural** con [Piper](https://github.com/rhasspy/piper), con respaldo a espeak/pyttsx3.
- **Memoria**: historial por modo y búsqueda por significado (embeddings).
- **Terminal**: también hay versión de consola en `Main.py`.

## Seguridad

- Nunca se usa `shell=True`; los comandos son fijos o están en lista blanca.
- Las acciones peligrosas piden confirmación explícita.
- Tu contraseña nunca pasa por Python ni por Gemini (la pide el sistema con `pkexec`).
- Cuando el mensaje trae contenido externo (archivos, páginas, capturas), las herramientas del sistema se bloquean en ese turno para evitar inyección de instrucciones.
- Tu clave de Gemini se guarda solo en tu computador (`user_info.json`, que está en `.gitignore`).

## Instalación

Necesitas Python 3.10 o superior.

```bash
git clone https://github.com/firegum2010/vaini_personal_assistant.git
cd vaini_personal_assistant
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Programas del sistema que `pip` no instala:

```bash
sudo apt install python3-tk portaudio19-dev tesseract-ocr tesseract-ocr-spa \
                 wl-clipboard xclip python3-dbus python3-gi \
                 python3-gst-1.0 gstreamer1.0-pipewire \
                 gstreamer1.0-plugins-base gstreamer1.0-plugins-good \
                 gnome-screenshot grim spectacle scrot imagemagick playerctl
```

Voces de Piper: descarga una voz en español (por ejemplo `es_AR-daniela-high`) y ponla en la carpeta `voces/`.

Necesitas una clave de la API de Gemini (gratis en [Google AI Studio](https://aistudio.google.com/)).

## Uso

```bash
python ui.py        # ventana (la primera vez te pide nombre y tu clave de Gemini)
python isla.py      # isla en segundo plano (di «Vaini»)
python Main.py      # versión de terminal
```

Para instalar el icono en el menú y que la isla arranque sola al iniciar sesión:

```bash
python instalar_lanzador.py            # todo
python instalar_lanzador.py --sin-isla # solo el icono
python instalar_lanzador.py --quitar   # desinstalar
```

La isla también se activa o desactiva desde **Ajustes** dentro de la ventana. Si algo no abre, mira `vaini.log`.

### Comandos dentro del chat

`/micon` `/micoff` `/vozon` `/vozoff` `/primero` … `/quinto` (cambian de modo).

## Estructura

| Archivo | Qué hace |
|---|---|
| `cerebro.py` | El «cerebro»: Gemini, historial, archivos, voz. No imprime nada. |
| `ui.py` | Ventana (CustomTkinter) |
| `isla.py` | Segundo plano, palabra clave e isla |
| `segundoplano.py` | Icono, autoinicio y arranque de la isla |
| `Main.py` | Versión de terminal |
| `sistema.py`, `apps.py` | Herramientas que Gemini puede llamar |
| `seguridad.py` | Confirmaciones y bloqueo de herramientas |
| `prompts.py` | Personalidad de cada modo |

## Privacidad

El reconocimiento de voz de la isla usa el servicio de Google, así que el audio se envía a Google mientras escucha. Las capturas y los textos que le pides a Vaini se envían a Gemini. No lo uses con información que no quieras compartir.

## Licencia

[MIT](LICENSE) © 2026 Daniel Rincón Martínez
