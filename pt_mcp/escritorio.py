"""Control del escritorio (Windows) para manejar Cisco Packet Tracer.

- Capturas de pantalla (completa o de una ventana) que se guardan como evidencia.
- Clics, arrastres, teclas y escritura de comandos en la CLI.
- Registro de pasos y generación de un informe .docx con todas las capturas.

Las coordenadas que recibe `clic`/`arrastrar` son las de la ÚLTIMA captura
devuelta (ya reducida), y se traducen solas a coordenadas reales de pantalla.
"""

from __future__ import annotations

import datetime as _dt
import io
import os
import platform
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image as PILImage

ANCHO_MAX = int(os.environ.get("PT_MCP_ANCHO_CAPTURA", "1400"))

# En Windows con escalado (125 %, 150 %...) hay que declarar el proceso DPI-aware
# para que las coordenadas de pyautogui coincidan con las de la captura.
if platform.system() == "Windows":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:  # pragma: no cover
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _pyautogui():
    try:
        import pyautogui
    except Exception as e:  # pragma: no cover
        raise RuntimeError(
            "No se pudo cargar pyautogui. Instala las dependencias con "
            "'pip install -r requirements.txt' y ejecuta el servidor en el "
            f"equipo donde está Packet Tracer. Detalle: {e}"
        )
    pyautogui.FAILSAFE = True   # mover el mouse a una esquina aborta
    pyautogui.PAUSE = 0.05
    return pyautogui


def _gw():
    try:
        import pygetwindow as gw
        return gw
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Estado de la actividad
# ---------------------------------------------------------------------------

@dataclass
class Paso:
    titulo: str
    descripcion: str = ""
    comandos: list[str] = field(default_factory=list)
    captura: str | None = None
    dispositivo: str | None = None


@dataclass
class Estado:
    nombre: str = "actividad"
    carpeta: Path = field(default_factory=lambda: Path(
        os.environ.get("PT_MCP_CARPETA", Path.home() / "Documents" / "PacketTracer_Capturas")
    ) / "actividad")
    contador: int = 0
    pasos: list[Paso] = field(default_factory=list)
    # Transformación de la última captura -> pantalla real
    origen: tuple[int, int] = (0, 0)
    escala: float = 1.0
    ultimos_comandos: list[str] = field(default_factory=list)
    ultimo_dispositivo: str | None = None


ESTADO = Estado()


def _slug(texto: str) -> str:
    texto = re.sub(r"[^\w\s-]", "", texto, flags=re.UNICODE).strip()
    return re.sub(r"[\s]+", "_", texto)[:60] or "captura"


def iniciar_actividad(nombre: str, carpeta_base: str | None = None) -> Path:
    base = Path(carpeta_base) if carpeta_base else Path(
        os.environ.get("PT_MCP_CARPETA", Path.home() / "Documents" / "PacketTracer_Capturas"))
    marca = _dt.datetime.now().strftime("%Y%m%d_%H%M")
    ESTADO.nombre = nombre
    ESTADO.carpeta = base / f"{_slug(nombre)}_{marca}"
    ESTADO.carpeta.mkdir(parents=True, exist_ok=True)
    ESTADO.contador = 0
    ESTADO.pasos = []
    ESTADO.ultimos_comandos = []
    return ESTADO.carpeta


# ---------------------------------------------------------------------------
# Ventanas
# ---------------------------------------------------------------------------

def listar_ventanas() -> list[dict]:
    gw = _gw()
    if not gw:
        return []
    salida = []
    for w in gw.getAllWindows():
        if w.title and w.width > 50 and w.height > 50:
            salida.append({"titulo": w.title, "x": w.left, "y": w.top,
                           "ancho": w.width, "alto": w.height,
                           "minimizada": getattr(w, "isMinimized", False)})
    return salida


def _buscar_ventana(titulo: str):
    gw = _gw()
    if not gw:
        raise RuntimeError("pygetwindow no está disponible (solo funciona en Windows).")
    titulo_l = titulo.lower()
    candidatas = [w for w in gw.getAllWindows() if w.title]
    exactas = [w for w in candidatas if w.title.lower() == titulo_l]
    parciales = [w for w in candidatas if titulo_l in w.title.lower()]
    lista = exactas or parciales
    if not lista:
        nombres = ", ".join(sorted({w.title for w in candidatas})[:40])
        raise RuntimeError(f"No encontré una ventana con '{titulo}'. Ventanas abiertas: {nombres}")
    # La más pequeña suele ser la ventana del dispositivo (no la principal)
    return sorted(lista, key=lambda w: w.width * w.height)[0] if not exactas else lista[0]


def enfocar_ventana(titulo: str, maximizar: bool = False) -> dict:
    w = _buscar_ventana(titulo)
    try:
        if getattr(w, "isMinimized", False):
            w.restore()
        w.activate()
    except Exception:
        # Truco habitual en Windows: un clic en la barra de título
        pg = _pyautogui()
        pg.click(w.left + w.width // 2, w.top + 10)
    if maximizar:
        try:
            w.maximize()
        except Exception:
            pass
    time.sleep(0.4)
    ESTADO.ultimo_dispositivo = w.title
    return {"titulo": w.title, "x": w.left, "y": w.top, "ancho": w.width, "alto": w.height}


# ---------------------------------------------------------------------------
# Capturas
# ---------------------------------------------------------------------------

def _grab(bbox: tuple[int, int, int, int] | None) -> PILImage.Image:
    from PIL import ImageGrab
    try:
        return ImageGrab.grab(bbox=bbox, all_screens=True)
    except TypeError:
        return ImageGrab.grab(bbox=bbox)


def capturar(nombre: str = "captura", ventana: str | None = None,
             descripcion: str = "", registrar: bool = True,
             retardo: float = 0.3) -> tuple[Path, bytes, dict]:
    """Toma la captura, la guarda en PNG a tamaño real y devuelve una versión reducida."""
    time.sleep(retardo)
    if ventana:
        info = enfocar_ventana(ventana)
        bbox = (info["x"], info["y"], info["x"] + info["ancho"], info["y"] + info["alto"])
        origen = (max(info["x"], 0), max(info["y"], 0))
        bbox = (origen[0], origen[1], bbox[2], bbox[3])
    else:
        bbox = None
        origen = (0, 0)
        try:  # en multimonitor el origen puede ser negativo
            import ctypes
            origen = (ctypes.windll.user32.GetSystemMetrics(76),
                      ctypes.windll.user32.GetSystemMetrics(77))
        except Exception:
            pass

    img = _grab(bbox)
    ESTADO.carpeta.mkdir(parents=True, exist_ok=True)
    ESTADO.contador += 1
    ruta = ESTADO.carpeta / f"{ESTADO.contador:02d}_{_slug(nombre)}.png"
    img.save(ruta)

    escala = 1.0
    reducida = img
    if img.width > ANCHO_MAX:
        escala = img.width / ANCHO_MAX
        reducida = img.resize((ANCHO_MAX, round(img.height / escala)), PILImage.LANCZOS)
    ESTADO.origen = origen
    ESTADO.escala = escala

    buf = io.BytesIO()
    reducida.convert("RGB").save(buf, format="JPEG", quality=85)

    if registrar:
        ESTADO.pasos.append(Paso(
            titulo=nombre, descripcion=descripcion,
            comandos=list(ESTADO.ultimos_comandos),
            captura=str(ruta), dispositivo=ventana or ESTADO.ultimo_dispositivo,
        ))
        ESTADO.ultimos_comandos = []

    meta = {"ruta": str(ruta), "tamano_real": [img.width, img.height],
            "tamano_devuelto": [reducida.width, reducida.height],
            "escala": round(escala, 4), "origen": list(origen)}
    return ruta, buf.getvalue(), meta


def _a_pantalla(x: float, y: float, coords_pantalla: bool) -> tuple[int, int]:
    if coords_pantalla:
        return int(x), int(y)
    return (int(ESTADO.origen[0] + x * ESTADO.escala),
            int(ESTADO.origen[1] + y * ESTADO.escala))


# ---------------------------------------------------------------------------
# Mouse y teclado
# ---------------------------------------------------------------------------

def clic(x: float, y: float, boton: str = "left", veces: int = 1,
         coords_pantalla: bool = False) -> tuple[int, int]:
    pg = _pyautogui()
    rx, ry = _a_pantalla(x, y, coords_pantalla)
    pg.click(rx, ry, clicks=veces, interval=0.12, button=boton)
    time.sleep(0.4)
    return rx, ry


def arrastrar(x1: float, y1: float, x2: float, y2: float,
              coords_pantalla: bool = False, duracion: float = 0.6) -> None:
    pg = _pyautogui()
    a = _a_pantalla(x1, y1, coords_pantalla)
    b = _a_pantalla(x2, y2, coords_pantalla)
    pg.moveTo(*a)
    pg.mouseDown()
    pg.moveTo(*b, duration=duracion)
    pg.mouseUp()
    time.sleep(0.4)


def desplazar(cantidad: int, x: float | None = None, y: float | None = None) -> None:
    pg = _pyautogui()
    if x is not None and y is not None:
        rx, ry = _a_pantalla(x, y, False)
        pg.scroll(cantidad, x=rx, y=ry)
    else:
        pg.scroll(cantidad)


def teclas(combinacion: str) -> None:
    """'enter', 'ctrl+c', 'alt+tab', 'tab tab enter' (separadas por espacio = secuencia)."""
    pg = _pyautogui()
    for paso in combinacion.split():
        partes = [p.strip().lower() for p in paso.split("+") if p.strip()]
        if len(partes) == 1:
            pg.press(partes[0])
        else:
            pg.hotkey(*partes)
        time.sleep(0.15)


def escribir_texto(texto: str, enter: bool = False) -> None:
    """Pega texto usando el portapapeles (evita problemas con teclados en español)."""
    pg = _pyautogui()
    _pegar(pg, texto)
    if enter:
        pg.press("enter")


def _pegar(pg, texto: str) -> None:
    try:
        import pyperclip
        pyperclip.copy(texto)
        pg.hotkey("ctrl", "v")
    except Exception:
        pg.write(texto, interval=0.01)


def enviar_comandos(lineas: list[str], modo: str = "linea",
                    retardo: float = 0.35) -> int:
    """
    Envía comandos a la CLI que tenga el foco.
    modo='linea'  -> pega cada línea y pulsa Enter (lo más fiable).
    modo='bloque' -> pega todo de una vez (más rápido).
    modo='teclear'-> escribe carácter a carácter (si el pegado no funciona).
    """
    pg = _pyautogui()
    if modo == "bloque":
        _pegar(pg, "\n".join(lineas) + "\n")
        time.sleep(retardo * max(1, len(lineas) // 4))
    else:
        for linea in lineas:
            if linea.strip():
                if modo == "teclear":
                    pg.write(linea, interval=0.02)
                else:
                    _pegar(pg, linea)
            pg.press("enter")
            # comandos lentos
            espera = retardo
            if linea.startswith(("crypto key", "copy ", "write", "ping")):
                espera = max(retardo, 2.5)
            time.sleep(espera)
    ESTADO.ultimos_comandos.extend(lineas)
    return len(lineas)


# ---------------------------------------------------------------------------
# Informe
# ---------------------------------------------------------------------------

def generar_informe(titulo: str | None = None, autor: str | None = None,
                    incluir_comandos: bool = True) -> Path:
    titulo = titulo or ESTADO.nombre
    try:
        from docx import Document
        from docx.shared import Inches, Pt
    except Exception:
        return _informe_markdown(titulo, autor, incluir_comandos)

    doc = Document()
    doc.add_heading(titulo, level=0)
    linea = _dt.datetime.now().strftime("%d/%m/%Y %H:%M")
    doc.add_paragraph(f"{autor + ' · ' if autor else ''}{linea}")
    for i, p in enumerate(ESTADO.pasos, 1):
        doc.add_heading(f"{i}. {p.titulo}", level=1)
        if p.dispositivo:
            doc.add_paragraph(f"Dispositivo: {p.dispositivo}")
        if p.descripcion:
            doc.add_paragraph(p.descripcion)
        if incluir_comandos and p.comandos:
            par = doc.add_paragraph()
            run = par.add_run("\n".join(c for c in p.comandos))
            run.font.name = "Consolas"
            run.font.size = Pt(9)
        if p.captura and Path(p.captura).exists():
            doc.add_picture(p.captura, width=Inches(6.3))
    ruta = ESTADO.carpeta / f"Informe_{_slug(titulo)}.docx"
    ESTADO.carpeta.mkdir(parents=True, exist_ok=True)
    doc.save(ruta)
    return ruta


def _informe_markdown(titulo: str, autor: str | None, incluir_comandos: bool) -> Path:
    lineas = [f"# {titulo}", ""]
    if autor:
        lineas += [autor, ""]
    for i, p in enumerate(ESTADO.pasos, 1):
        lineas.append(f"## {i}. {p.titulo}")
        if p.descripcion:
            lineas.append(p.descripcion)
        if incluir_comandos and p.comandos:
            lineas += ["```", *p.comandos, "```"]
        if p.captura:
            lineas.append(f"![{p.titulo}]({Path(p.captura).name})")
        lineas.append("")
    ruta = ESTADO.carpeta / f"Informe_{_slug(titulo)}.md"
    ruta.write_text("\n".join(lineas), encoding="utf-8")
    return ruta
