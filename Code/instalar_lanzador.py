"""Crea el 'destino' de Vaini: un acceso directo en el menú de aplicaciones de Ubuntu.

Uso (desde la carpeta del proyecto, con el entorno virtual activado):
    python instalar_lanzador.py              crea el acceso directo
    python instalar_lanzador.py --autoinicio además, abre Vaini al iniciar sesión
    python instalar_lanzador.py --quitar     lo borra todo
"""
import argparse
import os
import stat
import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
HOME = Path.home()
DESTINO = HOME / ".local/share/applications/vaini.desktop"
AUTOINICIO = HOME / ".config/autostart/vaini.desktop"


def crear_icono(ruta):
    # un icono sencillo (degradado + letra V) para que haya algo que mostrar; cámbialo por el tuyo cuando quieras
    from PIL import Image, ImageDraw, ImageFont
    base = Image.linear_gradient("L").resize((256, 256)).rotate(45)
    fondo = Image.merge("RGB", (base.point(lambda v: 40 + v // 6), base.point(lambda v: 60 + v // 4), base.point(lambda v: 150 + v // 3)))
    dib = ImageDraw.Draw(fondo)
    try:
        fuente = ImageFont.truetype("DejaVuSans-Bold.ttf", 170)
    except OSError:
        fuente = ImageFont.load_default()
    dib.text((128, 128), "V", fill="white", font=fuente, anchor="mm")
    fondo.save(ruta)


def contenido(carpeta, icono):
    interfaz = CARPETA / "interfaz.py"
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Vaini\n"
        "Comment=Asistente con IA\n"
        f'Exec="{sys.executable}" "{interfaz}"\n'      # el Python del entorno virtual, para que encuentre las librerías
        f"Path={carpeta}\n"                       # la carpeta donde viven user_info.json y los chats
        f"Icon={icono}\n"
        "Terminal=false\n"
        "Categories=Utility;\n"
        "StartupWMClass=Vaini\n"
    )


def escribir(ruta, texto):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(texto, encoding="utf-8")
    ruta.chmod(ruta.stat().st_mode | stat.S_IXUSR)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--carpeta", default=str(CARPETA), help="carpeta con user_info.json (por defecto, la de interfaz.py)")
    p.add_argument("--autoinicio", action="store_true", help="abrir Vaini al iniciar sesión")
    p.add_argument("--quitar", action="store_true", help="borrar el acceso directo y el autoinicio")
    a = p.parse_args()

    if a.quitar:
        for r in (DESTINO, AUTOINICIO):
            if r.exists():
                r.unlink(); print("Borrado:", r)
        return
    if not (CARPETA / "interfaz.py").exists():
        sys.exit("No encuentro interfaz.py junto a este script.")
    icono = CARPETA / "icono.png"
    if not icono.exists():
        try:
            crear_icono(icono); print("Icono de ejemplo creado:", icono)
        except ImportError:
            print("(Pillow no está instalado: sin icono. Pon un icono.png en la carpeta y vuelve a correr esto.)")
    texto = contenido(a.carpeta, icono)
    escribir(DESTINO, texto); print("Acceso directo creado:", DESTINO)
    if a.autoinicio:
        escribir(AUTOINICIO, texto); print("Autoinicio activado:", AUTOINICIO)
    print("Busca «Vaini» en el menú de aplicaciones. Si no aparece, cierra sesión y vuelve a entrar.")


if __name__ == "__main__":
    main()