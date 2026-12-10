"""Referencias bibliográficas en estilo IEEE con metadatos de validación.

- ``partes_ieee`` arma la referencia como segmentos (texto, cursiva) para Word y LaTeX.
- ``validar`` avisa si falta DOI/ISBN/ISSN/Scopus ID o si hay citas [n] sin referencia.
- ``buscar_crossref`` / ``por_doi`` consultan la API pública de Crossref para obtener
  metadatos reales (nunca se inventan). Con la variable ``SCOPUS_API_KEY`` también se
  consulta el Scopus ID.
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request

TIPOS = ("articulo", "conferencia", "libro", "capitulo", "norma", "tesis", "web", "otro")

Segmento = tuple[str, bool]  # (texto, cursiva)


# ---------------------------------------------------------------------------
# Formato
# ---------------------------------------------------------------------------

def _iniciales(nombres: str) -> str:
    partes = re.split(r"[\s]+", nombres.strip())
    salida = []
    for p in partes:
        if not p:
            continue
        sub = [s for s in p.split("-") if s]
        salida.append("-".join(s[0].upper() + "." for s in sub))
    return " ".join(salida)


def autor_ieee(autor: str) -> str:
    """'Pérez Gómez, Juan Carlos' -> 'J. C. Pérez Gómez'. Sin coma se deja igual."""
    autor = autor.strip()
    if "," in autor:
        apellidos, nombres = [x.strip() for x in autor.split(",", 1)]
        return f"{_iniciales(nombres)} {apellidos}".strip() if nombres else apellidos
    return autor


def autores_ieee(autores: list[str] | str | None) -> str:
    if not autores:
        return ""
    if isinstance(autores, str):
        autores = [a for a in re.split(r";", autores) if a.strip()]
    lista = [autor_ieee(a) for a in autores]
    if len(lista) > 6:
        return f"{lista[0]} et al."
    if len(lista) == 1:
        return lista[0]
    return ", ".join(lista[:-1]) + " y " + lista[-1]


def doi_limpio(doi: str | None) -> str | None:
    if not doi:
        return None
    d = doi.strip()
    d = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", d, flags=re.I)
    return d or None


def _identificadores(r: dict) -> list[str]:
    ids = []
    if r.get("isbn"):
        ids.append(f"ISBN: {_unir(r['isbn'])}.")
    if r.get("issn"):
        ids.append(f"ISSN: {_unir(r['issn'])}.")
    doi = doi_limpio(r.get("doi"))
    if doi:
        ids.append(f"DOI: https://doi.org/{doi}.")
    if r.get("scopus_id"):
        ids.append(f"Scopus ID: {r['scopus_id']}.")
    if r.get("handle"):
        ids.append(f"Handle: {r['handle']}.")
    if r.get("url") and not doi and not r.get("handle"):
        ids.append(f"[En línea]. Disponible: {r['url']}")
    return ids


def _unir(v) -> str:
    return ", ".join(v) if isinstance(v, (list, tuple)) else str(v)


def partes_ieee(r: dict | str) -> list[Segmento]:
    """Referencia IEEE (en español) como segmentos de texto con o sin cursiva."""
    if isinstance(r, str):
        return [(r.strip(), False)]
    tipo = (r.get("tipo") or "articulo").lower()
    autores = autores_ieee(r.get("autores")) or r.get("organizacion") or ""
    titulo = (r.get("titulo") or "").strip().rstrip(".")
    anio = r.get("anio") or r.get("año") or "s.f."
    s: list[Segmento] = []

    def t(x: str):
        if x:
            s.append((x, False))

    def c(x: str):
        if x:
            s.append((x, True))

    vol = f", vol. {r['volumen']}" if r.get("volumen") else ""
    num = f", no. {r['numero']}" if r.get("numero") else ""
    pags = f", pp. {r['paginas']}" if r.get("paginas") else ""

    if tipo == "articulo":
        t(f'{autores}, "{titulo}," ')
        c(r.get("revista") or "")
        t(f"{vol}{num}{pags}, {anio}.")
    elif tipo == "conferencia":
        t(f'{autores}, "{titulo}," en ')
        c(r.get("conferencia") or r.get("revista") or "")
        lugar = f", {r['ciudad']}" if r.get("ciudad") else ""
        t(f"{lugar}, {anio}{pags}.")
    elif tipo == "libro":
        t(f"{autores}, " if autores else "")
        c(titulo)
        ed = f", {r['edicion']} ed" if r.get("edicion") else ""
        lugar = f"{r['ciudad']}: " if r.get("ciudad") else ""
        t(f"{ed}. {lugar}{r.get('editorial') or ''}, {anio}.".replace(". , ", ". "))
    elif tipo == "capitulo":
        t(f'{autores}, "{titulo}," en ')
        c(r.get("libro") or r.get("revista") or "")
        eds = f", {autores_ieee(r['editores'])}, Eds" if r.get("editores") else ""
        lugar = f"{r['ciudad']}: " if r.get("ciudad") else ""
        t(f"{eds}. {lugar}{r.get('editorial') or ''}, {anio}{pags}.")
    elif tipo == "norma":
        c(titulo)
        codigo = f", {r['codigo']}" if r.get("codigo") else ""
        org = f", {r.get('organizacion')}" if r.get("organizacion") else ""
        t(f"{codigo}{org}, {anio}.")
    elif tipo == "tesis":
        grado = r.get("grado") or "Tesis de grado"
        t(f'{autores}, "{titulo}," {grado}, {r.get("universidad") or r.get("editorial") or ""}'
          f'{", " + r["ciudad"] if r.get("ciudad") else ""}, {anio}.')
    else:  # web, manual, informe, otro
        t(f'{autores}, "{titulo}," ' if autores else f'"{titulo}," ')
        if r.get("organizacion") and r.get("organizacion") != autores:
            t(f"{r['organizacion']}, ")
        t(f"{anio}.")

    ids = _identificadores(r)
    if ids:
        t(" " + " ".join(ids))
    # limpieza de comas dobles por campos vacíos
    return [(re.sub(r"\s+,", ",", re.sub(r",\s*,", ",", x)), it) for x, it in s]


def texto_ieee(r: dict | str) -> str:
    return "".join(x for x, _ in partes_ieee(r))


# ---------------------------------------------------------------------------
# Validación
# ---------------------------------------------------------------------------

CITA = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")


def citas_en(texto: str) -> set[int]:
    numeros: set[int] = set()
    for grupo in CITA.findall(texto or ""):
        for parte in re.split(r"\s*,\s*", grupo):
            if re.search(r"[-–]", parte):
                a, b = [int(x) for x in re.split(r"\s*[-–]\s*", parte)]
                numeros.update(range(min(a, b), max(a, b) + 1))
            elif parte.strip():
                numeros.add(int(parte))
    return numeros


def validar(referencias: list[dict | str], textos: list[str]) -> list[str]:
    avisos: list[str] = []
    for i, r in enumerate(referencias, 1):
        if isinstance(r, str):
            if not re.search(r"doi|isbn|issn|scopus|handle", r, re.I):
                avisos.append(f"[{i}] no muestra DOI, ISBN, ISSN, Scopus ID ni Handle.")
            continue
        tipo = (r.get("tipo") or "articulo").lower()
        if tipo not in TIPOS:
            avisos.append(f"[{i}] tipo '{tipo}' desconocido; usa uno de: {', '.join(TIPOS)}.")
        if not r.get("titulo"):
            avisos.append(f"[{i}] no tiene título.")
        if not (r.get("autores") or r.get("organizacion")):
            avisos.append(f"[{i}] no tiene autores ni organización.")
        if not (r.get("anio") or r.get("año")):
            avisos.append(f"[{i}] no tiene año.")
        tiene_id = any(r.get(k) for k in ("doi", "isbn", "issn", "scopus_id", "handle"))
        if not tiene_id:
            avisos.append(f"[{i}] no tiene identificador persistente (DOI, ISBN, ISSN, "
                          "Scopus ID o Handle).")
        if tipo in ("articulo", "conferencia") and not r.get("doi"):
            avisos.append(f"[{i}] es un {tipo} sin DOI.")
        if tipo == "libro" and not r.get("isbn"):
            avisos.append(f"[{i}] es un libro sin ISBN.")
        if tipo == "norma" and not r.get("codigo"):
            avisos.append(f"[{i}] es una norma sin código (p. ej. ISO/IEC 25010:2023).")
    citadas: set[int] = set()
    for tx in textos:
        citadas |= citas_en(tx)
    n = len(referencias)
    fuera = sorted(c for c in citadas if c < 1 or c > n)
    if fuera:
        avisos.append(f"Se cita {', '.join(f'[{c}]' for c in fuera)} pero solo hay {n} referencias.")
    sin_citar = [i for i in range(1, n + 1) if i not in citadas]
    if sin_citar and n:
        avisos.append("Referencias que no se citan en el texto: "
                      + ", ".join(f"[{i}]" for i in sin_citar) + ".")
    return avisos


# ---------------------------------------------------------------------------
# Crossref / Scopus
# ---------------------------------------------------------------------------

_TIPO_CROSSREF = {
    "journal-article": "articulo", "proceedings-article": "conferencia",
    "book": "libro", "monograph": "libro", "edited-book": "libro", "reference-book": "libro",
    "book-chapter": "capitulo", "book-section": "capitulo", "standard": "norma",
    "dissertation": "tesis", "report": "otro",
}


def _http_json(url: str, cabeceras: dict | None = None, tiempo: float = 20) -> dict:
    correo = os.environ.get("PT_MCP_CORREO", "")
    ua = "packet-tracer-mcp/1.1 (informes" + (f"; mailto:{correo}" if correo else "") + ")"
    req = urllib.request.Request(url, headers={"User-Agent": ua, **(cabeceras or {})})
    with urllib.request.urlopen(req, timeout=tiempo) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _de_crossref(m: dict) -> dict:
    tipo = _TIPO_CROSSREF.get(m.get("type", ""), "otro")
    autores = []
    for a in m.get("author", []) or []:
        if a.get("family"):
            autores.append(f"{a['family']}, {a.get('given', '')}".strip().rstrip(","))
        elif a.get("name"):
            autores.append(a["name"])
    fecha = (m.get("published-print") or m.get("published-online") or m.get("issued") or {})
    partes = (fecha.get("date-parts") or [[None]])[0]
    contenedor = (m.get("container-title") or [None])[0]
    r = {
        "tipo": tipo,
        "autores": autores,
        "titulo": (m.get("title") or [""])[0],
        "anio": partes[0] if partes else None,
        "volumen": m.get("volume"),
        "numero": m.get("issue"),
        "paginas": (m.get("page") or "").replace("-", "–") or None,
        "editorial": m.get("publisher"),
        "issn": m.get("ISSN"),
        "isbn": m.get("ISBN"),
        "doi": m.get("DOI"),
        "citado_por": m.get("is-referenced-by-count"),
    }
    if tipo == "articulo":
        r["revista"] = contenedor
    elif tipo == "conferencia":
        r["conferencia"] = contenedor
    elif tipo == "capitulo":
        r["libro"] = contenedor
    return {k: v for k, v in r.items() if v not in (None, "", [])}


def buscar_crossref(consulta: str, filas: int = 5, desde_anio: int | None = None,
                    tipo: str | None = None) -> list[dict]:
    """Busca trabajos con DOI en Crossref. Devuelve referencias listas para el informe."""
    filtros = []
    if desde_anio:
        filtros.append(f"from-pub-date:{int(desde_anio)}")
    inverso = {v: k for k, v in _TIPO_CROSSREF.items()}
    if tipo and tipo in inverso:
        filtros.append(f"type:{inverso[tipo]}")
    params = {"query.bibliographic": consulta, "rows": max(1, min(int(filas), 20)),
              "select": "DOI,title,author,type,container-title,volume,issue,page,"
                        "published-print,published-online,issued,ISSN,ISBN,publisher,"
                        "is-referenced-by-count"}
    if filtros:
        params["filter"] = ",".join(filtros)
    datos = _http_json("https://api.crossref.org/works?" + urllib.parse.urlencode(params))
    return [_de_crossref(m) for m in datos.get("message", {}).get("items", [])]


def por_doi(doi: str) -> dict:
    """Metadatos completos de un DOI (y Scopus ID si hay SCOPUS_API_KEY)."""
    d = doi_limpio(doi)
    if not d:
        raise ValueError("DOI vacío.")
    datos = _http_json("https://api.crossref.org/works/" + urllib.parse.quote(d))
    r = _de_crossref(datos["message"])
    sid = scopus_id(d)
    if sid:
        r["scopus_id"] = sid
    return r


def scopus_id(doi: str) -> str | None:
    clave = os.environ.get("SCOPUS_API_KEY")
    if not clave:
        return None
    try:
        q = urllib.parse.urlencode({"query": f"DOI({doi})", "field": "eid"})
        datos = _http_json("https://api.elsevier.com/content/search/scopus?" + q,
                           {"X-ELS-APIKey": clave, "Accept": "application/json"})
        entradas = datos.get("search-results", {}).get("entry", [])
        return entradas[0].get("eid") if entradas and "error" not in entradas[0] else None
    except Exception:
        return None
