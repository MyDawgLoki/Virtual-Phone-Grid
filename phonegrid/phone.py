"""One connected phone: scrcpy video stream in, touch/key events out.

Speaks the scrcpy server protocol directly (server version pinned by
SCRCPY_VERSION), so the only native dependency is PyAV for H.264 decoding.
"""
import os
import random
import socket
import struct
import threading
import time

from PySide6.QtGui import QImage

from . import adb

SCRCPY_VERSION = "3.3.1"
SERVER_JAR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "vendor", f"scrcpy-server-v{SCRCPY_VERSION}")
DEVICE_JAR = "/data/local/tmp/scrcpy-server.jar"

# Control message types and Android constants
MSG_KEYCODE, MSG_TEXT, MSG_TOUCH, MSG_SCROLL = 0, 1, 2, 3
ACTION_DOWN, ACTION_UP, ACTION_MOVE = 0, 1, 2
POINTER_FINGER = 0xFFFFFFFFFFFFFFFE  # scrcpy's generic finger id (-2)

KEY_HOME, KEY_BACK, KEY_APP_SWITCH = 3, 4, 187

_port_lock = threading.Lock()
_next_port = 27183


def _alloc_port():
    global _next_port
    with _port_lock:
        _next_port += 1
        return _next_port


def _recv_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("stream closed")
        buf += chunk
    return bytes(buf)


class Phone:
    """Connection to a single device. Thread-safe for send_* calls."""

    def __init__(self, serial, max_size=720, bit_rate=2_000_000, max_fps=30):
        self.serial = serial
        self.max_size = max_size
        self.bit_rate = bit_rate
        self.max_fps = max_fps
        self.status = "Connecting…"
        self.image = None           # latest QImage, already scaled for display
        self.frame_size = (0, 0)    # device video size; touch coords use this
        self.target_size = None     # (w, h) in device pixels the UI wants
        self.version = 0            # bumps on every new image
        self._ctrl = None
        self._ctrl_lock = threading.Lock()
        self._server = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        for s in (self._ctrl,):
            try:
                s and s.close()
            except OSError:
                pass
        if self._server:
            self._server.kill()

    # ---------- connection + video ----------

    def _run(self):
        while not self._stop.is_set():
            try:
                self._session()
            except Exception as e:  # reconnect on any failure
                self.status = f"Reconnecting… ({e.__class__.__name__})"
            self._cleanup()
            self._stop.wait(2)

    def _cleanup(self):
        with self._ctrl_lock:
            if self._ctrl:
                try:
                    self._ctrl.close()
                except OSError:
                    pass
                self._ctrl = None
        if self._server:
            self._server.kill()
            self._server = None

    def _session(self):
        import av  # imported here so the demo mode works without PyAV

        while not adb.boot_completed(self.serial):
            self.status = "Booting…"
            if self._stop.wait(2):
                return
        if not os.path.isfile(SERVER_JAR):
            self.status = "scrcpy-server missing (run scripts\\setup.ps1)"
            raise FileNotFoundError(SERVER_JAR)

        self.status = "Starting stream…"
        adb.run("push", SERVER_JAR, DEVICE_JAR, serial=self.serial)
        scid = random.randint(0, 0x7FFFFFFF)
        port = _alloc_port()
        adb.run("forward", f"tcp:{port}", f"localabstract:scrcpy_{scid:08x}", serial=self.serial)
        self._server = adb.popen(
            "shell", f"CLASSPATH={DEVICE_JAR}", "app_process", "/", "com.genymobile.scrcpy.Server",
            SCRCPY_VERSION, f"scid={scid:08x}", "log_level=warn", "tunnel_forward=true",
            "audio=false", "control=true", f"max_size={self.max_size}",
            f"video_bit_rate={self.bit_rate}", f"max_fps={self.max_fps}",
            "send_device_meta=false", "send_dummy_byte=true", "send_codec_meta=true",
            "send_frame_meta=true", "clipboard_autosync=false", "power_off_on_close=false",
            serial=self.serial)

        video = self._connect(port, expect_dummy=True)
        ctrl = self._connect(port, expect_dummy=False)
        with self._ctrl_lock:
            self._ctrl = ctrl
        threading.Thread(target=self._drain, args=(ctrl,), daemon=True).start()

        codec_id, w, h = struct.unpack(">III", _recv_exact(video, 12))
        self.frame_size = (w, h)
        self.status = ""
        decoder = av.CodecContext.create("h264", "r")
        config = b""
        try:
            while not self._stop.is_set():
                pts_flags, size = struct.unpack(">QI", _recv_exact(video, 12))
                data = _recv_exact(video, size)
                if pts_flags & (1 << 63):  # codec config (SPS/PPS): prepend to next packet
                    config = data
                    continue
                if config:
                    data, config = config + data, b""
                try:
                    frames = decoder.decode(av.Packet(data))
                except av.error.FFmpegError:
                    continue
                for frame in frames:
                    self._publish(frame)
        finally:
            video.close()

    def _connect(self, port, expect_dummy):
        deadline = time.time() + 15
        while time.time() < deadline and not self._stop.is_set():
            s = socket.create_connection(("127.0.0.1", port), timeout=5)
            try:
                if expect_dummy:
                    if s.recv(1):  # server is up when the dummy byte arrives
                        s.settimeout(None)
                        return s
                else:
                    s.settimeout(None)
                    return s
            except OSError:
                pass
            s.close()
            time.sleep(0.2)
        raise TimeoutError("scrcpy server did not start")

    @staticmethod
    def _drain(sock):
        try:
            while sock.recv(4096):
                pass
        except OSError:
            pass

    def _publish(self, frame):
        self.frame_size = (frame.width, frame.height)
        tw, th = self.target_size or (frame.width, frame.height)
        tw, th = max(2, min(tw, frame.width)), max(2, min(th, frame.height))
        arr = frame.to_ndarray(width=tw, height=th, format="rgb24")
        img = QImage(arr.data, tw, th, arr.strides[0], QImage.Format.Format_RGB888).copy()
        self.image = img
        self.version += 1

    # ---------- control ----------

    def _send(self, payload):
        with self._ctrl_lock:
            if not self._ctrl:
                return
            try:
                self._ctrl.sendall(payload)
            except OSError:
                pass

    def touch(self, action, nx, ny):
        """Touch at normalised coords (0..1) in this device's own resolution."""
        w, h = self.frame_size
        if not w:
            return
        x = int(min(max(nx, 0.0), 1.0) * (w - 1))
        y = int(min(max(ny, 0.0), 1.0) * (h - 1))
        pressure = 0 if action == ACTION_UP else 0xFFFF
        self._send(struct.pack(">BBQiiHHHii", MSG_TOUCH, action, POINTER_FINGER,
                               x, y, w, h, pressure, 0, 0))

    def scroll(self, nx, ny, hscroll, vscroll):
        w, h = self.frame_size
        if not w:
            return

        def fp(v):  # scrcpy encodes scroll as i16 fixed point of v/16
            return int(max(-1.0, min(1.0, v / 16)) * 0x7FFF)

        self._send(struct.pack(">BiiHHhhi", MSG_SCROLL, int(nx * (w - 1)), int(ny * (h - 1)),
                               w, h, fp(hscroll), fp(vscroll), 0))

    def key(self, keycode, meta=0):
        for action in (ACTION_DOWN, ACTION_UP):
            self._send(struct.pack(">BBiii", MSG_KEYCODE, action, keycode, 0, meta))

    def text(self, s):
        data = s.encode("utf-8")[:300]
        self._send(struct.pack(">BI", MSG_TEXT, len(data)) + data)
