"""Instala Vaini en tu computador: icono en el menú + la isla que escucha "Vaini" y arranca sola al iniciar sesión.

Uso (desde la carpeta del proyecto, con el entorno virtual activado):
    python instalar_lanzador.py                 instala todo y arranca la isla ya
    python instalar_lanzador.py --sin-isla      solo el icono del menú
    python instalar_lanzador.py --autoinicio    además, abre la ventana de Vaini al iniciar sesión
    python instalar_lanzador.py --quitar        lo borra todo y detiene la isla
(La isla también se puede activar o desactivar desde Ajustes dentro de Vaini.)
"""
import argparse
import sys

import segundoplano as sp


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--carpeta", default=str(sp.CARPETA), help="carpeta con user_info.json (por defecto, la de ui.py)")
    p.add_argument("--sin-isla", action="store_true", help="no instalar la isla en segundo plano")
    p.add_argument("--autoinicio", action="store_true", help="abrir la ventana de Vaini al iniciar sesión")
    p.add_argument("--quitar", action="store_true", help="borrar todo y detener la isla")
    a = p.parse_args()

    if a.quitar:
        for r in sp.quitar_todo():
            print("Borrado:", r)
        return
    for archivo in ("ui.py", "isla.py"):
        if not (sp.CARPETA / archivo).exists():
            sys.exit(f"No encuentro {archivo} junto a este script.")
    print("Acceso directo creado:", sp.crear_acceso_directo(a.carpeta))
    if a.autoinicio:
        print("La ventana se abrirá al iniciar sesión:", sp.crear_autoinicio_ventana(a.carpeta))
    if not a.sin_isla:
        print("Isla instalada (arranca sola al iniciar sesión):", sp.activar_isla(a.carpeta, arrancar=False))
        sp.arrancar_isla()
        print("Isla escuchando ahora mismo. Di «Vaini».")
    print(f"Si algo no abre, mira los errores en: {a.carpeta}/vaini.log")
    print("Busca «Vaini» en el menú de aplicaciones. Si no aparece, cierra sesión y vuelve a entrar.")


if __name__ == "__main__":
    main()