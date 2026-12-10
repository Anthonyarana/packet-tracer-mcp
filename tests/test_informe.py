"""Pruebas del informe y de las referencias IEEE (no necesitan Packet Tracer)."""
import zipfile

from PIL import Image

from pt_mcp import informe as inf
from pt_mcp import referencias as refs
from pt_mcp.escritorio import Paso


def _datos(formato="docx", resumen=True):
    return inf.DatosInforme(
        titulo="Enrutamiento inter-VLAN", formato=formato, incluir_resumen=resumen,
        resumen="Se configuró el enrutamiento [1].", palabras_clave=["VLAN"],
        abstract="Routing was configured [1].", keywords=["VLAN"],
        introduccion="Las VLAN segmentan la red [1].",
        objetivo_general="Configurar el enrutamiento", objetivos_especificos=["crear VLAN"],
        conclusiones=["Se logró la conectividad."],
        referencias=[{"tipo": "articulo", "autores": ["Pérez, Juan"], "titulo": "VLAN",
                      "revista": "IEEE Access", "anio": 2021, "doi": "10.1109/X.1",
                      "issn": "2169-3536"}],
    )


def _pasos(tmp_path):
    rutas = []
    for i, color in enumerate(["red", "blue", "green"]):
        p = tmp_path / f"{i}.png"
        Image.new("RGB", (400, 300), color).save(p)
        rutas.append(str(p))
    return [
        Paso("Topología", "La Figura {figura} muestra la red.", captura=rutas[0], seccion="topologia"),
        Paso("VLANs", "Ver Tabla {tabla}.", comandos=["vlan 10", " name A"], captura=rutas[1],
             dispositivo="S1", leyenda="Configuración de S1"),
        Paso("show vlan brief", comandos=["show vlan brief"], captura=rutas[2], dispositivo="S1",
             seccion="verificacion"),
    ]


def test_plan_numeracion(tmp_path):
    tablas = [inf.Tabla("Direccionamiento", ["A", "B"], [["1", "2"]])]
    plan = inf.construir_plan(_datos(), _pasos(tmp_path), tablas)
    h1 = [(b.numero, b.texto) for b in plan.bloques if b.tipo == "h1"]
    assert h1[0] == ("1", "Introducción")
    assert [t for _, t in h1] == ["Introducción", "Objetivos", "Topología y direccionamiento",
                                  "Desarrollo de la práctica", "Verificación y pruebas", "Conclusiones"]
    figuras = [b for b in plan.bloques if b.tipo == "figura"]
    assert [f.numero for f in figuras] == ["1", "2", "3"]
    assert figuras[2].texto == "Salida del comando show vlan brief en S1."
    textos = [b.texto for b in plan.bloques if b.tipo == "p"]
    assert "La Figura 1 muestra la red." in textos
    assert "Ver Tabla 2." in textos  # la tabla 1 es la de direccionamiento


def test_docx_formato(tmp_path):
    ruta, avisos = inf.generar(_datos(), _pasos(tmp_path), [], tmp_path)
    assert ruta.suffix == ".docx" and ruta.exists()
    with zipfile.ZipFile(ruta) as z:
        estilos = z.read("word/styles.xml").decode()
        doc = z.read("word/document.xml").decode()
    assert "Theme=" not in estilos              # ninguna fuente de tema
    assert 'w:ascii="Times New Roman"' in estilos
    assert "SEQ Figura" in doc and "SEQ Tabla" in doc
    assert "RESUMEN" in doc and "Palabras clave" in doc and "Keywords" in doc
    assert "REFERENCIAS BIBLIOGRÁFICAS" in doc
    assert "titlePg" not in doc                 # sin portada: numeración desde la página 1
    assert "UNIVERSIDAD" not in doc and "Docente" not in doc
    assert "ENRUTAMIENTO INTER-VLAN" in doc      # el título encabeza la primera página
    assert avisos == []


def test_sin_resumen(tmp_path):
    d = _datos(resumen=False)
    d.resumen = d.abstract = None
    ruta, _ = inf.generar(d, [], [], tmp_path)
    with zipfile.ZipFile(ruta) as z:
        assert "ABSTRACT" not in z.read("word/document.xml").decode()


def test_latex(tmp_path):
    ruta, _ = inf.generar(_datos("tex"), _pasos(tmp_path), [], tmp_path, compilar=False)
    tex = ruta.read_text(encoding="utf-8")
    assert ruta.suffix == ".tex"
    assert r"\usepackage{mathptmx}" in tex and r"\fontsize{16}" in tex
    assert r"\section*{Resumen}" in tex and r"\footnotesize" in tex
    assert r"\caption{Configuración de S1.}" in tex
    assert r"\bibitem{ref1}" in tex and r"\url{https://doi.org/10.1109/X.1}" in tex


def test_referencia_ieee():
    r = {"tipo": "articulo", "autores": ["Pérez Gómez, Juan Carlos", "Smith, John"],
         "titulo": "Título", "revista": "IEEE Access", "volumen": 9, "numero": 2,
         "paginas": "1–10", "anio": 2021, "issn": "2169-3536",
         "doi": "https://doi.org/10.1109/ABC", "scopus_id": "2-s2.0-123"}
    texto = refs.texto_ieee(r)
    assert texto.startswith('J. C. Pérez Gómez y J. Smith, "Título," IEEE Access, vol. 9, no. 2, pp. 1–10, 2021.')
    assert "ISSN: 2169-3536." in texto and "DOI: https://doi.org/10.1109/ABC." in texto
    assert "Scopus ID: 2-s2.0-123." in texto
    assert ("IEEE Access", True) in refs.partes_ieee(r)


def test_validacion_referencias():
    avisos = refs.validar([{"tipo": "libro", "titulo": "X", "autores": ["A, B"], "anio": 2020}],
                          ["Según [1] y [3]"])
    assert any("sin ISBN" in a for a in avisos)
    assert any("[3]" in a and "solo hay 1" in a for a in avisos)
    assert refs.citas_en("[1], [2]-[3] y [4–6]") == {1, 2, 3, 4, 5, 6}


def test_conversion_crossref():
    m = {"type": "journal-article", "DOI": "10.1109/ACCESS.2020.1",
         "title": ["Software-defined campus networks"],
         "author": [{"given": "Ana María", "family": "Torres"}, {"name": "IEEE Working Group"}],
         "container-title": ["IEEE Access"], "volume": "8", "issue": "1", "page": "10-20",
         "published-print": {"date-parts": [[2020, 5]]}, "ISSN": ["2169-3536"],
         "publisher": "IEEE", "is-referenced-by-count": 42}
    r = refs._de_crossref(m)
    assert r["tipo"] == "articulo" and r["revista"] == "IEEE Access" and r["anio"] == 2020
    assert r["autores"] == ["Torres, Ana María", "IEEE Working Group"]
    assert r["paginas"] == "10–20" and r["doi"] == "10.1109/ACCESS.2020.1"
    assert refs.texto_ieee(r).startswith('A. M. Torres y IEEE Working Group, "Software-defined')
