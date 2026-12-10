"""Pruebas de la lógica que limita el MCP a las ventanas de Packet Tracer."""
import pytest
from PIL import Image, ImageDraw

from pt_mcp import ventanas as vt


def _v(titulo, ancho=800, alto=600, hwnd=1):
    return vt.VentanaPT(hwnd, titulo, 0, 0, ancho, alto, False)


VENTANAS = [
    _v("Cisco Packet Tracer - lab.pkt", 1900, 1000, 1),
    _v("R1", 700, 600, 2),
    _v("S1", 700, 600, 3),
    _v("PC0", 700, 600, 4),
]


def test_principal_por_defecto():
    assert vt.elegir_ventana(VENTANAS, None).hwnd == 1


def test_exacta_y_parcial():
    assert vt.elegir_ventana(VENTANAS, "r1").hwnd == 2
    assert vt.elegir_ventana(VENTANAS, "PC").hwnd == 4


def test_no_existe():
    with pytest.raises(vt.ErrorVentana, match="No hay ninguna ventana de Packet Tracer"):
        vt.elegir_ventana(VENTANAS, "Chrome")
    with pytest.raises(vt.ErrorVentana, match="No encontré ninguna ventana"):
        vt.elegir_ventana([], None)


def test_deteccion_de_cambios():
    a = Image.new("RGB", (1400, 800), "white")
    b = a.copy()
    ImageDraw.Draw(b).rectangle([700, 400, 702, 418], fill="black")  # cursor parpadeando
    assert not vt.hubo_cambio(a, b)
    c = a.copy()
    ImageDraw.Draw(c).rectangle([100, 100, 900, 600], fill="black")  # se abrió una pestaña
    assert vt.hubo_cambio(a, c)


def test_imagen_vacia():
    assert vt.imagen_vacia(Image.new("RGB", (10, 10), "black"))
    assert not vt.imagen_vacia(Image.frombytes("RGB", (2, 1), bytes([0, 0, 0, 255, 255, 255])))


def test_sin_windows_avisa():
    if vt.ES_WINDOWS:
        pytest.skip("solo en Linux/macOS")
    with pytest.raises(vt.ErrorVentana, match="solo funciona en Windows"):
        vt.listar()
