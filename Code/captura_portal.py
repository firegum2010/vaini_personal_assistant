"""Captura un fotograma mediante ScreenCast y PipeWire."""
import os
import sys
import tempfile
import uuid

import dbus
from dbus.mainloop.glib import DBusGMainLoop
import gi

gi.require_version("GLib", "2.0")
gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst


PORTAL = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
REQUEST_IFACE = "org.freedesktop.portal.Request"
SCREENCAST_IFACE = "org.freedesktop.portal.ScreenCast"
SESSION_IFACE = "org.freedesktop.portal.Session"


def _request(bus, method, *args):
    loop = GLib.MainLoop()
    state = {"path": None, "code": None, "details": None, "error": None}

    def on_response(code, details, object_path):
        if object_path != state["path"]:
            return
        state["code"] = int(code)
        state["details"] = details
        loop.quit()

    def on_timeout():
        state["error"] = "se agotó el tiempo esperando la respuesta del escritorio"
        loop.quit()
        return GLib.SOURCE_REMOVE

    match = bus.add_signal_receiver(
        on_response,
        signal_name="Response",
        dbus_interface=REQUEST_IFACE,
        path_keyword="object_path",
    )
    timeout_id = None
    try:
        state["path"] = str(method(*args))
        timeout_id = GLib.timeout_add_seconds(90, on_timeout)
        loop.run()
    finally:
        match.remove()
        if timeout_id is not None:
            GLib.source_remove(timeout_id)

    if state["error"]:
        raise RuntimeError(state["error"])
    if state["code"] != 0:
        raise RuntimeError("el usuario canceló o el escritorio denegó ScreenCast")
    return state["details"]


def _token_path():
    data_home = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
    directory = os.path.join(data_home, "vaini_personal_assistant")
    os.makedirs(directory, mode=0o700, exist_ok=True)
    return os.path.join(directory, "screencast-restore-token")


def _load_restore_token(path):
    try:
        with open(path, encoding="utf-8") as file:
            return file.read().strip() or None
    except FileNotFoundError:
        return None


def _save_restore_token(path, token):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(token)
    os.chmod(path, 0o600)


def _remove_restore_token(path):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def _capture_frame(pipewire_fd, stream_id):
    Gst.init(None)
    pipeline = Gst.Pipeline.new("vaini-frame-capture")
    source = Gst.ElementFactory.make("pipewiresrc", "screen")
    convert = Gst.ElementFactory.make("videoconvert", "convert")
    encoder = Gst.ElementFactory.make("pngenc", "encode")
    sink = Gst.ElementFactory.make("filesink", "save")
    if not all((pipeline, source, convert, encoder, sink)):
        raise RuntimeError("faltan elementos GStreamer para capturar desde PipeWire")

    descriptor, image_path = tempfile.mkstemp(prefix="vaini-screen-", suffix=".png")
    os.close(descriptor)
    success = False
    try:
        source.set_property("fd", pipewire_fd)
        source.set_property("path", str(stream_id))
        source.set_property("num-buffers", 1)
        sink.set_property("location", image_path)
        for element in (source, convert, encoder, sink):
            pipeline.add(element)
        if not source.link(convert) or not convert.link(encoder) or not encoder.link(sink):
            raise RuntimeError("no se pudo preparar la tubería de captura PipeWire")
        pipeline.set_state(Gst.State.PLAYING)
        message = pipeline.get_bus().timed_pop_filtered(
            30 * Gst.SECOND,
            Gst.MessageType.ERROR | Gst.MessageType.EOS,
        )
        if message is None:
            raise RuntimeError("PipeWire no entregó un fotograma en 30 segundos")
        if message.type == Gst.MessageType.ERROR:
            error, debug = message.parse_error()
            raise RuntimeError(f"falló GStreamer: {error} ({debug or 'sin detalle'})")
        if os.path.getsize(image_path) == 0:
            raise RuntimeError("GStreamer creó una imagen vacía")
        success = True
        return image_path
    finally:
        pipeline.set_state(Gst.State.NULL)
        if not success:
            try:
                os.remove(image_path)
            except FileNotFoundError:
                pass


def main():
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    portal = dbus.Interface(bus.get_object(PORTAL, PORTAL_PATH), SCREENCAST_IFACE)
    session = None
    token_path = _token_path()
    image_path = None

    try:
        session_info = _request(
            bus,
            portal.CreateSession,
            {
                "handle_token": dbus.String("vaini_" + uuid.uuid4().hex),
                "session_handle_token": dbus.String("vaini_" + uuid.uuid4().hex),
            },
        )
        session = dbus.ObjectPath(str(session_info["session_handle"]))

        source_options = {
            "handle_token": dbus.String("vaini_" + uuid.uuid4().hex),
            "types": dbus.UInt32(1),
            "multiple": dbus.Boolean(False),
            "cursor_mode": dbus.UInt32(2),
            "persist_mode": dbus.UInt32(2),
        }
        restore_token = _load_restore_token(token_path)
        if restore_token:
            source_options["restore_token"] = dbus.String(restore_token)
        _request(bus, portal.SelectSources, session, source_options)

        try:
            start_info = _request(
                bus,
                portal.Start,
                session,
                "",
                {"handle_token": dbus.String("vaini_" + uuid.uuid4().hex)},
            )
        except RuntimeError:
            _remove_restore_token(token_path)
            raise
        new_token = start_info.get("restore_token")
        if new_token:
            _save_restore_token(token_path, str(new_token))
        else:
            _remove_restore_token(token_path)
        streams = start_info.get("streams", [])
        if not streams:
            raise RuntimeError("ScreenCast no devolvió ningún monitor")
        stream_id = int(streams[0][0])

        pipewire_fd = portal.OpenPipeWireRemote(session, {})
        image_path = _capture_frame(pipewire_fd.take(), stream_id)
        print(image_path)
        return 0
    except (dbus.DBusException, OSError, RuntimeError) as e:
        print(f"No se pudo capturar la pantalla con ScreenCast: {e}", file=sys.stderr)
        return 1
    finally:
        if session is not None:
            try:
                dbus.Interface(
                    bus.get_object(PORTAL, session),
                    SESSION_IFACE,
                ).Close()
            except dbus.DBusException as e:
                print(f"No se pudo cerrar la sesión ScreenCast: {e}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
