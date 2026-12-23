"""Todo lo necesario para que Vaini viva en segundo plano: acceso directo, icono, autoinicio y la isla.
Lo usan instalar_lanzador.py (la primera vez) y ui.py (el interruptor de Ajustes)."""
import os
import stat
import subprocess
import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
HOME = Path.home()
DESTINO = HOME / ".local/share/applications/vaini.desktop"     # el icono del menú de aplicaciones
AUTOINICIO = HOME / ".config/autostart/vaini.desktop"          # abrir la ventana al iniciar sesión (opcional)
ISLA = HOME / ".config/autostart/vaini-isla.desktop"           # la isla escuchando "Vaini" al iniciar sesión


def crear_icono(ruta):
    # un icono sencillo (degradado + letra V); cámbialo por el tuyo cuando quieras
    from PIL import Image, ImageDraw, ImageFont
    base = Image.linear_gradient("L").resize((256, 256)).rotate(45)
    fondo = Image.merge(
        "RGB",
        (
            base.point(lambda v: 40 + v // 6),
            base.point(lambda v: 60 + v // 4),
            base.point(lambda v: 150 + v // 3),
        ),
    )
    try:
        fuente = ImageFont.truetype("DejaVuSans-Bold.ttf", 170)
    except OSError:
        fuente = ImageFont.load_default()
    ImageDraw.Draw(fondo).text((128, 128), "V", fill="white", font=fuente, anchor="mm")
    fondo.save(ruta)


def asegurar_icono(carpeta=CARPETA):
    base = Path(carpeta)
    icono = base / "icono.png"
    if not icono.exists():
        try:
            crear_icono(icono)
        except ImportError:
            pass
    return icono


def crear_lanzador(carpeta, script):
    # Un acceso directo no muestra errores. Este mini script usa el Python del entorno virtual
    # (para que encuentre las librerías) y guarda todo lo que salga en vaini.log.
    dir_trabajo = Path(carpeta)
    ruta_script = Path(script)
    if not ruta_script.is_absolute():
        ruta_script = CARPETA / ruta_script
    ruta = CARPETA / f"lanzar_{ruta_script.stem}.sh"
    log_file = dir_trabajo / "vaini.log"
    ruta.write_text(
        "#!/bin/sh\n"
        f'cd "{dir_trabajo}" || exit 1\n'
        f'export VAINI_CARPETA="{dir_trabajo}"\n'
        f'echo "--- $(date) ---" >> "{log_file}"\n'
        f'exec "{sys.executable}" -u "{ruta_script}" >> "{log_file}" 2>&1\n',
        encoding="utf-8",
    )
    ruta.chmod(ruta.stat().st_mode | stat.S_IXUSR)
    return ruta


def contenido(carpeta, script="ui.py", nombre="Vaini", wmclass=True):
    dir_trabajo = Path(carpeta)
    lanzador = crear_lanzador(dir_trabajo, script)
    return (
        "[Desktop Entry]\nType=Application\n"
        f"Name={nombre}\nComment=Asistente con IA\n"
        f'Exec="{lanzador}"\n'
        f"Path={dir_trabajo}\nIcon={asegurar_icono(dir_trabajo)}\nTerminal=false\nCategories=Utility;\n"
        + ("StartupWMClass=Vaini\n" if wmclass else "")
    )


def escribir(ruta, texto):
    ruta_obj = Path(ruta)
    ruta_obj.parent.mkdir(parents=True, exist_ok=True)
    ruta_obj.write_text(texto, encoding="utf-8")
    ruta_obj.chmod(ruta_obj.stat().st_mode | stat.S_IXUSR)


def crear_acceso_directo(carpeta=CARPETA):
    escribir(DESTINO, contenido(carpeta))
    return DESTINO


def crear_autoinicio_ventana(carpeta=CARPETA):
    escribir(AUTOINICIO, contenido(carpeta))
    return AUTOINICIO


# ---------- la isla ----------
def isla_activa():
    return ISLA.exists()


def activar_isla(carpeta=CARPETA, arrancar=True):
    escribir(ISLA, contenido(carpeta, "isla.py", "Vaini (isla)", wmclass=False))
    if arrancar:
        arrancar_isla()
    return ISLA


def desactivar_isla():
    if ISLA.exists():
        ISLA.unlink()
    detener_isla()


def arrancar_isla():
    # la lanza ya mismo, separada de esta ventana (si ya hay una corriendo, la nueva se cierra sola)
    lanzador = CARPETA / "lanzar_isla.sh"
    if lanzador.exists():
        env = os.environ.copy()
        subprocess.Popen(
            [str(lanzador)],
            env=env,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def detener_isla():
    try:
        patron = f"{sys.executable}.*isla\\.py"
        subprocess.run(["pkill", "-f", patron], check=False, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def quitar_todo():
    quitados = []
    for r in (DESTINO, AUTOINICIO, ISLA):
        if r.exists():
            r.unlink()
            quitados.append(r)
    for r in CARPETA.glob("lanzar_*.sh"):
        r.unlink()
        quitados.append(r)
    detener_isla()
    return quitados
