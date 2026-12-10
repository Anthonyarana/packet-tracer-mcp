"""Informe técnico en Word (.docx) o LaTeX (.tex), sin portada.

Reglas de formato aplicadas:

* Times New Roman en todo el documento (también en tablas, comandos y pie de página).
* Títulos principales numerados (1, 2, 3...): 16 pt, negrita y MAYÚSCULAS.
  Subtítulos (2.1, 2.2...): 14 pt en negrita.
* Cuerpo: 12 pt, justificado, interlineado 1.15 (o 1.5), tono técnico e impersonal.
* Resumen / Abstract (opcional): 10 pt, justificado, con Palabras clave y Keywords.
* Paginación: pie de página con número correlativo (derecha o centro).
* Sin portada: el documento empieza con el título y, si se pide, el Resumen/Abstract.
* Figuras: centradas, en línea con el texto, con la leyenda debajo:
  "Figura X: Descripción." (campo SEQ de Word, numeración automática).
* Tablas: título encima: "Tabla X: Descripción." (también con campo SEQ).
* Citas IEEE en el texto ([1], [2]) y sección REFERENCIAS BIBLIOGRÁFICAS con
  autores, título, revista/conferencia, año, ISBN/ISSN, DOI y Scopus ID.

El contenido se organiza primero en un "plan" de bloques independiente del formato;
después ``_Word`` o ``_Latex`` lo dibujan. Así ambos formatos salen idénticos.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import referencias as refs

FUENTE = "Times New Roman"


# ---------------------------------------------------------------------------
# Datos de entrada
# ---------------------------------------------------------------------------

@dataclass
class Tabla:
    titulo: str
    encabezados: list[str]
    filas: list[list[str]]
    seccion: str = "topologia"


@dataclass
class DatosInforme:
    titulo: str
    formato: str = "docx"                   # docx | tex
    incluir_resumen: bool = False
    resumen: str | None = None
    palabras_clave: list[str] = field(default_factory=list)
    abstract: str | None = None
    keywords: list[str] = field(default_factory=list)
    introduccion: str | None = None
    objetivo_general: str | None = None
    objetivos_especificos: list[str] = field(default_factory=list)
    marco_teorico: str | list[dict] | None = None
    analisis: str | None = None
    conclusiones: str | list[str] | None = None
    recomendaciones: str | list[str] | None = None
    referencias: list[dict | str] = field(default_factory=list)
    interlineado: float = 1.15
    numeracion: str = "derecha"             # derecha | centro
    incluir_comandos: bool = True


# ---------------------------------------------------------------------------
# Plan de bloques
# ---------------------------------------------------------------------------

@dataclass
class B:
    tipo: str                 # h1 | h2 | p | lista | figura | tabla | codigo | salto
    texto: str = ""
    numero: str | None = None  # "3" o "3.1" en títulos; número de figura/tabla
    items: list = field(default_factory=list)
    ruta: str | None = None
    encabezados: list[str] = field(default_factory=list)
    filas: list[list[str]] = field(default_factory=list)


def _parrafos(texto: str | list[str] | None) -> list[str]:
    if not texto:
        return []
    if isinstance(texto, list):
        return [t.strip() for t in texto if t and t.strip()]
    return [p.strip() for p in re.split(r"\n\s*\n|\n", texto) if p.strip()]


def _punto(texto: str) -> str:
    texto = texto.strip()
    if not texto:
        return texto
    texto = texto[0].upper() + texto[1:]
    return texto if texto.endswith((".", "?", "!")) else texto + "."


def _leyenda_figura(paso) -> str:
    if getattr(paso, "leyenda", None):
        return _punto(paso.leyenda)
    titulo = paso.titulo.strip()
    if re.match(r"^(show|ping|tracert|traceroute|ipconfig|do )", titulo, re.I):
        disp = f" en {paso.dispositivo}" if paso.dispositivo and paso.dispositivo not in titulo else ""
        return _punto(f"Salida del comando {titulo}{disp}")
    return _punto(titulo)


def _nombre_generico(titulo: str) -> bool:
    return titulo.strip().lower() in ("", "configuracion", "configuración", "captura", "navegacion")


class Plan:
    def __init__(self):
        self.bloques: list[B] = []
        self.sec = 0
        self.sub = 0
        self.fig = 0
        self.tab = 0

    def h1(self, texto: str, numerado: bool = True):
        if numerado:
            self.sec += 1
            self.sub = 0
            self.bloques.append(B("h1", texto, numero=str(self.sec)))
        else:
            self.bloques.append(B("h1", texto))

    def h2(self, texto: str):
        self.sub += 1
        self.bloques.append(B("h2", texto, numero=f"{self.sec}.{self.sub}"))

    def p(self, texto: str):
        for par in _parrafos(texto):
            self.bloques.append(B("p", par))

    def lista(self, items: list[str]):
        if items:
            self.bloques.append(B("lista", items=[_punto(i) for i in items]))

    def figura(self, ruta: str, leyenda: str) -> int:
        self.fig += 1
        self.bloques.append(B("figura", _punto(leyenda), numero=str(self.fig), ruta=ruta))
        return self.fig

    def tabla(self, titulo: str, encabezados: list[str], filas: list[list[str]]) -> int:
        self.tab += 1
        self.bloques.append(B("tabla", _punto(titulo), numero=str(self.tab),
                              encabezados=[str(e) for e in encabezados],
                              filas=[[("" if c is None else str(c)) for c in f] for f in filas]))
        return self.tab

    def codigo(self, titulo: str, lineas: list[str]) -> int:
        self.tab += 1
        self.bloques.append(B("codigo", _punto(titulo), numero=str(self.tab),
                              items=[l for l in lineas if l is not None]))
        return self.tab


def _texto_paso(plan: Plan, paso, figura: int | None, tabla: int | None):
    """Descripción del paso; admite {figura} y {tabla} para citar los números."""
    if not paso.descripcion:
        return
    texto = paso.descripcion.replace("{figura}", str(figura or "")).replace("{tabla}", str(tabla or ""))
    plan.p(texto)


def _agrupar(pasos: list) -> list[tuple[str | None, list]]:
    grupos: dict[str | None, list] = {}
    for p in pasos:
        grupos.setdefault(p.dispositivo, []).append(p)
    return list(grupos.items())


def _pasos_de_seccion(plan: Plan, pasos: list, verificacion: bool, incluir_comandos: bool):
    multiples = len({p.dispositivo for p in pasos}) > 1 or any(p.dispositivo for p in pasos)
    for disp, grupo in _agrupar(pasos):
        if multiples:
            if verificacion:
                plan.h2(f"Verificación en {disp}" if disp else "Verificación general")
            else:
                plan.h2(f"Configuración de {disp}" if disp else "Configuración general")
        for paso in grupo:
            cmds = [c for c in paso.comandos if c.strip()]
            # Números que tendrán la tabla y la figura de este paso
            usa_tabla = bool(incluir_comandos and cmds and (not verificacion or len(cmds) > 2))
            n_tabla = plan.tab + 1 if usa_tabla else None
            n_fig = plan.fig + 1 if paso.captura else None
            _texto_paso(plan, paso, n_fig, n_tabla)
            if incluir_comandos and cmds and not usa_tabla:
                plan.p(f"Comando ejecutado: {', '.join(cmds)}.")
            if usa_tabla:
                lugar = f" en {disp}" if disp else ""
                tema = "" if _nombre_generico(paso.titulo) else f" — {paso.titulo.strip()}"
                plan.codigo(f"Comandos aplicados{lugar}{tema}", cmds)
            if paso.captura and Path(paso.captura).exists():
                plan.figura(paso.captura, _leyenda_figura(paso))


def construir_plan(d: DatosInforme, pasos: list, tablas: list[Tabla]) -> Plan:
    plan = Plan()
    sec = lambda s: [p for p in pasos if getattr(p, "seccion", "desarrollo") == s]

    plan.h1("Introducción")
    plan.p(d.introduccion or "")

    if d.objetivo_general or d.objetivos_especificos:
        plan.h1("Objetivos")
        if d.objetivo_general:
            plan.h2("Objetivo general")
            plan.p(_punto(d.objetivo_general))
        if d.objetivos_especificos:
            plan.h2("Objetivos específicos")
            plan.lista(d.objetivos_especificos)

    if d.marco_teorico:
        plan.h1("Marco teórico")
        if isinstance(d.marco_teorico, list):
            for item in d.marco_teorico:
                if isinstance(item, dict):
                    if item.get("subtitulo"):
                        plan.h2(item["subtitulo"])
                    plan.p(item.get("texto", ""))
                else:
                    plan.p(str(item))
        else:
            plan.p(d.marco_teorico)

    topo_pasos, topo_tablas = sec("topologia"), [t for t in tablas if t.seccion == "topologia"]
    if topo_pasos or topo_tablas:
        plan.h1("Topología y direccionamiento")
        for paso in topo_pasos:
            n_fig = plan.fig + 1 if paso.captura else None
            _texto_paso(plan, paso, n_fig, None)
            if paso.captura and Path(paso.captura).exists():
                plan.figura(paso.captura, _leyenda_figura(paso))
        for t in topo_tablas:
            plan.tabla(t.titulo, t.encabezados, t.filas)

    desarrollo = sec("desarrollo")
    otras = [t for t in tablas if t.seccion == "desarrollo"]
    if desarrollo or otras:
        plan.h1("Desarrollo de la práctica")
        for t in otras:
            plan.tabla(t.titulo, t.encabezados, t.filas)
        _pasos_de_seccion(plan, desarrollo, False, d.incluir_comandos)

    verificacion = sec("verificacion")
    tablas_ver = [t for t in tablas if t.seccion == "verificacion"]
    if verificacion or tablas_ver:
        plan.h1("Verificación y pruebas")
        _pasos_de_seccion(plan, verificacion, True, d.incluir_comandos)
        for t in tablas_ver:
            plan.tabla(t.titulo, t.encabezados, t.filas)

    resultados = sec("resultados")
    tablas_res = [t for t in tablas if t.seccion == "resultados"]
    if d.analisis or resultados or tablas_res:
        plan.h1("Análisis de resultados")
        plan.p(d.analisis or "")
        for t in tablas_res:
            plan.tabla(t.titulo, t.encabezados, t.filas)
        _pasos_de_seccion(plan, resultados, True, d.incluir_comandos)

    if d.conclusiones:
        plan.h1("Conclusiones")
        plan.p(d.conclusiones)
    if d.recomendaciones:
        plan.h1("Recomendaciones")
        plan.p(d.recomendaciones)
    return plan


def textos_citables(d: DatosInforme, plan: Plan) -> list[str]:
    salida = [d.resumen or "", d.abstract or ""]
    for b in plan.bloques:
        if b.tipo in ("p", "figura", "tabla", "codigo"):
            salida.append(b.texto)
        elif b.tipo == "lista":
            salida.extend(b.items)
    return salida


def validar_datos(d: DatosInforme) -> list[str]:
    avisos = []
    if d.incluir_resumen:
        if not d.resumen:
            avisos.append("Se pidió Resumen pero no se envió el texto del resumen.")
        if not d.abstract:
            avisos.append("Se pidió Abstract pero no se envió el texto en inglés.")
        if not d.palabras_clave:
            avisos.append("Faltan las Palabras clave.")
        if not d.keywords:
            avisos.append("Faltan las Keywords.")
    if not d.introduccion:
        avisos.append("La introducción está vacía.")
    if not d.conclusiones:
        avisos.append("No hay conclusiones.")
    if not d.referencias:
        avisos.append("No hay referencias bibliográficas.")
    return avisos


# ---------------------------------------------------------------------------
# Word
# ---------------------------------------------------------------------------

class _Word:
    def __init__(self, d: DatosInforme):
        from docx import Document
        self.d = d
        self.doc = Document()
        self._estilos()
        self._pagina()

    # --- utilidades de formato -------------------------------------------
    @staticmethod
    def _fuente_rpr(rpr):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts")
            rpr.insert(0, rf)
        for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            if rf.get(qn(a)) is not None:
                del rf.attrib[qn(a)]
        for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            rf.set(qn(a), FUENTE)

    def _estilo(self, nombre, tam, negrita=False, base=None, tipo=1):
        from docx.shared import Pt, RGBColor
        estilos = self.doc.styles
        try:
            st = estilos[nombre]
        except KeyError:
            st = estilos.add_style(nombre, tipo)
            if base:
                st.base_style = estilos[base]
        st.font.name = FUENTE
        st.font.size = Pt(tam)
        st.font.bold = negrita
        st.font.italic = False
        st.font.color.rgb = RGBColor(0, 0, 0)
        self._fuente_rpr(st.element.get_or_add_rPr())
        return st

    def _estilos(self):
        from docx.enum.text import WD_ALIGN_PARAGRAPH as A
        from docx.oxml.ns import qn
        from docx.shared import Pt
        # Valores por defecto del documento (por si algún texto no tiene estilo)
        defaults = self.doc.styles.element.find(qn("w:docDefaults"))
        if defaults is not None:
            rpr = defaults.find(qn("w:rPrDefault") + "/" + qn("w:rPr"))
            if rpr is not None:
                self._fuente_rpr(rpr)

        # Ningún estilo del documento (ni siquiera los que no se usan) con otra fuente
        for el in self.doc.styles.element.iter(qn("w:rFonts")):
            self._fuente_rpr(el.getparent())

        n = self._estilo("Normal", 12)
        pf = n.paragraph_format
        pf.alignment = A.JUSTIFY
        pf.line_spacing = self.d.interlineado
        pf.space_before, pf.space_after = Pt(0), Pt(6)

        for nombre, tam in (("Heading 1", 16), ("Heading 2", 14), ("Heading 3", 12)):
            h = self._estilo(nombre, tam, negrita=True)
            h.font.all_caps = nombre == "Heading 1"
            f = h.paragraph_format
            f.alignment = A.LEFT
            f.space_before = Pt(18 if nombre == "Heading 1" else 12)
            f.space_after = Pt(10 if nombre == "Heading 1" else 6)
            f.keep_with_next = True
            f.line_spacing = 1.0

        cap = self._estilo("Caption", 10, base="Normal")
        cap.paragraph_format.alignment = A.CENTER
        cap.paragraph_format.space_before, cap.paragraph_format.space_after = Pt(4), Pt(10)
        cap.paragraph_format.line_spacing = 1.0

        r = self._estilo("Resumen", 10, base="Normal")
        r.paragraph_format.alignment = A.JUSTIFY

        c = self._estilo("Codigo", 10, base="Normal")
        c.paragraph_format.alignment = A.LEFT
        c.paragraph_format.line_spacing = 1.0
        c.paragraph_format.space_after = Pt(0)

        t = self._estilo("Texto tabla", 10, base="Normal")
        t.paragraph_format.alignment = A.LEFT
        t.paragraph_format.line_spacing = 1.0
        t.paragraph_format.space_after = Pt(0)

        for nombre in ("List Bullet", "List Number", "Title"):
            try:
                self._estilo(nombre, 12 if nombre != "Title" else 16, negrita=nombre == "Title")
            except Exception:
                pass

    def _pagina(self):
        from docx.enum.text import WD_ALIGN_PARAGRAPH as A
        from docx.shared import Cm, Pt
        s = self.doc.sections[0]
        s.page_width, s.page_height = Cm(21), Cm(29.7)
        s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = Cm(2.5)
        p = s.footer.paragraphs[0]
        p.alignment = A.CENTER if self.d.numeracion.startswith("c") else A.RIGHT
        run = p.add_run()
        run.font.size = Pt(10)
        self._campo(run, "PAGE", "1")

    @staticmethod
    def _campo(run, instruccion: str, valor: str):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        r = run._r
        for tipo, texto in (("begin", None), ("instr", instruccion), ("separate", None),
                            ("text", valor), ("end", None)):
            if tipo == "instr":
                el = OxmlElement("w:instrText")
                el.set(qn("xml:space"), "preserve")
                el.text = f" {texto} "
            elif tipo == "text":
                el = OxmlElement("w:t")
                el.text = texto
            else:
                el = OxmlElement("w:fldChar")
                el.set(qn("w:fldCharType"), tipo)
            r.append(el)

    def _leyenda(self, etiqueta: str, numero: str, texto: str, antes: bool):
        """'Figura 3: texto.' con el número como campo SEQ (Word lo reconoce)."""
        p = self.doc.add_paragraph(style="Caption")
        p.paragraph_format.keep_with_next = antes
        r = p.add_run(f"{etiqueta} ")
        r.bold = True
        r2 = p.add_run()
        r2.bold = True
        self._campo(r2, f"SEQ {etiqueta} \\* ARABIC", numero)
        r3 = p.add_run(": ")
        r3.bold = True
        p.add_run(texto)
        return p

    # --- partes del documento --------------------------------------------
    def titulo(self):
        from docx.enum.text import WD_ALIGN_PARAGRAPH as A
        from docx.shared import Pt
        p = self.doc.add_paragraph()
        p.alignment = A.CENTER
        p.paragraph_format.space_after = Pt(18)
        p.paragraph_format.line_spacing = 1.0
        r = p.add_run(self.d.titulo.upper())
        r.bold = True
        r.font.size = Pt(16)

    def resumen(self):
        from docx.enum.text import WD_BREAK
        d = self.d
        for titulo, texto, etiqueta, claves in (
                ("RESUMEN", d.resumen, "Palabras clave: ", d.palabras_clave),
                ("ABSTRACT", d.abstract, "Keywords: ", d.keywords)):
            if not texto:
                continue
            self.doc.add_heading(titulo, level=1)
            for par in _parrafos(texto):
                self.doc.add_paragraph(par, style="Resumen")
            if claves:
                p = self.doc.add_paragraph(style="Resumen")
                r = p.add_run(etiqueta)
                r.bold = True
                p.add_run(", ".join(claves) + ".")
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def bloques(self, plan: Plan):
        for b in plan.bloques:
            getattr(self, f"_b_{b.tipo}")(b)

    def _b_h1(self, b: B):
        texto = b.texto.upper()
        self.doc.add_heading(f"{b.numero}. {texto}" if b.numero else texto, level=1)

    def _b_h2(self, b: B):
        self.doc.add_heading(f"{b.numero} {b.texto}", level=2)

    def _b_p(self, b: B):
        self.doc.add_paragraph(b.texto)

    def _b_lista(self, b: B):
        for item in b.items:
            self.doc.add_paragraph(item, style="List Bullet")

    def _b_figura(self, b: B):
        from docx.enum.text import WD_ALIGN_PARAGRAPH as A
        from docx.shared import Cm
        from PIL import Image
        with Image.open(b.ruta) as im:
            w, h = im.size
        ancho = 15.5
        if ancho * h / w > 19:          # que no ocupe más de ~2/3 de página en alto
            ancho = 19 * w / h
        p = self.doc.add_paragraph()
        p.alignment = A.CENTER
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.space_before = Cm(0.2)
        p.add_run().add_picture(b.ruta, width=Cm(ancho))
        self._leyenda("Figura", b.numero, b.texto, antes=False)

    def _tabla_base(self, filas: int, columnas: int):
        from docx.enum.table import WD_TABLE_ALIGNMENT
        t = self.doc.add_table(rows=filas, cols=columnas)
        t.style = self.doc.styles["Table Grid"]
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        return t

    @staticmethod
    def _sombrear(celda, color="D9D9D9"):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), color)
        celda._tc.get_or_add_tcPr().append(shd)

    @staticmethod
    def _repetir_encabezado(fila):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        el = OxmlElement("w:tblHeader")
        el.set(qn("w:val"), "true")
        fila._tr.get_or_add_trPr().append(el)

    def _b_tabla(self, b: B):
        self._leyenda("Tabla", b.numero, b.texto, antes=True)
        cols = max(len(b.encabezados), *(len(f) for f in b.filas)) if b.filas else len(b.encabezados)
        t = self._tabla_base(1 + len(b.filas), cols)
        for j in range(cols):
            celda = t.rows[0].cells[j]
            celda.text = b.encabezados[j] if j < len(b.encabezados) else ""
            celda.paragraphs[0].style = "Texto tabla"
            for r in celda.paragraphs[0].runs:
                r.bold = True
            self._sombrear(celda)
        self._repetir_encabezado(t.rows[0])
        for i, fila in enumerate(b.filas, 1):
            for j in range(cols):
                celda = t.rows[i].cells[j]
                celda.text = fila[j] if j < len(fila) else ""
                celda.paragraphs[0].style = "Texto tabla"
        self._espacio()

    def _b_codigo(self, b: B):
        from docx.shared import Cm
        self._leyenda("Tabla", b.numero, b.texto, antes=True)
        t = self._tabla_base(1, 1)
        celda = t.rows[0].cells[0]
        celda.width = Cm(16)
        p = celda.paragraphs[0]
        p.style = "Codigo"
        for i, linea in enumerate(b.items):
            run = p.add_run(linea)
            if i < len(b.items) - 1:
                run.add_break()
        self._sombrear(celda, "F2F2F2")
        self._espacio()

    def _b_salto(self, b: B):
        from docx.enum.text import WD_BREAK
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def _espacio(self):
        from docx.shared import Pt
        p = self.doc.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.0

    def referencias(self):
        from docx.enum.text import WD_ALIGN_PARAGRAPH as A
        from docx.shared import Cm, Pt
        if not self.d.referencias:
            return
        self.doc.add_heading("REFERENCIAS BIBLIOGRÁFICAS", level=1)
        for i, r in enumerate(self.d.referencias, 1):
            p = self.doc.add_paragraph()
            pf = p.paragraph_format
            pf.alignment = A.LEFT
            pf.left_indent, pf.first_line_indent = Cm(1), Cm(-1)
            pf.tab_stops.add_tab_stop(Cm(1))
            pf.space_after = Pt(6)
            p.add_run(f"[{i}]\t")
            for texto, cursiva in refs.partes_ieee(r):
                run = p.add_run(texto)
                run.italic = cursiva

    def guardar(self, ruta: Path):
        cp = self.doc.core_properties
        cp.title = self.d.titulo
        cp.language = "es-EC"
        self.doc.save(ruta)


# ---------------------------------------------------------------------------
# LaTeX
# ---------------------------------------------------------------------------

_LATEX_ESC = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "$": r"\$", "&": r"\&",
              "#": r"\#", "^": r"\textasciicircum{}", "_": r"\_", "%": r"\%",
              "~": r"\textasciitilde{}", "<": r"\textless{}", ">": r"\textgreater{}",
              "|": r"\textbar{}", "—": "---", "–": "--"}


def esc(texto: str) -> str:
    return "".join(_LATEX_ESC.get(c, c) for c in str(texto))


def _esc_url(texto: str) -> str:
    """Escapa y deja los enlaces (DOI, handle, URL) como \\url{} para que corten bien."""
    partes = re.split(r"(https?://\S+?)(?=[.,;]?(?:\s|$))", texto)
    return "".join((r"\url{" + p + "}") if p.startswith(("http://", "https://")) else esc(p)
                   for p in partes)


class _Latex:
    def __init__(self, d: DatosInforme, carpeta: Path):
        self.d = d
        self.carpeta = carpeta
        self.l: list[str] = []

    def preambulo(self):
        d = self.d
        pie = r"\fancyfoot[C]{\thepage}" if d.numeracion.startswith("c") else r"\fancyfoot[R]{\thepage}"
        self.l += [
            r"\documentclass[12pt,a4paper]{article}",
            r"\usepackage[T1]{fontenc}",
            r"\usepackage[utf8]{inputenc}",
            r"\usepackage[spanish,es-tabla,es-nodecimaldot]{babel}",
            r"\usepackage{mathptmx} % Times New Roman",
            r"\usepackage[margin=2.5cm]{geometry}",
            r"\usepackage{setspace}",
            rf"\setstretch{{{d.interlineado}}}",
            r"\usepackage{graphicx}",
            r"\usepackage{float}",
            r"\usepackage{array,tabularx}",
            r"\usepackage{enumitem}",
            r"\usepackage{xcolor}",
            r"\usepackage[labelsep=colon,labelfont=bf,font=small,justification=centering]{caption}",
            r"\usepackage{titlesec}",
            r"\titleformat{\section}{\fontsize{16}{19}\selectfont\bfseries}{\thesection.}{0.5em}{\MakeUppercase}",
            r"\titleformat{\subsection}{\fontsize{14}{17}\selectfont\bfseries}{\thesubsection}{0.5em}{}",
            r"\titlespacing*{\section}{0pt}{18pt}{10pt}",
            r"\usepackage{fancyhdr}",
            r"\pagestyle{fancy}",
            r"\fancyhf{}",
            pie,
            r"\renewcommand{\headrulewidth}{0pt}",
            r"\usepackage{listings}",
            r"\lstset{basicstyle=\rmfamily\small,breaklines=true,frame=single,"
            r"backgroundcolor=\color[gray]{0.95},columns=fullflexible,keepspaces=true,"
            r"literate={á}{{\'a}}1 {é}{{\'e}}1 {í}{{\'i}}1 {ó}{{\'o}}1 {ú}{{\'u}}1 "
            r"{ñ}{{\~n}}1 {Á}{{\'A}}1 {É}{{\'E}}1 {Í}{{\'I}}1 {Ó}{{\'O}}1 {Ú}{{\'U}}1 {Ñ}{{\~N}}1}",
            r"\usepackage[hidelinks]{hyperref}",
            r"\urlstyle{same}",
            r"\addto\captionsspanish{\renewcommand{\refname}{Referencias bibliográficas}}",
            r"\setlength{\parskip}{6pt}",
            r"\setlength{\parindent}{0pt}",
            "",
            rf"\title{{{esc(d.titulo)}}}",
            r"\begin{document}",
        ]

    def titulo(self):
        self.l += [r"\begin{center}",
                   rf"{{\fontsize{{16}}{{19}}\selectfont\bfseries {esc(self.d.titulo.upper())}\par}}",
                   r"\end{center}", r"\vspace{12pt}"]

    def resumen(self):
        d = self.d
        for titulo, texto, etiqueta, claves in (
                ("Resumen", d.resumen, "Palabras clave:", d.palabras_clave),
                ("Abstract", d.abstract, "Keywords:", d.keywords)):
            if not texto:
                continue
            self.l.append(rf"\section*{{{titulo}}}")
            self.l.append(r"{\footnotesize")
            for par in _parrafos(texto):
                self.l += [esc(par), ""]
            if claves:
                self.l.append(rf"\textbf{{{etiqueta}}} {esc(', '.join(claves))}.")
            self.l.append(r"\par}")
        self.l.append(r"\newpage")

    def _ruta(self, ruta: str) -> str:
        p = Path(ruta)
        try:
            return p.relative_to(self.carpeta).as_posix()
        except ValueError:
            destino = self.carpeta / p.name
            if not destino.exists():
                shutil.copy(p, destino)
            return p.name

    def bloques(self, plan: Plan):
        for b in plan.bloques:
            if b.tipo == "h1":
                self.l.append(rf"\section{{{esc(b.texto)}}}" if b.numero
                              else rf"\section*{{{esc(b.texto)}}}")
            elif b.tipo == "h2":
                self.l.append(rf"\subsection{{{esc(b.texto)}}}")
            elif b.tipo == "p":
                self.l += [esc(b.texto), ""]
            elif b.tipo == "lista":
                self.l.append(r"\begin{itemize}[leftmargin=*]")
                self.l += [rf"\item {esc(i)}" for i in b.items]
                self.l.append(r"\end{itemize}")
            elif b.tipo == "figura":
                self.l += [r"\begin{figure}[H]", r"\centering",
                           rf"\includegraphics[width=0.95\linewidth,height=0.62\textheight,"
                           rf"keepaspectratio]{{{self._ruta(b.ruta)}}}",
                           rf"\caption{{{esc(b.texto)}}}", r"\end{figure}"]
            elif b.tipo == "tabla":
                cols = max([len(b.encabezados)] + [len(f) for f in b.filas])
                spec = "|" + "|".join([r">{\raggedright\arraybackslash}X"] * cols) + "|"
                fila = lambda celdas: " & ".join(esc(c) for c in (celdas + [""] * cols)[:cols]) + r" \\ \hline"
                self.l += [r"\begin{table}[H]", r"\centering", rf"\caption{{{esc(b.texto)}}}",
                           r"\small", rf"\begin{{tabularx}}{{\linewidth}}{{{spec}}}", r"\hline",
                           " & ".join(rf"\textbf{{{esc(e)}}}" for e in (b.encabezados + [""] * cols)[:cols])
                           + r" \\ \hline"]
                self.l += [fila(f) for f in b.filas]
                self.l += [r"\end{tabularx}", r"\end{table}"]
            elif b.tipo == "codigo":
                self.l += [r"\begin{center}", rf"\captionof{{table}}{{{esc(b.texto)}}}",
                           r"\end{center}", r"\vspace{-10pt}", r"\begin{lstlisting}"]
                self.l += [c.replace(r"\end{lstlisting}", "") for c in b.items]
                self.l += [r"\end{lstlisting}", ""]
            elif b.tipo == "salto":
                self.l.append(r"\newpage")

    def referencias(self):
        if not self.d.referencias:
            return
        self.l.append(r"\begin{thebibliography}{99}")
        for i, r in enumerate(self.d.referencias, 1):
            partes = "".join((rf"\textit{{{_esc_url(t)}}}" if c else _esc_url(t))
                             for t, c in refs.partes_ieee(r))
            self.l.append(rf"\bibitem{{ref{i}}} {partes}")
        self.l.append(r"\end{thebibliography}")

    def guardar(self, ruta: Path):
        self.l.append(r"\end{document}")
        ruta.write_text("\n".join(self.l) + "\n", encoding="utf-8")


def compilar_pdf(tex: Path) -> Path | None:
    """Compila el .tex si hay pdflatex instalado (MiKTeX/TeX Live). Si no, None."""
    exe = shutil.which("pdflatex")
    if not exe:
        return None
    for _ in range(2):  # dos pasadas por las referencias cruzadas
        res = subprocess.run([exe, "-interaction=nonstopmode", "-halt-on-error", tex.name],
                             cwd=tex.parent, capture_output=True, timeout=180)
        if res.returncode != 0:
            return None
    pdf = tex.with_suffix(".pdf")
    return pdf if pdf.exists() else None


# ---------------------------------------------------------------------------
# Punto de entrada
# ---------------------------------------------------------------------------

def _nombre_archivo(titulo: str) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode()
    t = re.sub(r"[^\w\s-]", "", t).strip()
    return re.sub(r"\s+", "_", t)[:60] or "Informe"


def generar(d: DatosInforme, pasos: list, tablas: list[Tabla], carpeta: Path,
            compilar: bool = True) -> tuple[Path, list[str]]:
    """Crea el informe y devuelve (ruta, avisos de calidad)."""
    carpeta.mkdir(parents=True, exist_ok=True)
    plan = construir_plan(d, pasos, tablas)
    avisos = validar_datos(d) + refs.validar(d.referencias, textos_citables(d, plan))
    base = carpeta / f"Informe_{_nombre_archivo(d.titulo)}"

    if d.formato.lower() in ("tex", "latex"):
        lx = _Latex(d, carpeta)
        lx.preambulo()
        lx.titulo()
        if d.incluir_resumen:
            lx.resumen()
        lx.bloques(plan)
        lx.referencias()
        ruta = base.with_suffix(".tex")
        lx.guardar(ruta)
        if compilar:
            pdf = compilar_pdf(ruta)
            if pdf is None and shutil.which("pdflatex"):
                avisos.append("pdflatex no pudo compilar el .tex; revisa el .log en la carpeta.")
        return ruta, avisos

    w = _Word(d)
    w.titulo()
    if d.incluir_resumen:
        w.resumen()
    w.bloques(plan)
    w.referencias()
    ruta = base.with_suffix(".docx")
    w.guardar(ruta)
    return ruta, avisos
