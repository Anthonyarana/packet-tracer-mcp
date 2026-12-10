"""Control de Cisco Packet Tracer, limitado a sus propias ventanas.

- Capturas de la ventana de Packet Tracer o de un dispositivo (nunca del escritorio).
- Comandos de CLI y texto enviados en segundo plano, sin tocar tu mouse, tu
  teclado ni tu portapapeles.
- Clics: primero en segundo plano. Si Packet Tracer no reacciona, se repiten en
  modo rápido (la ventana sale al frente un instante y el foco vuelve a la tuya).
- Registro de pasos para el informe (ver ``informe.py``).

Las coordenadas que reciben ``clic``/``arrastrar``/``desplazar`` son las de la
ÚLTIMA captura devuelta (ya reducida), y se traducen solas a la pantalla real.
"""

from __future__ import annotations

import datetime as _dt
import io
import os
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image as PILImage

from . import ventanas as vt
from .ventanas import ErrorVentana

ANCHO_MAX = int(os.environ.get("PT_MCP_ANCHO_CAPTURA", "1400"))
MODO_CLICS = os.environ.get("PT_MCP_CLICS", "auto").lower()          # auto | segundo_plano | rapido
MODO_TECLADO = os.environ.get("PT_MCP_TECLADO", "segundo_plano").lower()  # segundo_plano | primer_plano

SECCIONES = ("topologia", "desarrollo", "verificacion", "resultados")


def _carpeta_base() -> Path:
    return Path(os.environ.get("PT_MCP_CARPETA", Path.home() / "Documents" / "PacketTracer_Capturas"))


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
    seccion: str = "desarrollo"
    leyenda: str | None = None


@dataclass
class Estado:
    nombre: str = "actividad"
    carpeta: Path = field(default_factory=lambda: _carpeta_base() / "actividad")
    contador: int = 0
    pasos: list[Paso] = field(default_factory=list)
    tablas: list = field(default_factory=list)   # informe.Tabla
    # Ventana de la última captura y transformación captura -> pantalla real
    hwnd: int | None = None
    titulo_ventana: str | None = None
    origen: tuple[int, int] = (0, 0)
    escala: float = 1.0
    ultima_imagen: PILImage.Image | None = None
    ultimos_comandos: list[str] = field(default_factory=list)
    ultimo_dispositivo: str | None = None
    fallos_clic_fondo: int = 0


ESTADO = Estado()


def _slug(texto: str) -> str:
    """Nombre de archivo seguro y sin tildes (LaTeX no acepta tildes en las rutas)."""
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    texto = re.sub(r"[^\w\s-]", "", texto).strip()
    return re.sub(r"[\s]+", "_", texto)[:60] or "captura"


def iniciar_actividad(nombre: str, carpeta_base: str | None = None) -> Path:
    base = Path(carpeta_base) if carpeta_base else _carpeta_base()
    marca = _dt.datetime.now().strftime("%Y%m%d_%H%M")
    ESTADO.nombre = nombre
    ESTADO.carpeta = base / f"{_slug(nombre)}_{marca}"
    ESTADO.carpeta.mkdir(parents=True, exist_ok=True)
    ESTADO.contador = 0
    ESTADO.pasos = []
    ESTADO.tablas = []
    ESTADO.ultimos_comandos = []
    return ESTADO.carpeta


# ---------------------------------------------------------------------------
# Ventanas (solo de Packet Tracer)
# ---------------------------------------------------------------------------

def listar_ventanas() -> list[dict]:
    return [v.como_dict() for v in vt.listar()]


def _es_principal(titulo: str) -> bool:
    return "packet tracer" in titulo.lower()


def _ventana(titulo: str | None) -> vt.VentanaPT:
    """Ventana pedida; sin título, la de la última captura o la principal."""
    if titulo:
        return vt.buscar(titulo)
    if ESTADO.hwnd:
        for v in vt.listar():
            if v.hwnd == ESTADO.hwnd:
                return v
    return vt.buscar(None)


def _fijar(v: vt.VentanaPT) -> None:
    ESTADO.hwnd, ESTADO.titulo_ventana = v.hwnd, v.titulo
    if not _es_principal(v.titulo):
        ESTADO.ultimo_dispositivo = v.titulo


def seleccionar_ventana(titulo: str | None) -> dict:
    """Fija la ventana de trabajo SIN traerla al frente."""
    v = _ventana(titulo)
    _fijar(v)
    return v.como_dict()


# ---------------------------------------------------------------------------
# Capturas
# ---------------------------------------------------------------------------

def capturar(nombre: str = "captura", ventana: str | None = None,
             descripcion: str = "", registrar: bool = True, retardo: float = 0.3,
             seccion: str | None = None, leyenda: str | None = None
             ) -> tuple[Path | None, bytes, dict]:
    """Captura una ventana de Packet Tracer. Si ``registrar`` la guarda como evidencia
    (PNG a tamaño real) y la añade al informe. Devuelve una versión reducida."""
    time.sleep(retardo)
    v = _ventana(ventana)
    img, origen = vt.capturar(v.hwnd)
    _fijar(v)

    ruta = None
    if registrar:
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
    ESTADO.ultima_imagen = img

    buf = io.BytesIO()
    reducida.convert("RGB").save(buf, format="JPEG", quality=85)

    if registrar:
        dispositivo = None if _es_principal(v.titulo) else v.titulo
        ESTADO.pasos.append(Paso(
            titulo=nombre, descripcion=descripcion,
            comandos=list(ESTADO.ultimos_comandos),
            captura=str(ruta), dispositivo=dispositivo,
            seccion=normalizar_seccion(seccion), leyenda=leyenda,
        ))
        ESTADO.ultimos_comandos = []

    meta = {"ventana": v.titulo, "ruta": str(ruta) if ruta else None,
            "tamano_real": [img.width, img.height],
            "tamano_devuelto": [reducida.width, reducida.height],
            "escala": round(escala, 4)}
    return ruta, buf.getvalue(), meta


def normalizar_seccion(seccion: str | None) -> str:
    s = (seccion or "desarrollo").strip().lower()
    for a, b in (("ó", "o"), ("í", "i"), ("é", "e"), ("á", "a"), ("ú", "u")):
        s = s.replace(a, b)
    return s if s in SECCIONES else "desarrollo"


def _a_pantalla(x: float, y: float) -> tuple[int, int]:
    if ESTADO.hwnd is None:
        raise ErrorVentana("Primero toma una captura de la ventana de Packet Tracer "
                           "(las coordenadas se toman de la última captura).")
    return (int(ESTADO.origen[0] + x * ESTADO.escala),
            int(ESTADO.origen[1] + y * ESTADO.escala))


# ---------------------------------------------------------------------------
# Mouse
# ---------------------------------------------------------------------------

def clic(x: float, y: float, boton: str = "left", veces: int = 1,
         modo: str | None = None) -> str:
    """Hace clic en la ventana de la última captura. Devuelve el modo que se usó."""
    modo = (modo or MODO_CLICS).lower()
    if modo == "auto" and ESTADO.fallos_clic_fondo >= 2:
        modo = "rapido"  # en este equipo los clics en segundo plano no funcionan
    sx, sy = _a_pantalla(x, y)
    hwnd = ESTADO.hwnd
    vt.validar(hwnd)

    if modo == "rapido":
        vt.clic_rapido(hwnd, sx, sy, boton, veces)
        return "rapido"

    antes_img = ESTADO.ultima_imagen
    antes_ventanas = {v.hwnd for v in vt.listar()}
    vt.clic_fondo(hwnd, sx, sy, boton, veces)
    time.sleep(0.6)
    if modo == "segundo_plano":
        return "segundo_plano"

    nuevas = {v.hwnd for v in vt.listar()} - antes_ventanas
    try:
        despues_img, _ = vt.capturar(hwnd)
    except ErrorVentana:
        despues_img = None
    if nuevas or vt.hubo_cambio(antes_img, despues_img):
        ESTADO.fallos_clic_fondo = 0
        return "segundo_plano"
    ESTADO.fallos_clic_fondo += 1
    vt.clic_rapido(hwnd, sx, sy, boton, veces)
    return "rapido"


def arrastrar(x1: float, y1: float, x2: float, y2: float, duracion: float = 0.6) -> None:
    """Arrastre (p. ej. colocar un dispositivo). Siempre usa el modo rápido."""
    a, b = _a_pantalla(x1, y1), _a_pantalla(x2, y2)
    vt.arrastrar_rapido(ESTADO.hwnd, a, b, duracion)
    time.sleep(0.3)


def desplazar(cantidad: int, x: float | None = None, y: float | None = None) -> None:
    v = _ventana(None)
    if x is None or y is None:
        sx, sy = v.x + v.ancho // 2, v.y + v.alto // 2
    else:
        sx, sy = _a_pantalla(x, y)
    vt.rueda_fondo(v.hwnd, sx, sy, cantidad)
    time.sleep(0.3)


# ---------------------------------------------------------------------------
# Teclado
# ---------------------------------------------------------------------------

def teclas(combinacion: str, ventana: str | None = None) -> None:
    """'enter', 'ctrl+z', 'tab tab enter' (separadas por espacio = secuencia)."""
    v = _ventana(ventana)
    _fijar(v)
    vt.combinacion_fondo(v.hwnd, combinacion)


def escribir_texto(texto: str, enter: bool = False, ventana: str | None = None) -> None:
    """Escribe en el campo con foco de la ventana, en segundo plano."""
    v = _ventana(ventana)
    _fijar(v)
    vt.escribir_fondo(v.hwnd, texto, enter)
    time.sleep(0.2)


def enviar_comandos(lineas: list[str], ventana: str | None = None, modo: str | None = None,
                    retardo: float = 0.35, registrar: bool = True) -> int:
    """Envía comandos a la CLI del dispositivo.

    modo='segundo_plano' (por defecto): mensajes directos a la ventana; puedes seguir
    usando el equipo. modo='primer_plano': trae la ventana, teclea y devuelve el foco
    (plan B si tu versión de Packet Tracer ignora el modo anterior).
    """
    modo = (modo or MODO_TECLADO).lower()
    if modo in ("linea", "bloque", "teclear"):  # nombres de la versión anterior
        modo = "segundo_plano"
    v = _ventana(ventana)
    _fijar(v)
    if modo == "primer_plano":
        vt.escribir_primer_plano(v.hwnd, lineas, retardo)
    else:
        for linea in lineas:
            vt.escribir_fondo(v.hwnd, linea, enter=True)
            time.sleep(vt.espera_por_comando(linea, retardo))
    if registrar:
        ESTADO.ultimos_comandos.extend(l for l in lineas if l.strip())
    return len(lineas)
