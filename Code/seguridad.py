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