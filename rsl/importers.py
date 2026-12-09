"""Importadores BibTeX, RIS, CSV/TSV (Scopus, IEEE Xplore, ACM, WoS) e WoS texto marcado.

Nenhum registro é descartado: cada entrada do arquivo vira exatamente um registro
(CA1 exige a contagem exata). Os campos originais vão intactos para ``bruto``.
"""
from __future__ import annotations

import csv
import io
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .normalize import parse_year

CAMPOS = ("titulo", "autores", "ano", "venue", "doi", "resumo", "palavras_chave", "tipo")


@dataclass
class Registro:
    bruto: dict
    titulo: str = ""
    autores: str | None = None
    ano: int | None = None
    venue: str | None = None
    doi: str | None = None
    resumo: str | None = None
    palavras_chave: str | None = None
    tipo: str | None = None


@dataclass
class ResultadoImportacao:
    formato: str
    registros: list[Registro] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)


class ErroImportacao(ValueError):
    pass


# --------------------------------------------------------------------------- texto

def decodificar(data: bytes) -> str:
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        return data.decode("utf-16")
    if len(data) > 4 and data[1:2] == b"\x00" and data[3:4] == b"\x00":
        try:
            return data.decode("utf-16-le")
        except UnicodeDecodeError:
            pass
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _limpa(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, (list, tuple)):
        v = "; ".join(str(x).strip() for x in v if str(x).strip())
    s = re.sub(r"\s+", " ", str(v)).strip()
    if len(s) >= 2 and s[0] == "{" and s[-1] == "}":
        s = s[1:-1].strip()
    return s or None


def _primeiro(d: dict, *chaves):
    for k in chaves:
        v = d.get(k)
        if v not in (None, "", []):
            return v
    return None


# --------------------------------------------------------------------------- detecção

_RIS_TAG = re.compile(r"^[A-Z][A-Z0-9]  - ", re.M)
_WOS_TAG = re.compile(r"^(FN|VR|PT) ", re.M)


def detectar_formato(nome: str, texto: str) -> str:
    ext = Path(nome or "").suffix.lower()
    head = texto.lstrip()[:5000]
    if ext in (".bib", ".bibtex"):
        return "bibtex"
    if ext == ".ris":
        return "ris"
    if ext in (".csv", ".tsv"):
        return "csv"
    # .txt e desconhecidos: inspeção de conteúdo
    if re.match(r"(%[^\n]*\n\s*)*@\w+\s*[{(]", head):
        return "bibtex"
    if re.search(r"^TY  - ", head, re.M):
        return "ris"
    if re.match(r"(FN |VR |PT )", head) and re.search(r"^ER\s*$", texto, re.M):
        return "wos_txt"
    if "@" in head[:200] and re.search(r"@\w+\s*\{", head):
        return "bibtex"
    return "csv"


# --------------------------------------------------------------------------- BibTeX

def importar_bibtex(texto: str) -> ResultadoImportacao:
    import bibtexparser
    from bibtexparser.bparser import BibTexParser
    from bibtexparser.customization import convert_to_unicode

    parser = BibTexParser(common_strings=True, ignore_nonstandard_types=False)
    parser.customization = convert_to_unicode
    parser.homogenize_fields = False
    db = bibtexparser.loads(texto, parser=parser)
    res = ResultadoImportacao("bibtex")
    for e in db.entries:
        bruto = dict(e)
        r = Registro(
            bruto=bruto,
            titulo=_limpa(e.get("title")) or "",
            autores=_limpa(e.get("author")),
            ano=parse_year(e.get("year") or e.get("date")),
            venue=_limpa(_primeiro(e, "journal", "booktitle", "journaltitle", "publisher", "series")),
            doi=_limpa(e.get("doi")),
            resumo=_limpa(e.get("abstract")),
            palavras_chave=_limpa(_primeiro(e, "author_keywords", "keywords", "author-keywords")),
            tipo=_limpa(_primeiro(e, "document_type", "type")) or e.get("ENTRYTYPE"),
        )
        res.registros.append(r)
    esperado = len(re.findall(r"^\s*@(?!(?:comment|string|preamble)\b)\w+\s*[{(]", texto, re.M | re.I))
    if esperado != len(res.registros):
        res.avisos.append(
            f"O arquivo parece conter {esperado} entradas BibTeX, mas {len(res.registros)} foram lidas; "
            "verifique entradas malformadas.")
    return res


# --------------------------------------------------------------------------- RIS

def importar_ris(texto: str) -> ResultadoImportacao:
    import rispy

    entries = rispy.loads(texto)
    res = ResultadoImportacao("ris")
    for e in entries:
        bruto = {k: v for k, v in e.items()}
        doi = _primeiro(e, "doi")
        if not doi:
            for u in e.get("urls", []) or []:
                if "doi.org/" in str(u):
                    doi = u
                    break
        r = Registro(
            bruto=bruto,
            titulo=_limpa(_primeiro(e, "title", "primary_title", "translated_title")) or "",
            autores=_limpa(_primeiro(e, "authors", "first_authors")),
            ano=parse_year(_primeiro(e, "year", "publication_year", "date")),
            venue=_limpa(_primeiro(e, "secondary_title", "journal_name", "alternate_title3",
                                   "alternate_title1", "alternate_title2", "tertiary_title")),
            doi=_limpa(doi),
            resumo=_limpa(_primeiro(e, "abstract", "notes_abstract")),
            palavras_chave=_limpa(_primeiro(e, "keywords")),
            tipo=_limpa(_primeiro(e, "type_of_reference")),
        )
        res.registros.append(r)
    esperado = len(re.findall(r"^TY  - ", texto, re.M))
    if esperado != len(res.registros):
        res.avisos.append(f"O arquivo contém {esperado} marcadores TY, mas {len(res.registros)} registros foram lidos.")
    return res


# --------------------------------------------------------------------------- CSV / TSV

ALIASES = {
    "titulo": ["title", "document title", "article title", "ti", "titulo", "título"],
    "autores": ["authors", "author", "au", "author names", "autores", "af", "author full names"],
    "ano": ["year", "publication year", "py", "publication_year", "issued", "ano"],
    "venue": ["source title", "publication title", "so", "container-title", "journal", "booktitle",
              "venue", "publication", "source", "journal/book", "conference title"],
    "doi": ["doi", "di", "d.o.i."],
    "resumo": ["abstract", "ab", "resumo"],
    "palavras_chave": ["author keywords", "author_keywords", "keywords", "de", "ieee terms",
                       "index keywords", "palavras-chave"],
    "tipo": ["document type", "dt", "document identifier", "type", "pt", "item type", "tipo"],
}


def _escolhe_delimitador(texto: str) -> str:
    primeira = texto.split("\n", 1)[0]
    contagens = {d: primeira.count(d) for d in ("\t", ",", ";", "|")}
    d, n = max(contagens.items(), key=lambda kv: kv[1])
    if n == 0:
        try:
            return csv.Sniffer().sniff(texto[:20000], delimiters=",;\t|").delimiter
        except csv.Error:
            return ","
    return d


def _mapear_colunas(cabecalho: list[str]) -> dict[str, str]:
    norm = {c: re.sub(r"\s+", " ", (c or "").strip().strip('"').lower()) for c in cabecalho}
    mapa: dict[str, str] = {}
    for campo, aliases in ALIASES.items():
        for a in aliases:
            achou = [c for c, n in norm.items() if n == a]
            if achou:
                mapa[campo] = achou[0]
                break
    return mapa


def importar_csv(texto: str) -> ResultadoImportacao:
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
    delim = _escolhe_delimitador(texto)
    reader = csv.DictReader(io.StringIO(texto, newline=""), delimiter=delim,
                            quoting=csv.QUOTE_NONE if delim == "\t" and '"' not in texto.split("\n", 1)[0] else csv.QUOTE_MINIMAL)
    cab = reader.fieldnames or []
    mapa = _mapear_colunas(cab)
    res = ResultadoImportacao("tsv" if delim == "\t" else "csv")
    if "titulo" not in mapa:
        res.avisos.append("Coluna de título não encontrada; cabeçalho: " + ", ".join(cab[:15]))
    for row in reader:
        bruto = {k: v for k, v in row.items() if k is not None}
        if None in row:  # colunas excedentes
            bruto["_extras"] = row[None]
        if not any((v or "").strip() for v in bruto.values() if isinstance(v, str)):
            continue  # linha totalmente vazia não é registro
        g = lambda campo: row.get(mapa[campo]) if campo in mapa else None  # noqa: E731
        kw = g("palavras_chave")
        if not kw:
            alts = ["ieee terms", "index keywords"] + (["id"] if any((c or "").strip() == "TI" for c in cab) else [])
            for alt in alts:
                col = next((c for c in cab if (c or "").strip().lower() == alt), None)
                if col and row.get(col):
                    kw = row.get(col)
                    break
        res.registros.append(Registro(
            bruto=bruto,
            titulo=_limpa(g("titulo")) or "",
            autores=_limpa(g("autores")),
            ano=parse_year(g("ano")),
            venue=_limpa(g("venue")),
            doi=_limpa(g("doi")),
            resumo=_limpa(g("resumo")),
            palavras_chave=_limpa(kw),
            tipo=_limpa(g("tipo")),
        ))
    return res


# --------------------------------------------------------------------------- WoS texto marcado

def importar_wos_txt(texto: str) -> ResultadoImportacao:
    res = ResultadoImportacao("wos_txt")
    atual: dict[str, list[str]] = {}
    tag = None
    for linha in texto.splitlines():
        if not linha.strip():
            continue
        if linha.startswith("ER"):
            if atual:
                res.registros.append(_wos_registro(atual))
            atual, tag = {}, None
            continue
        if linha[:2] in ("FN", "VR", "EF") and linha[2:3] in (" ", ""):
            continue
        if linha[:2].strip() and linha[2:3] in (" ", ""):
            tag = linha[:2]
            atual.setdefault(tag, []).append(linha[3:].strip())
        elif tag:
            atual[tag].append(linha.strip())
    if atual:
        res.registros.append(_wos_registro(atual))
    return res


def _wos_registro(d: dict[str, list[str]]) -> Registro:
    bruto = {k: (v if k in ("AU", "AF", "CR") else " ".join(v)) for k, v in d.items()}
    j = lambda k: " ".join(d.get(k, [])) or None  # noqa: E731
    return Registro(
        bruto=bruto,
        titulo=_limpa(j("TI")) or "",
        autores=_limpa("; ".join(d.get("AU", []))),
        ano=parse_year(j("PY")),
        venue=_limpa(j("SO")),
        doi=_limpa(j("DI")),
        resumo=_limpa(j("AB")),
        palavras_chave=_limpa(j("DE") or j("ID")),
        tipo=_limpa(j("DT")),
    )


# --------------------------------------------------------------------------- entrada

def importar_bytes(nome: str, data: bytes) -> ResultadoImportacao:
    texto = decodificar(data)
    fmt = detectar_formato(nome, texto)
    if fmt == "bibtex":
        res = importar_bibtex(texto)
    elif fmt == "ris":
        res = importar_ris(texto)
    elif fmt == "wos_txt":
        res = importar_wos_txt(texto)
    else:
        res = importar_csv(texto)
    if not res.registros:
        res.avisos.append("Nenhum registro encontrado no arquivo.")
    return res
