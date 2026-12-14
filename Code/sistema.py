import glob
import ipaddress
import os
import re
import shlex
import subprocess
import sys
import urllib.parse
import webbrowser

import seguridad

MAX_SALIDA = 2000   # máximo de caracteres que le devolvemos a Gemini (se guarda en el historial)
SIN_SALIDA = "(el comando no devolvió nada)"   # lo que devuelve _correr cuando todo salió bien pero sin texto


# ---------- base común ----------
def _correr(comando, timeout=10):
    """Ejecuta un comando (SIEMPRE una lista, nunca shell=True) y devuelve un texto."""
    try:
        r = subprocess.run(comando, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return f"Falta el comando '{comando[0]}' en este sistema."
    except subprocess.TimeoutExpired:
        return "El comando tardó demasiado y lo cancelé."
    salida = (r.stdout + r.stderr).strip()
    if r.returncode != 0:
        return f"El comando falló (código {r.returncode}): {salida[:300]}"
    return salida[:MAX_SALIDA] or SIN_SALIDA


# ---------- 1. SOLO LECTURA: comandos fijos, la IA solo elige cuál ----------
COMANDOS_LECTURA = {
    "disco": ["df", "-h", "/"],
    "memoria": ["free", "-h"],
    "tiempo_encendido": ["uptime", "-p"],
    "wifi": ["nmcli", "-t", "-f", "active,ssid", "dev", "wifi"],
    "cpu": ["uptime"],                                               # incluye la carga promedio
    "procesos": ["ps", "-eo", "pid,comm,%cpu,%mem", "--sort=-%cpu"],  # los que más CPU gastan
    "ip_local": ["hostname", "-I"],
    "sistema": ["uname", "-srm"],
}
LIMITE_LINEAS = {"procesos": 8}   # de estos comandos solo se devuelven las primeras N líneas


def _bateria():
    baterias = glob.glob("/sys/class/power_supply/BAT*")
    if not baterias:
        return "Este equipo no tiene batería (parece un computador de escritorio)."
    partes = []
    for b in baterias:
        try:
            with open(os.path.join(b, "capacity")) as f:
                carga = f.read().strip()
            with open(os.path.join(b, "status")) as f:
                estado = f.read().strip()
        except OSError:
            continue
        partes.append(f"{os.path.basename(b)}: {carga}% ({estado})")
    return "; ".join(partes) or "No pude leer la batería."


def info_sistema(que: str) -> str:
    """Consulta información del computador del usuario (solo lectura).
    Opciones válidas para 'que': disco (espacio libre), memoria (RAM), cpu (carga del procesador),
    procesos (los que más CPU gastan), tiempo_encendido (hace cuánto está prendido el PC),
    wifi (redes y cuál está activa), ip_local, sistema (versión de Linux), bateria.
    """
    clave = que.strip().lower()
    if clave == "bateria":
        return _bateria()
    if clave not in COMANDOS_LECTURA:
        return f"No tengo '{que}'. Opciones: {', '.join(list(COMANDOS_LECTURA) + ['bateria'])}."
    salida = _correr(COMANDOS_LECTURA[clave])
    if clave in LIMITE_LINEAS:
        salida = "\n".join(salida.splitlines()[:LIMITE_LINEAS[clave]])
    return salida


# ---------- 2. ACTUALIZAR APPS: comandos fijos, la IA no puede cambiar nada ----------
def ver_actualizaciones() -> str:
    """Dice cuántas aplicaciones del sistema tienen actualización pendiente y cuáles son (solo lectura)."""
    try:
        r = subprocess.run(["apt", "list", "--upgradable"], capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        return "Este sistema no usa apt, no puedo revisar actualizaciones."
    except subprocess.TimeoutExpired:
        return "apt tardó demasiado en responder."
    # la primera línea es "Listing..." y las demás son "paquete/repositorio versión ..."
    paquetes = [linea.split("/")[0] for linea in r.stdout.splitlines() if "/" in linea]
    if not paquetes:
        return "No hay actualizaciones pendientes."
    muestra = ", ".join(paquetes[:15])
    resto = f" y {len(paquetes) - 15} más" if len(paquetes) > 15 else ""
    return f"Hay {len(paquetes)} paquetes por actualizar: {muestra}{resto}."


def _como_admin(comando, timeout=1800):
    """Corre un comando FIJO con permisos de administrador usando pkexec: GNOME abre su propia ventana de
    contraseña (la contraseña nunca pasa por Python ni por Gemini). Devuelve (ok, mensaje)."""
    try:
        r = subprocess.run(comando, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return False, "Falta 'pkexec' en este sistema (paquete polkit)."
    except subprocess.TimeoutExpired:
        return False, "La operación tardó demasiado y la cancelé."
    if r.returncode in (126, 127):
        return False, "No se pudo obtener permiso de administrador (cancelaste la contraseña o no estás autorizado)."
    if r.returncode != 0:
        return False, f"Terminó con error (código {r.returncode}): {(r.stdout + r.stderr).strip()[-300:]}"
    return True, "ok"


def actualizar_apps() -> str:
    """Actualiza las aplicaciones del sistema con apt. Muestra al usuario qué se va a actualizar, le pide
    confirmación y su contraseña de administrador en una ventana del sistema; no recibe ningún parámetro."""
    if seguridad.bloqueado:
        return seguridad.MENSAJE_BLOQUEO
    try:
        r = subprocess.run(["apt", "list", "--upgradable"], capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        return "Este sistema no usa apt."
    except subprocess.TimeoutExpired:
        return "apt tardó demasiado en responder."
    paquetes = [linea.split("/")[0] for linea in r.stdout.splitlines() if "/" in linea]
    if not paquetes:
        return "No hay actualizaciones pendientes (según la última revisión del sistema)."
    muestra = ", ".join(paquetes[:12])
    resto = f" y {len(paquetes) - 12} más" if len(paquetes) > 12 else ""
    if not seguridad.confirmar(f"Vaini quiere actualizar {len(paquetes)} paquetes con permisos de administrador:\n"
                               f"{muestra}{resto}\n\nTe pedirá tu contraseña en una ventana del sistema.\n¿Continúo?"):
        return "El usuario canceló la actualización."
    # comando FIJO (no lleva nada que venga de la IA), por eso es seguro usar sh -c para encadenar los dos pasos
    ok, mensaje = _como_admin(["pkexec", "/bin/sh", "-c",
                               "apt-get update && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y"])
    return f"Actualicé {len(paquetes)} paquetes." if ok else f"No se actualizó: {mensaje}"


# ---------- 2b. INSTALAR: la IA solo da el NOMBRE; el comando es fijo ----------
# nombres de paquete de Debian/Ubuntu: minúsculas, números, + . - (y no pueden empezar por "-": sería una opción)
_PATRON_APT = re.compile(r"^[a-z0-9][a-z0-9+.\-]{1,99}$")
# nombres de módulos de pip: letras, números, . _ -
_PATRON_PIP = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,99}$")


def instalar_paquete(nombre: str) -> str:
    """Instala un programa del sistema con apt (por ejemplo: vlc, git, htop). Muestra al usuario qué se va a
    instalar, le pide confirmación y su contraseña de administrador en una ventana del sistema.
    Para librerías de Python usa instalar_modulo_python."""
    if seguridad.bloqueado:
        return seguridad.MENSAJE_BLOQUEO
    nombre = nombre.strip().lower()
    if not _PATRON_APT.match(nombre):
        return f"'{nombre}' no es un nombre de paquete válido."
    # ¿existe en los repositorios? (apt-cache no necesita permisos de administrador)
    try:
        r = subprocess.run(["apt-cache", "policy", nombre], capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        return "Este sistema no usa apt."
    except subprocess.TimeoutExpired:
        return "apt tardó demasiado en responder."
    candidato = next((l.split(":", 1)[1].strip() for l in r.stdout.splitlines()
                      if l.strip().startswith("Candidate:")), "(none)")
    if candidato == "(none)":
        return f"No encontré el paquete '{nombre}' en los repositorios."
    # simulación (-s): apt dice qué instalaría, sin tocar nada y sin permisos de administrador
    try:
        sim = subprocess.run(["apt-get", "-s", "install", nombre], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return "apt tardó demasiado en responder."
    if sim.returncode != 0:
        return f"No se puede instalar '{nombre}': {(sim.stdout + sim.stderr).strip()[-200:]}"
    nuevos = [l.split()[1] for l in sim.stdout.splitlines() if l.startswith("Inst ") and len(l.split()) > 1]
    if not nuevos:
        return f"'{nombre}' ya está instalado y actualizado."
    extras = [n for n in nuevos if n != nombre]
    detalle = f"Se instalarán {len(nuevos)} paquetes"
    if extras:
        detalle += f" (además: {', '.join(extras[:8])}{' y más' if len(extras) > 8 else ''})"
    if not seguridad.confirmar(f"Vaini quiere instalar '{nombre}' (versión {candidato}) con permisos de administrador.\n"
                               f"{detalle}.\n\nTe pedirá tu contraseña en una ventana del sistema.\n¿Continúo?"):
        return "El usuario canceló la instalación."
    ok, mensaje = _como_admin(["pkexec", "env", "DEBIAN_FRONTEND=noninteractive",
                               "apt-get", "install", "-y", nombre])
    return f"Instalé '{nombre}'." if ok else f"No se instaló '{nombre}': {mensaje}"


def instalar_modulo_python(nombre: str) -> str:
    """Instala una librería de Python (por ejemplo: requests, numpy) con pip, solo dentro del entorno virtual
    de Vaini y SIN sudo. El usuario debe confirmar. Hay que reiniciar Vaini para usarla."""
    if seguridad.bloqueado:
        return seguridad.MENSAJE_BLOQUEO
    nombre = nombre.strip()
    if not _PATRON_PIP.match(nombre):
        return f"'{nombre}' no es un nombre de módulo válido."
    if not seguridad.confirmar(f"Vaini quiere instalar el módulo de Python '{nombre}' con pip.\n¿Continúo?"):
        return "El usuario canceló la instalación."
    # sys.executable = el Python que está corriendo Vaini (el del .venv), así no toca el Python del sistema
    return _correr([sys.executable, "-m", "pip", "install", nombre], timeout=300)


# ---------- 3. COMANDO LIBRE: lo más riesgoso, por eso tiene muchas barreras ----------
# Se revisan TODOS los pedazos del comando, no solo el primero (por ejemplo "env sudo ls" o "find . -delete").
BLOQUEADOS = {
    # administrador y cuentas
    "sudo", "su", "doas", "pkexec", "passwd",
    # borrar o destruir
    "rm", "rmdir", "dd", "mkfs", "shred", "truncate", "mv", "ln", "chmod", "chown",
    "-delete", "-exec", "-execdir",
    # apagar / matar procesos
    "shutdown", "reboot", "poweroff", "halt", "kill", "pkill", "killall",
    # intérpretes y envoltorios que permitirían saltarse la lista
    "bash", "sh", "zsh", "dash", "python", "python3", "perl", "ruby", "node",
    "env", "nohup", "xargs", "nice", "timeout", "watch", "eval", "exec", "busybox",
    # mandar datos a internet
    "curl", "wget", "nc", "ncat", "scp", "ssh", "rsync", "ftp",
}
SENSIBLES = (".env", "user_info", ".ssh", ".gnupg", "chat_history", "notas.json", "/etc/shadow")


def ejecutar_comando_terminal(comando: str) -> str:
    """Ejecuta UN comando de terminal simple (sin pipes ni ';') y devuelve su salida.
    El usuario debe confirmarlo antes de ejecutarse. No permite sudo ni borrar archivos."""
    if seguridad.bloqueado:
        return seguridad.MENSAJE_BLOQUEO
    # 1. partir en lista, SIN shell: ';', '|', '&&' y '$(...)' no funcionan, son solo texto
    try:
        partes = shlex.split(comando)
    except ValueError:
        return "El comando está mal escrito."
    if not partes:
        return "Comando vacío."
    # 2. lista negra (revisa el nombre base: "/bin/rm" cuenta como "rm")
    for p in partes:
        if os.path.basename(p) in BLOQUEADOS:
            return f"Bloqueado: '{p}' no está permitido."
    if any(s in p for p in partes for s in SENSIBLES):
        return "Bloqueado: ese comando toca archivos privados de Vaini o del sistema."
    # 3. confirmación escrita por el usuario en el teclado (Gemini no puede responder esto)
    if not seguridad.confirmar(f"Vaini quiere ejecutar: {comando}\n¿Lo ejecuto?"):
        return "El usuario canceló el comando."
    # 4. ejecutar con timeout, 5. salida recortada
    return _correr(partes, timeout=10)


# ---------- 4. MÚSICA Y VIDEO (playerctl: sirve con Spotify, VLC, YouTube en el navegador, etc.) ----------
# Necesita:  sudo apt install playerctl
ACCIONES_REPRODUCCION = {
    "play": "play", "pause": "pause", "pausa": "pause",
    "alternar": "play-pause", "play_pause": "play-pause",
    "siguiente": "next", "next": "next",
    "anterior": "previous", "previous": "previous",
    "detener": "stop", "stop": "stop",
}


def _reproductores():
    """Lista de reproductores abiertos (spotify, vlc, firefox.instance...), [] si no hay, None si falta playerctl."""
    try:
        r = subprocess.run(["playerctl", "-l"], capture_output=True, text=True, timeout=5)
    except FileNotFoundError:
        return None
    except subprocess.TimeoutExpired:
        return []
    return [linea.strip() for linea in r.stdout.splitlines() if linea.strip()]


def _playerctl(argumentos, reproductor=""):
    abiertos = _reproductores()
    if abiertos is None:
        return "Falta instalar playerctl (sudo apt install playerctl)."
    if not abiertos:
        return "No hay ningún reproductor abierto (Spotify, VLC...). Puedes pedirme que abra uno."
    comando = ["playerctl"]
    if reproductor.strip():
        quiere = reproductor.strip().lower()
        elegido = next((p for p in abiertos if p.lower() == quiere or p.lower().startswith(quiere + ".")), None)
        if elegido is None:
            return f"No veo el reproductor '{reproductor}'. Abiertos: {', '.join(abiertos)}."
        comando += ["-p", elegido]
    return _correr(comando + argumentos, timeout=5)


def controlar_reproduccion(accion: str, reproductor: str = "") -> str:
    """Controla la música o el video que está sonando en el computador.
    accion: play, pausa, alternar (play/pausa), siguiente, anterior o detener.
    reproductor (opcional): spotify, vlc, etc. Si se omite, se usa el que esté activo.
    """
    if seguridad.bloqueado:
        return seguridad.MENSAJE_BLOQUEO
    clave = accion.strip().lower()
    comando = ACCIONES_REPRODUCCION.get(clave)
    if comando is None:
        return f"No conozco la acción '{accion}'. Opciones: play, pausa, alternar, siguiente, anterior, detener."
    salida = _playerctl([comando], reproductor)
    return f"Listo: {clave}." if salida == SIN_SALIDA else salida


def cancion_actual() -> str:
    """Dice qué está sonando ahora (reproductor, artista, canción) y si está en play o en pausa. Solo lectura."""
    salida = _playerctl(["metadata", "--format", "{{playerName}}: {{artist}} - {{title}} ({{status}})"])
    return "No hay nada sonando." if salida == SIN_SALIDA else salida


# ---------- 5. VOLUMEN DEL COMPUTADOR (pactl) ----------
# OJO: este NO es el volumen de la voz de Vaini (ese lo cambia Main.py con "sube/baja el volumen").
def _volumen_actual():
    m = re.search(r"(\d+)%", _correr(["pactl", "get-sink-volume", "@DEFAULT_SINK@"]))
    return int(m.group(1)) if m else None


def controlar_volumen(accion: str, valor: int = 10) -> str:
    """Controla el volumen del computador (no la voz de Vaini).
    accion: subir o bajar (cambian 'valor' puntos, por defecto 10), fijar (lo deja en 'valor', de 0 a 100),
    silenciar, activar_sonido o consultar.
    """
    clave = accion.strip().lower()
    if clave not in ("subir", "bajar", "fijar", "silenciar", "activar_sonido", "consultar"):
        return f"No conozco la acción '{accion}'. Opciones: subir, bajar, fijar, silenciar, activar_sonido, consultar."
    if clave == "consultar":
        actual = _volumen_actual()
        if actual is None:
            return "No pude leer el volumen (¿falta pactl?)."
        silencio = "yes" in _correr(["pactl", "get-sink-mute", "@DEFAULT_SINK@"]).lower()
        return f"El volumen está al {actual}%" + (" y está silenciado." if silencio else ".")
    if seguridad.bloqueado:
        return seguridad.MENSAJE_BLOQUEO
    if clave in ("silenciar", "activar_sonido"):
        salida = _correr(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "1" if clave == "silenciar" else "0"])
        if salida != SIN_SALIDA:
            return salida
        return "Silenciado." if clave == "silenciar" else "Sonido activado."
    try:
        valor = int(valor)
    except (TypeError, ValueError):
        return "El valor debe ser un número entero."
    if clave == "fijar":
        if not 0 <= valor <= 100:
            return "Para fijar el volumen, el valor va de 0 a 100."
        destino = valor
    else:
        if not 1 <= valor <= 50:
            return "Para subir o bajar, el valor va de 1 a 50."
        actual = _volumen_actual()
        if actual is None:
            return "No pude leer el volumen (¿falta pactl?)."
        destino = max(0, min(100, actual + (valor if clave == "subir" else -valor)))   # nunca pasa de 100%
    salida = _correr(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{destino}%"])
    return f"Volumen al {destino}%." if salida == SIN_SALIDA else salida


# ---------- 6. OTRAS ACCIONES ÚTILES ----------
def bloquear_pantalla() -> str:
    """Bloquea la pantalla del computador (para volver a entrar hay que escribir la contraseña)."""
    if seguridad.bloqueado:
        return seguridad.MENSAJE_BLOQUEO
    salida = _correr(["loginctl", "lock-session"])
    return "Pantalla bloqueada." if salida == SIN_SALIDA else salida


ACCIONES_ENERGIA = {
    "suspender": ["systemctl", "suspend"],
    "apagar": ["systemctl", "poweroff"],
    "reiniciar": ["systemctl", "reboot"],
}


def energia(accion: str) -> str:
    """Suspende, apaga o reinicia el computador. Siempre pide confirmación al usuario.
    accion: suspender, apagar o reiniciar.
    """
    if seguridad.bloqueado:
        return seguridad.MENSAJE_BLOQUEO
    clave = accion.strip().lower()
    if clave not in ACCIONES_ENERGIA:
        return f"No conozco '{accion}'. Opciones: {', '.join(ACCIONES_ENERGIA)}."
    if not seguridad.confirmar(f"Vaini quiere {clave} el equipo. Guarda tu trabajo antes.\n¿Continúo?"):
        return "El usuario canceló la acción."
    try:
        r = subprocess.run(ACCIONES_ENERGIA[clave])   # sin timeout: al suspender, el comando vuelve cuando el PC despierta
    except FileNotFoundError:
        return "Este sistema no tiene systemctl."
    return f"Listo: {clave}." if r.returncode == 0 else f"No pude {clave} (código {r.returncode})."


def abrir_pagina(url: str) -> str:
    """Abre una página web en el navegador del usuario. Solo direcciones http o https públicas."""
    if seguridad.bloqueado:
        return seguridad.MENSAJE_BLOQUEO
    url = url.strip()
    if len(url) > 2000 or any(c.isspace() or ord(c) < 32 for c in url):
        return "La dirección no es válida."
    if url.lower().startswith("www."):
        url = "https://" + url
    partes = urllib.parse.urlparse(url)
    host = (partes.hostname or "").lower()
    if partes.scheme not in ("http", "https") or "." not in host:
        return "Solo abro direcciones web http o https."
    interna = host == "localhost" or host.endswith(".local")   # nada de la red interna ni de tu propio PC
    try:
        ip = ipaddress.ip_address(host)
        interna = interna or ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        pass
    if interna:
        return "No abro direcciones internas."
    return f"Abrí {url} en el navegador." if webbrowser.open(url) else "No pude abrir el navegador."


# ---------- lista para Main.py: así, si agregas una función nueva, solo la sumas aquí ----------
HERRAMIENTAS = [
    info_sistema, ver_actualizaciones, actualizar_apps,
    instalar_paquete, instalar_modulo_python, ejecutar_comando_terminal,
    controlar_reproduccion, cancion_actual, controlar_volumen,
    bloquear_pantalla, energia, abrir_pagina,
]