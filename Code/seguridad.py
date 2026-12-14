# Interruptor de seguridad compartido por todas las herramientas de Vaini.
# Main.py lo PRENDE cuando el mensaje trae contenido externo (página web, documento o foto)
# y lo APAGA al inicio de cada turno. Las funciones que HACEN cosas lo revisan.
#
# IMPORTANTE: en los otros archivos usa "import seguridad" y lee "seguridad.bloqueado".
# NO uses "from seguridad import bloqueado": eso copia el valor y nunca se entera de los cambios.

bloqueado = False

MENSAJE_BLOQUEO = ("Bloqueado: este mensaje trae contenido externo (página, documento o imagen) "
                   "y por seguridad no puedo ejecutar acciones en este turno.")


def bloquear(valor: bool) -> None:
    global bloqueado
    bloqueado = bool(valor)


def confirmar(pregunta: str) -> bool:
    """Pregunta al usuario y devuelve True (sí) o False (no).
    Por defecto usa el teclado (input). La UI puede reemplazarla:  seguridad.confirmar = mi_funcion
    Las herramientas de sistema.py SIEMPRE la llaman como seguridad.confirmar(...), nunca con 'from ... import'."""
    respuesta = input(f"\n{pregunta} (s/n) ")
    return respuesta.strip().lower() in ("s", "si", "sí", "y", "yes")