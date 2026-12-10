"""Acceso a las ventanas de Cisco Packet Tracer, y solo a ellas (Windows).

Todo lo que el MCP hace en el equipo pasa por este módulo:

* Solo acepta ventanas cuyo proceso sea Packet Tracer (``PacketTracer.exe``).
  Las demás ventanas del equipo no se pueden listar, capturar ni controlar.
* Las capturas se sacan de la propia ventana con ``PrintWindow``. Funcionan
  aunque Packet Tracer esté detrás de otras ventanas y nunca muestran el resto
  del escritorio.
* El teclado se manda con mensajes de Windows directo a la ventana del
  dispositivo. No mueve el mouse, no usa el portapapeles y no roba el foco,
  así que puedes seguir usando el equipo mientras se configuran los equipos.
* Los clics se intentan primero igual (mensajes a la ventana). Si Packet Tracer
  no reacciona, se usa el modo "rápido": trae la ventana un instante, hace el
  clic y devuelve el mouse y el foco a donde estaban.
"""

from __future__ import annotations

import ctypes
import os
import sys
import time
from dataclasses import dataclass

from PIL import Image

ES_WINDOWS = sys.platform == "win32"

PROCESOS_PT = {
    p.strip().lower()
    for p in os.environ.get(
        "PT_MCP_PROCESOS", "PacketTracer.exe,PacketTracer7.exe,PacketTracer8.exe,PacketTracer9.exe"
    ).split(",")
    if p.strip()
}


try:  # el mensaje llega tal cual a Claude (sin traza) si es un ToolError del SDK de MCP
    from mcp.server.mcpserver.exceptions import ToolError as _ErrorBase
except ImportError:  # mcp 1.x
    try:
        from mcp.server.fastmcp.exceptions import ToolError as _ErrorBase
    except ImportError:
        _ErrorBase = RuntimeError


class ErrorVentana(_ErrorBase):
    """Error controlado que se devuelve tal cual a Claude."""


@dataclass
class VentanaPT:
    hwnd: int
    titulo: str
    x: int
    y: int
    ancho: int
    alto: int
    minimizada: bool

    def como_dict(self) -> dict:
        return {"titulo": self.titulo, "x": self.x, "y": self.y, "ancho": self.ancho,
                "alto": self.alto, "minimizada": self.minimizada}


# ---------------------------------------------------------------------------
# Lógica pura (también se usa en las pruebas, sin Windows)
# ---------------------------------------------------------------------------

def elegir_ventana(ventanas: list[VentanaPT], titulo: str | None) -> VentanaPT:
    """Elige la ventana de Packet Tracer que corresponde a ``titulo``.

    Sin título: la ventana principal (la que se llama "Cisco Packet Tracer", o la
    más grande). Con título: coincidencia exacta (R1, S1, PC0...) y, si no hay,
    la ventana más pequeña que lo contenga (las de dispositivo son más pequeñas
    que la principal).
    """
    if not ventanas:
        raise ErrorVentana(
            "No encontré ninguna ventana de Cisco Packet Tracer abierta. Ábrelo con la "
            "actividad cargada (puede quedar detrás de otras ventanas, pero no cerrado).")
    if not titulo or not titulo.strip():
        principales = [v for v in ventanas if "packet tracer" in v.titulo.lower()]
        return max(principales or ventanas, key=lambda v: v.ancho * v.alto)
    t = titulo.strip().lower()
    exactas = [v for v in ventanas if v.titulo.strip().lower() == t]
    if exactas:
        return exactas[0]
    parciales = [v for v in ventanas if t in v.titulo.lower()]
    if parciales:
        return min(parciales, key=lambda v: v.ancho * v.alto)
    nombres = ", ".join(sorted({v.titulo for v in ventanas}))
    raise ErrorVentana(
        f"No hay ninguna ventana de Packet Tracer llamada '{titulo}'. "
        f"Ventanas de Packet Tracer abiertas: {nombres}. Para abrir un dispositivo haz "
        "clic en su icono en la topología (captura la ventana principal primero).")


def hubo_cambio(antes: Image.Image | None, despues: Image.Image | None,
                umbral: float = 0.003) -> bool:
    """True si entre dos capturas cambió más del ``umbral`` de los píxeles.

    Se compara una miniatura en gris, así el parpadeo del cursor de la consola no
    cuenta como cambio.
    """
    if antes is None or despues is None:
        return True
    a = antes.convert("L").resize((240, max(1, round(240 * antes.height / antes.width))))
    b = despues.convert("L").resize(a.size)
    pa, pb = a.tobytes(), b.tobytes()
    distintos = sum(1 for x, y in zip(pa, pb) if abs(x - y) > 24)
    return distintos / len(pa) > umbral


def imagen_vacia(img: Image.Image) -> bool:
    extremos = img.convert("RGB").getextrema()
    return all(lo == hi for lo, hi in extremos)


# ---------------------------------------------------------------------------
# Win32
# ---------------------------------------------------------------------------

if ES_WINDOWS:  # pragma: no cover - solo se ejecuta en Windows
    from ctypes import wintypes as wt

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    try:
        dwmapi = ctypes.WinDLL("dwmapi")
    except OSError:
        dwmapi = None

    # Coordenadas en píxeles reales aunque Windows esté al 125 % o 150 %.
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass

    def _f(dll, nombre, res, *args):
        fn = getattr(dll, nombre)
        fn.restype = res
        fn.argtypes = list(args)
        return fn

    class RECT(ctypes.Structure):
        _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG), ("bottom", wt.LONG)]

    class POINT(ctypes.Structure):
        _fields_ = [("x", wt.LONG), ("y", wt.LONG)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                    ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                    ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                    ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                    ("biClrImportant", wt.DWORD)]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wt.DWORD * 3)]

    ULONG_PTR = ctypes.c_size_t

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                    ("dwFlags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                    ("time", wt.DWORD), ("dwExtraInfo", ULONG_PTR)]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wt.DWORD), ("wParamL", wt.WORD), ("wParamH", wt.WORD)]

    class _UINPUT(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wt.DWORD), ("u", _UINPUT)]

    WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    EnumWindows = _f(user32, "EnumWindows", wt.BOOL, WNDENUMPROC, wt.LPARAM)
    IsWindow = _f(user32, "IsWindow", wt.BOOL, wt.HWND)
    IsWindowVisible = _f(user32, "IsWindowVisible", wt.BOOL, wt.HWND)
    IsIconic = _f(user32, "IsIconic", wt.BOOL, wt.HWND)
    GetWindowTextLengthW = _f(user32, "GetWindowTextLengthW", ctypes.c_int, wt.HWND)
    GetWindowTextW = _f(user32, "GetWindowTextW", ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
    GetWindowThreadProcessId = _f(user32, "GetWindowThreadProcessId", wt.DWORD, wt.HWND,
                                  ctypes.POINTER(wt.DWORD))
    GetWindowRect = _f(user32, "GetWindowRect", wt.BOOL, wt.HWND, ctypes.POINTER(RECT))
    ClientToScreen = _f(user32, "ClientToScreen", wt.BOOL, wt.HWND, ctypes.POINTER(POINT))
    ScreenToClient = _f(user32, "ScreenToClient", wt.BOOL, wt.HWND, ctypes.POINTER(POINT))
    ChildWindowFromPointEx = _f(user32, "ChildWindowFromPointEx", wt.HWND, wt.HWND, POINT, wt.UINT)
    ShowWindow = _f(user32, "ShowWindow", wt.BOOL, wt.HWND, ctypes.c_int)
    SetWindowPos = _f(user32, "SetWindowPos", wt.BOOL, wt.HWND, wt.HWND, ctypes.c_int,
                      ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT)
    PostMessageW = _f(user32, "PostMessageW", wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    GetForegroundWindow = _f(user32, "GetForegroundWindow", wt.HWND)
    SetForegroundWindow = _f(user32, "SetForegroundWindow", wt.BOOL, wt.HWND)
    BringWindowToTop = _f(user32, "BringWindowToTop", wt.BOOL, wt.HWND)
    AttachThreadInput = _f(user32, "AttachThreadInput", wt.BOOL, wt.DWORD, wt.DWORD, wt.BOOL)
    GetKeyboardState = _f(user32, "GetKeyboardState", wt.BOOL, ctypes.POINTER(ctypes.c_ubyte))
    SetKeyboardState = _f(user32, "SetKeyboardState", wt.BOOL, ctypes.POINTER(ctypes.c_ubyte))
    VkKeyScanW = _f(user32, "VkKeyScanW", ctypes.c_short, wt.WCHAR)
    MapVirtualKeyW = _f(user32, "MapVirtualKeyW", wt.UINT, wt.UINT, wt.UINT)
    GetCursorPos = _f(user32, "GetCursorPos", wt.BOOL, ctypes.POINTER(POINT))
    SetCursorPos = _f(user32, "SetCursorPos", wt.BOOL, ctypes.c_int, ctypes.c_int)
    SendInput = _f(user32, "SendInput", wt.UINT, wt.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
    GetWindowDC = _f(user32, "GetWindowDC", wt.HDC, wt.HWND)
    ReleaseDC = _f(user32, "ReleaseDC", ctypes.c_int, wt.HWND, wt.HDC)
    PrintWindow = _f(user32, "PrintWindow", wt.BOOL, wt.HWND, wt.HDC, wt.UINT)
    CreateCompatibleDC = _f(gdi32, "CreateCompatibleDC", wt.HDC, wt.HDC)
    CreateCompatibleBitmap = _f(gdi32, "CreateCompatibleBitmap", wt.HBITMAP, wt.HDC,
                                ctypes.c_int, ctypes.c_int)
    SelectObject = _f(gdi32, "SelectObject", wt.HGDIOBJ, wt.HDC, wt.HGDIOBJ)
    DeleteObject = _f(gdi32, "DeleteObject", wt.BOOL, wt.HGDIOBJ)
    DeleteDC = _f(gdi32, "DeleteDC", wt.BOOL, wt.HDC)
    GetDIBits = _f(gdi32, "GetDIBits", ctypes.c_int, wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT,
                   ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wt.UINT)
    OpenProcess = _f(kernel32, "OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
    CloseHandle = _f(kernel32, "CloseHandle", wt.BOOL, wt.HANDLE)
    QueryFullProcessImageNameW = _f(kernel32, "QueryFullProcessImageNameW", wt.BOOL, wt.HANDLE,
                                    wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD))
    GetCurrentThreadId = _f(kernel32, "GetCurrentThreadId", wt.DWORD)
    if dwmapi is not None:
        DwmGetWindowAttribute = _f(dwmapi, "DwmGetWindowAttribute", ctypes.c_long, wt.HWND,
                                   wt.DWORD, ctypes.POINTER(RECT), wt.DWORD)

# Constantes
WM_KEYDOWN, WM_KEYUP, WM_CHAR = 0x0100, 0x0101, 0x0102
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_LBUTTONDBLCLK = 0x0200, 0x0201, 0x0202, 0x0203
WM_RBUTTONDOWN, WM_RBUTTONUP, WM_MBUTTONDOWN, WM_MBUTTONUP = 0x0204, 0x0205, 0x0207, 0x0208
WM_MOUSEWHEEL = 0x020A
MK_LBUTTON, MK_RBUTTON, MK_MBUTTON = 0x0001, 0x0002, 0x0010
VK_SHIFT, VK_CONTROL, VK_MENU = 0x10, 0x11, 0x12
VK_LSHIFT, VK_LCONTROL, VK_LMENU = 0xA0, 0xA2, 0xA4
SW_SHOWNOACTIVATE, SW_RESTORE = 4, 9
HWND_BOTTOM = 1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
PW_RENDERFULLCONTENT = 0x00000002
CWP_SKIPINVISIBLE, CWP_SKIPTRANSPARENT = 0x0001, 0x0004
INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x0002, 0x0004
MOUSEEVENTF = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}
DWMWA_EXTENDED_FRAME_BOUNDS = 9

TECLAS_VK = {
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "backspace": 0x08, "delete": 0x2E, "supr": 0x2E, "space": 0x20, "espacio": 0x20,
    "up": 0x26, "arriba": 0x26, "down": 0x28, "abajo": 0x28, "left": 0x25, "izquierda": 0x25,
    "right": 0x27, "derecha": 0x27, "home": 0x24, "inicio": 0x24, "end": 0x23, "fin": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "insert": 0x2D,
    "ctrl": VK_CONTROL, "control": VK_CONTROL, "shift": VK_SHIFT, "alt": VK_MENU,
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
}
MODIFICADORES = {VK_CONTROL: VK_LCONTROL, VK_SHIFT: VK_LSHIFT, VK_MENU: VK_LMENU}


def _exigir_windows() -> None:
    if not ES_WINDOWS:
        raise ErrorVentana("Esta herramienta solo funciona en Windows, en el equipo donde está "
                           "instalado Cisco Packet Tracer.")


def _makelparam(x: int, y: int) -> int:
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


# ---------------------------------------------------------------------------
# Enumerar ventanas (solo de Packet Tracer)
# ---------------------------------------------------------------------------

def _nombre_proceso(hwnd) -> str:
    pid = wt.DWORD()
    GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        n = wt.DWORD(len(buf))
        if QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        CloseHandle(h)


def _titulo(hwnd) -> str:
    n = GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def es_ventana_pt(hwnd) -> bool:
    return bool(hwnd) and bool(IsWindow(hwnd)) and _nombre_proceso(hwnd) in PROCESOS_PT


def listar() -> list[VentanaPT]:
    """Ventanas visibles con título que pertenecen a Packet Tracer."""
    _exigir_windows()
    salida: list[VentanaPT] = []
    cache: dict[int, bool] = {}

    def cb(hwnd, _):
        if not IsWindowVisible(hwnd):
            return True
        titulo = _titulo(hwnd)
        if not titulo:
            return True
        pid = wt.DWORD()
        GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in cache:
            cache[pid.value] = _nombre_proceso(hwnd) in PROCESOS_PT
        if not cache[pid.value]:
            return True
        r = RECT()
        GetWindowRect(hwnd, ctypes.byref(r))
        ancho, alto = r.right - r.left, r.bottom - r.top
        if ancho > 50 and alto > 50 or IsIconic(hwnd):
            salida.append(VentanaPT(int(hwnd), titulo, r.left, r.top, ancho, alto,
                                    bool(IsIconic(hwnd))))
        return True

    EnumWindows(WNDENUMPROC(cb), 0)
    return salida


def buscar(titulo: str | None = None) -> VentanaPT:
    return elegir_ventana(listar(), titulo)


def validar(hwnd: int) -> None:
    """Comprueba que el hwnd siga siendo una ventana de Packet Tracer."""
    _exigir_windows()
    if not es_ventana_pt(hwnd):
        raise ErrorVentana("La ventana ya no existe o no es de Packet Tracer. Vuelve a "
                           "capturar la ventana que quieres usar.")


# ---------------------------------------------------------------------------
# Geometría y capturas
# ---------------------------------------------------------------------------

def _rect(hwnd) -> tuple[int, int, int, int]:
    r = RECT()
    GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _marco_visible(hwnd) -> tuple[int, int, int, int]:
    """Rectángulo visible (sin los bordes invisibles de Windows 10/11)."""
    if dwmapi is not None:
        r = RECT()
        if DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r),
                                 ctypes.sizeof(r)) == 0 and r.right > r.left:
            return r.left, r.top, r.right, r.bottom
    return _rect(hwnd)


def restaurar_sin_foco(hwnd) -> None:
    """Si la ventana está minimizada la restaura sin activarla y la deja al fondo,
    para que no tape lo que estés haciendo."""
    if IsIconic(hwnd):
        ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        SetWindowPos(hwnd, HWND_BOTTOM, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE)
        time.sleep(0.4)


def _printwindow(hwnd, ancho: int, alto: int, flags: int) -> Image.Image | None:
    hdc_win = GetWindowDC(hwnd)
    hdc_mem = CreateCompatibleDC(hdc_win)
    bmp = CreateCompatibleBitmap(hdc_win, ancho, alto)
    viejo = SelectObject(hdc_mem, bmp)
    seleccionado = True
    try:
        if not PrintWindow(hwnd, hdc_mem, flags):
            return None
        SelectObject(hdc_mem, viejo)  # GetDIBits exige el bitmap fuera del DC
        seleccionado = False
        bmi = BITMAPINFO()
        h = bmi.bmiHeader
        h.biSize, h.biWidth, h.biHeight = ctypes.sizeof(BITMAPINFOHEADER), ancho, -alto
        h.biPlanes, h.biBitCount, h.biCompression = 1, 32, 0
        buf = ctypes.create_string_buffer(ancho * alto * 4)
        if not GetDIBits(hdc_mem, bmp, 0, alto, buf, ctypes.byref(bmi), 0):
            return None
        return Image.frombuffer("RGB", (ancho, alto), buf, "raw", "BGRX", 0, 1).copy()
    finally:
        if seleccionado:
            SelectObject(hdc_mem, viejo)
        DeleteObject(bmp)
        DeleteDC(hdc_mem)
        ReleaseDC(hwnd, hdc_win)


def capturar(hwnd) -> tuple[Image.Image, tuple[int, int]]:
    """Captura solo la ventana indicada. Devuelve (imagen, origen en pantalla)."""
    validar(hwnd)
    restaurar_sin_foco(hwnd)
    l, t, r, b = _rect(hwnd)
    fl, ft, fr, fb = _marco_visible(hwnd)
    img = None
    for flags in (PW_RENDERFULLCONTENT, 0):
        img = _printwindow(hwnd, r - l, b - t, flags)
        if img is not None and not imagen_vacia(img):
            break
    if img is None or imagen_vacia(img):
        img = _captura_rapida(hwnd, (fl, ft, fr, fb))
        return img, (fl, ft)
    recorte = (fl - l, ft - t, fr - l, fb - t)
    if recorte != (0, 0, r - l, b - t):
        img = img.crop(recorte)
    return img, (fl, ft)


def _captura_rapida(hwnd, bbox) -> Image.Image:
    """Último recurso si PrintWindow devuelve negro: trae la ventana un instante,
    captura SOLO su rectángulo y devuelve el foco."""
    from PIL import ImageGrab
    with primer_plano(hwnd):
        time.sleep(0.25)
        try:
            return ImageGrab.grab(bbox=bbox, all_screens=True)
        except TypeError:
            return ImageGrab.grab(bbox=bbox)


# ---------------------------------------------------------------------------
# Primer plano momentáneo (solo para lo que no funciona en segundo plano)
# ---------------------------------------------------------------------------

class primer_plano:
    """``with primer_plano(hwnd):`` trae Packet Tracer al frente y, al salir,
    devuelve el foco a la ventana que estabas usando y el mouse a su sitio."""

    def __init__(self, hwnd, espera_final: float = 0.0):
        self.hwnd = hwnd
        self.espera_final = espera_final

    def __enter__(self):
        self.previa = GetForegroundWindow()
        self.cursor = POINT()
        GetCursorPos(ctypes.byref(self.cursor))
        if IsIconic(self.hwnd):
            ShowWindow(self.hwnd, SW_RESTORE)
        _activar(self.hwnd)
        time.sleep(0.15)
        return self

    def __exit__(self, *exc):
        if self.espera_final:
            time.sleep(self.espera_final)
        SetCursorPos(self.cursor.x, self.cursor.y)
        if self.previa and IsWindow(self.previa) and not es_ventana_pt(self.previa):
            _activar(self.previa)
        return False


def _activar(hwnd) -> None:
    fg = GetForegroundWindow()
    yo = GetCurrentThreadId()
    otro = GetWindowThreadProcessId(fg, None) if fg else 0
    unido = bool(otro and otro != yo and AttachThreadInput(yo, otro, True))
    try:
        BringWindowToTop(hwnd)
        SetForegroundWindow(hwnd)
    finally:
        if unido:
            AttachThreadInput(yo, otro, False)


# ---------------------------------------------------------------------------
# Mouse
# ---------------------------------------------------------------------------

def _hijo_en_punto(hwnd, sx: int, sy: int):
    """Ventana hija más profunda bajo el punto (por si Packet Tracer usa ventanas
    nativas internas). Devuelve (hwnd, x_cliente, y_cliente)."""
    actual = hwnd
    for _ in range(10):
        p = POINT(sx, sy)
        ScreenToClient(actual, ctypes.byref(p))
        hijo = ChildWindowFromPointEx(actual, p, CWP_SKIPINVISIBLE | CWP_SKIPTRANSPARENT)
        if not hijo or hijo == actual:
            return actual, p.x, p.y
        actual = hijo
    p = POINT(sx, sy)
    ScreenToClient(actual, ctypes.byref(p))
    return actual, p.x, p.y


def clic_fondo(hwnd, sx: int, sy: int, boton: str = "left", veces: int = 1) -> None:
    """Clic por mensajes: no mueve el mouse real ni activa la ventana."""
    validar(hwnd)
    destino, cx, cy = _hijo_en_punto(hwnd, sx, sy)
    lp = _makelparam(cx, cy)
    abajo, arriba, mk = {
        "left": (WM_LBUTTONDOWN, WM_LBUTTONUP, MK_LBUTTON),
        "right": (WM_RBUTTONDOWN, WM_RBUTTONUP, MK_RBUTTON),
        "middle": (WM_MBUTTONDOWN, WM_MBUTTONUP, MK_MBUTTON),
    }[boton]
    PostMessageW(destino, WM_MOUSEMOVE, 0, lp)
    for i in range(max(1, veces)):
        msg = WM_LBUTTONDBLCLK if (i == 1 and boton == "left") else abajo
        PostMessageW(destino, msg, mk, lp)
        PostMessageW(destino, arriba, 0, lp)
        time.sleep(0.05)


def _enviar_mouse(flags: int) -> None:
    inp = INPUT(type=INPUT_MOUSE)
    inp.u.mi = MOUSEINPUT(0, 0, 0, flags, 0, 0)
    SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def clic_rapido(hwnd, sx: int, sy: int, boton: str = "left", veces: int = 1,
                espera: float = 0.5) -> None:
    """Trae Packet Tracer un instante, hace el clic real y devuelve mouse y foco."""
    validar(hwnd)
    abajo, arriba = MOUSEEVENTF[boton]
    with primer_plano(hwnd, espera_final=espera):
        SetCursorPos(sx, sy)
        time.sleep(0.05)
        for _ in range(max(1, veces)):
            _enviar_mouse(abajo)
            _enviar_mouse(arriba)
            time.sleep(0.08)


def arrastrar_rapido(hwnd, a: tuple[int, int], b: tuple[int, int], duracion: float = 0.5) -> None:
    validar(hwnd)
    abajo, arriba = MOUSEEVENTF["left"]
    with primer_plano(hwnd, espera_final=0.3):
        SetCursorPos(*a)
        time.sleep(0.05)
        _enviar_mouse(abajo)
        pasos = max(5, int(duracion / 0.02))
        for i in range(1, pasos + 1):
            SetCursorPos(int(a[0] + (b[0] - a[0]) * i / pasos), int(a[1] + (b[1] - a[1]) * i / pasos))
            time.sleep(duracion / pasos)
        _enviar_mouse(arriba)


def rueda_fondo(hwnd, sx: int, sy: int, cantidad: int) -> None:
    validar(hwnd)
    destino, _, _ = _hijo_en_punto(hwnd, sx, sy)
    delta = int(cantidad) * 120
    PostMessageW(destino, WM_MOUSEWHEEL, (delta & 0xFFFF) << 16, _makelparam(sx, sy))


# ---------------------------------------------------------------------------
# Teclado en segundo plano
# ---------------------------------------------------------------------------

def _post_tecla(hwnd, vk: int, caracter: str | None = None,
                abajo: bool = True, arriba: bool = True) -> None:
    scan = MapVirtualKeyW(vk, 0) if vk else 0
    lp_abajo = 1 | (scan << 16)
    lp_arriba = lp_abajo | (1 << 30) | (1 << 31)
    if vk and abajo:
        PostMessageW(hwnd, WM_KEYDOWN, vk, lp_abajo)
    if caracter is not None and abajo:
        PostMessageW(hwnd, WM_CHAR, ord(caracter), lp_abajo)
    if vk and arriba:
        PostMessageW(hwnd, WM_KEYUP, vk, lp_arriba)


def escribir_fondo(hwnd, texto: str, enter: bool = False) -> None:
    """Escribe texto en la ventana sin activarla (no usa portapapeles ni teclado real)."""
    validar(hwnd)
    for ch in texto:
        if ch == "\n":
            _post_tecla(hwnd, 0x0D, "\r")
            continue
        info = VkKeyScanW(ch)
        vk = info & 0xFF if info != -1 else 0
        _post_tecla(hwnd, vk, ch)
    if enter:
        _post_tecla(hwnd, 0x0D, "\r")


def combinacion_fondo(hwnd, combinacion: str) -> None:
    """Pulsa 'enter', 'ctrl+z', 'ctrl+shift+6'... en segundo plano.

    Para las combinaciones se comparte el estado del teclado SOLO con el hilo de
    Packet Tracer (AttachThreadInput), de modo que las teclas que tú pulses en
    otras aplicaciones no se ven afectadas.
    """
    validar(hwnd)
    for paso in combinacion.split():
        partes = [p.strip().lower() for p in paso.split("+") if p.strip()]
        if not partes:
            continue
        *mods, tecla = partes
        vk_mods = []
        for m in mods:
            if m not in ("ctrl", "control", "shift", "alt"):
                raise ErrorVentana(f"Modificador no válido: {m}")
            vk_mods.append(TECLAS_VK[m])
        if tecla in TECLAS_VK:
            vk, caracter = TECLAS_VK[tecla], None
            if vk == 0x0D:
                caracter = "\r"
            elif vk == 0x09:
                caracter = "\t"
            elif vk == 0x08:
                caracter = "\b"
            elif vk == 0x20:
                caracter = " "
        elif len(tecla) == 1:
            info = VkKeyScanW(tecla)
            vk = info & 0xFF if info != -1 else 0
            caracter = tecla
        else:
            raise ErrorVentana(f"Tecla desconocida: {tecla}")
        if vk_mods and caracter and VK_CONTROL in vk_mods:
            if caracter.isalpha():
                caracter = chr(ord(caracter.upper()) - 64)  # Ctrl+Z -> \x1a
            elif caracter == "6":
                caracter = "\x1e"  # Ctrl+Shift+6, secuencia de escape de IOS
        if vk_mods:
            _con_modificadores(hwnd, vk_mods, lambda: _post_tecla(hwnd, vk, caracter))
        else:
            _post_tecla(hwnd, vk, caracter)
        time.sleep(0.12)


def _con_modificadores(hwnd, vk_mods: list[int], accion) -> None:
    destino = GetWindowThreadProcessId(hwnd, None)
    yo = GetCurrentThreadId()
    unido = bool(destino != yo and AttachThreadInput(yo, destino, True))
    estado = (ctypes.c_ubyte * 256)()
    GetKeyboardState(estado)
    original = bytes(estado)
    try:
        for vk in vk_mods:
            estado[vk] |= 0x80
            estado[MODIFICADORES[vk]] |= 0x80
        SetKeyboardState(estado)
        for vk in vk_mods:
            _post_tecla(hwnd, vk, arriba=False)
        accion()
        for vk in reversed(vk_mods):
            _post_tecla(hwnd, vk, abajo=False)
        time.sleep(0.25)  # que Packet Tracer procese los mensajes con el estado puesto
    finally:
        restaurar = (ctypes.c_ubyte * 256).from_buffer_copy(original)
        SetKeyboardState(restaurar)
        if unido:
            AttachThreadInput(yo, destino, False)


# ---------------------------------------------------------------------------
# Teclado en primer plano (plan B si una versión de Packet Tracer ignora lo anterior)
# ---------------------------------------------------------------------------

def _unicode(ch: str) -> None:
    for flags in (KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP):
        inp = INPUT(type=INPUT_KEYBOARD)
        inp.u.ki = KEYBDINPUT(0, ord(ch), flags, 0, 0)
        SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def _vk_real(vk: int, arriba: bool = False) -> None:
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP if arriba else 0, 0, 0)
    SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def escribir_primer_plano(hwnd, lineas: list[str], retardo: float) -> None:
    """Teclea con eventos Unicode (independiente del idioma del teclado) con la
    ventana al frente, y devuelve el foco al terminar."""
    validar(hwnd)
    with primer_plano(hwnd):
        for linea in lineas:
            for ch in linea:
                _unicode(ch)
            _vk_real(0x0D)
            _vk_real(0x0D, arriba=True)
            time.sleep(espera_por_comando(linea, retardo))


def espera_por_comando(linea: str, retardo: float) -> float:
    """Algunos comandos tardan más en Packet Tracer."""
    l = linea.strip().lower()
    if l.startswith(("crypto key", "copy ", "write", "wr", "ping", "tracert", "traceroute")):
        return max(retardo, 2.5)
    if l.startswith(("ipconfig /renew", "ip dhcp")):
        return max(retardo, 1.5)
    return retardo
