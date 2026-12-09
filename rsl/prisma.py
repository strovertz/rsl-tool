"""Contagens PRISMA 2020, invariantes (§9.2), SVG e CSV (formato PRISMA2020, Haddaway et al. 2022).

Cada caixa é calculada de forma independente a partir das tabelas, para que as
invariantes sejam uma verificação real e não uma tautologia.
"""
from __future__ import annotations

import csv
import io
import json
import textwrap
from xml.sax.saxutils import escape

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import (DedupCandidate, Decision, DuplicateLink, ProtocolVersion, RawRecord, Review,
                     SearchRun, Source, Study)

EC_NAO_RECUPERADO = "EC7"  # "Texto completo indisponível" -> caixa "não recuperados"
INCLUI = ("incluir", "duvida")


def decisoes_vigentes(session: Session, fase: str | None = None) -> dict[tuple[int, str], Decision]:
    """(study_id, fase) -> decisão vigente (maior id, não anulada, do revisor principal)."""
    review = session.scalar(select(Review).order_by(Review.id))
    q = select(Decision).where(Decision.anulada_em.is_(None), Decision.revisor == review.revisor_principal)
    if fase:
        q = q.where(Decision.fase == fase)
    out: dict[tuple[int, str], Decision] = {}
    for d in session.scalars(q.order_by(Decision.id)):
        out[(d.study_id, d.fase)] = d
    return out


def _codigos_exclusao(session: Session) -> list[str]:
    pv = session.scalar(select(ProtocolVersion).order_by(ProtocolVersion.numero.desc()))
    if not pv:
        return []
    return [c["codigo"] for c in json.loads(pv.conteudo_json).get("criterios_exclusao", [])]


def _inv(nome: str, termos: list[tuple[str, int]], resultado: int, rotulo_res: str) -> dict:
    """termos: [(sinal, valor)] com o primeiro sinal '+'."""
    valor = 0
    partes = []
    for i, (sinal, v) in enumerate(termos):
        valor = valor + v if sinal == "+" else valor - v
        partes.append(str(v) if i == 0 else f"{'+' if sinal == '+' else '−'} {v}")
    ok = valor == resultado
    return {"nome": nome, "expressao": " ".join(partes) + f" = {resultado}", "ok": ok,
            "detalhe": "" if ok else f"esperado {valor}, encontrado {resultado} ({rotulo_res})"}


def calcular(session: Session) -> dict:
    fontes = {s.id: s for s in session.scalars(select(Source).order_by(Source.id))}
    codigos = _codigos_exclusao(session)

    # estudos com sua fonte de origem (via raw_record -> search_run)
    linhas = session.execute(
        select(Study.id, Study.merged_into_id, Study.origem, SearchRun.source_id)
        .select_from(Study)
        .outerjoin(RawRecord, RawRecord.id == Study.raw_record_id)
        .outerjoin(SearchRun, SearchRun.id == RawRecord.search_run_id)).all()

    vig = decisoes_vigentes(session)

    def ta(sid):
        return vig.get((sid, "TA"))

    def ft(sid):
        return vig.get((sid, "FT"))

    # ---- Identificação
    por_base = {s.nome: 0 for s in fontes.values() if s.origem == "bases"}
    for _sid, _m, _o, src in linhas:
        if src in fontes and fontes[src].origem == "bases":
            por_base[fontes[src].nome] += 1
    total = sum(por_base.values())
    bases_ids = {sid for sid, _m, _o, src in linhas if src in fontes and fontes[src].origem == "bases"}
    duplicatas = sum(1 for sid, m, _o, _s in linhas if m is not None and sid in bases_ids)
    automacao = 0
    outros_removidos = 0

    # ---- Triagem (título/resumo)
    ativos_bases = [sid for sid, m, _o, _s in linhas if m is None and sid in bases_ids]
    triados = len(ativos_bases)
    excl_ta = [sid for sid in ativos_bases if ta(sid) and ta(sid).decisao == "excluir"]
    pend_ta = sum(1 for sid in ativos_bases if ta(sid) is None)
    por_motivo_ta = {c: 0 for c in codigos}
    for sid in excl_ta:
        k = ta(sid).reason_code or "(sem motivo)"
        por_motivo_ta[k] = por_motivo_ta.get(k, 0) + 1

    # ---- Elegibilidade (texto completo)
    buscados_ids = [sid for sid in ativos_bases if ta(sid) and ta(sid).decisao in INCLUI]
    buscados = len(buscados_ids)
    nao_rec = sum(1 for sid in ativos_bases
                  if ta(sid) and ta(sid).decisao in INCLUI and ft(sid) and ft(sid).decisao == "excluir"
                  and ft(sid).reason_code == EC_NAO_RECUPERADO)
    avaliados = sum(1 for sid in ativos_bases
                    if ta(sid) and ta(sid).decisao in INCLUI
                    and not (ft(sid) and ft(sid).decisao == "excluir" and ft(sid).reason_code == EC_NAO_RECUPERADO))
    por_motivo_ft: dict[str, int] = {}
    excl_ft = 0
    pend_ft = 0
    for sid in buscados_ids:
        d = ft(sid)
        if d is None or d.decisao == "duvida":
            pend_ft += 1
        elif d.decisao == "excluir" and d.reason_code != EC_NAO_RECUPERADO:
            excl_ft += 1
            k = d.reason_code or "(sem motivo)"
            por_motivo_ft[k] = por_motivo_ft.get(k, 0) + 1

    # ---- Incluídos
    incl_bases = sum(1 for sid in ativos_bases
                     if ta(sid) and ta(sid).decisao in INCLUI and ft(sid) and ft(sid).decisao == "incluir")
    incl_outros = sum(1 for sid, m, origem, src in linhas
                      if m is None and sid not in bases_ids and ft(sid) and ft(sid).decisao == "incluir")
    incl_total = sum(1 for sid, m, _o, _s in linhas if m is None and ft(sid) and ft(sid).decisao == "incluir")

    # ---- Fila de duplicatas e vínculos
    ativos_set = {sid for sid, m, _o, _s in linhas if m is None}
    suspeitas = sum(1 for a, b in session.execute(
        select(DedupCandidate.study_a_id, DedupCandidate.study_b_id).where(DedupCandidate.status == "pendente"))
        if a in ativos_set and b in ativos_set)
    links_ativos = session.scalar(select(func.count(DuplicateLink.id)).where(DuplicateLink.desfeito_em.is_(None)))
    mesclados = sum(1 for _sid, m, _o, _s in linhas if m is not None)

    invariantes = [
        _inv("Identificados − duplicatas − outros removidos = triados",
             [("+", total), ("-", duplicatas), ("-", automacao), ("-", outros_removidos)], triados, "triados"),
        _inv("Triados − excluídos na triagem − pendentes = buscados para recuperação",
             [("+", triados), ("-", len(excl_ta)), ("-", pend_ta)], buscados, "buscados"),
        _inv("Buscados − não recuperados = avaliados para elegibilidade",
             [("+", buscados), ("-", nao_rec)], avaliados, "avaliados"),
        _inv("Avaliados − Σ excluídos por motivo − pendentes = incluídos (bases)",
             [("+", avaliados), ("-", sum(por_motivo_ft.values())), ("-", pend_ft)], incl_bases, "incluídos (bases)"),
        _inv("Incluídos (bases) + incluídos (outros métodos) = total incluído",
             [("+", incl_bases), ("+", incl_outros)], incl_total, "total incluído"),
        _inv("Σ excluídos por motivo na triagem = excluídos na triagem",
             [("+", sum(por_motivo_ta.values()))], len(excl_ta), "excluídos na triagem"),
        _inv("Vínculos de duplicata ativos = estudos mesclados",
             [("+", links_ativos or 0)], mesclados, "estudos mesclados"),
    ]

    avisos: list[str] = []
    if pend_ta:
        avisos.append(f"{pend_ta} registros sem decisão na triagem")
    if suspeitas:
        avisos.append(f"{suspeitas} duplicatas suspeitas pendentes")
    if pend_ft:
        avisos.append(f"{pend_ft} relatórios sem decisão final de elegibilidade (texto completo)")
    for run in session.scalars(select(SearchRun).order_by(SearchRun.id)):
        nome = fontes[run.source_id].nome if run.source_id in fontes else "?"
        if run.arquivo_sha256 is None:
            if run.total_informado:
                avisos.append(f"Busca {nome} ({run.executado_em}): total informado {run.total_informado}, "
                              "nenhum arquivo importado ainda")
        elif run.total_informado is not None and run.total_importado != run.total_informado:
            avisos.append(f"Busca {nome} ({run.executado_em}): importados {run.total_importado}, "
                          f"informado pela base {run.total_informado}")
    for inv in invariantes:
        if not inv["ok"]:
            avisos.append(f"Invariante falhou: {inv['nome']} ({inv['detalhe']})")

    final_ok = (all(i["ok"] for i in invariantes) and pend_ta == 0 and pend_ft == 0 and suspeitas == 0
                and total > 0)
    return {
        "identificacao": {"por_base": por_base, "total": total, "duplicatas": duplicatas,
                          "automacao": automacao, "outros_removidos": outros_removidos},
        "triagem": {"triados": triados, "excluidos": len(excl_ta), "pendentes": pend_ta,
                    "por_motivo": por_motivo_ta},
        "elegibilidade": {"buscados": buscados, "nao_recuperados": nao_rec, "avaliados": avaliados,
                          "excluidos": excl_ft, "por_motivo": por_motivo_ft, "pendentes": pend_ft},
        "incluidos": {"bases": incl_bases, "outros_metodos": incl_outros, "total": incl_total},
        "invariantes": invariantes,
        "final_ok": final_ok,
        "avisos": avisos,
    }


# --------------------------------------------------------------------------- CSV PRISMA2020

def gerar_csv(p: dict) -> str:
    idf, tri, ele, inc = p["identificacao"], p["triagem"], p["elegibilidade"], p["incluidos"]
    esp = "; ".join(f"{k}, {v}" for k, v in idf["por_base"].items())
    exc = "; ".join(f"{k}, {v}" for k, v in sorted(ele["por_motivo"].items()) if v) or 0
    linhas = [
        ("NA", "node4", "prevstud", "Grey title box; Previous studies", "Previous studies", "NA", "NA", "NA"),
        ("previous_studies", "node5", "box1", "Studies included in previous version of review",
         "Studies included in previous version of review", "NA", "NA", 0),
        ("previous_reports", "node5", "box1", "Reports of studies included in previous version of review",
         "Reports of studies included in previous version of review", "NA", "NA", 0),
        ("NA", "node6", "newstud", "Yellow title box; Identification of new studies via databases and registers",
         "Identification of new studies via databases and registers", "NA", "NA", "NA"),
        ("database_results", "node7", "box2", "Records identified from: Databases", "Databases", "NA", "NA",
         idf["total"]),
        ("database_specific_results", "node7", "box2", "Records identified from: specific databases",
         "Specific databases", "NA", "NA", esp or 0),
        ("register_results", "node7", "box2", "Records identified from: Registers", "Registers", "NA", "NA", 0),
        ("register_specific_results", "node7", "box2", "Records identified from: specific registers",
         "Specific registers", "NA", "NA", 0),
        ("duplicates", "node8", "box3", "Duplicate records", "Duplicate records", "NA", "NA", idf["duplicatas"]),
        ("excluded_automatic", "node8", "box3", "Records marked as ineligible by automation tools",
         "Records marked as ineligible by automation tools", "NA", "NA", idf["automacao"]),
        ("excluded_other", "node8", "box3", "Records removed for other reasons",
         "Records removed for other reasons", "NA", "NA", idf["outros_removidos"]),
        ("records_screened", "node9", "box4", "Records screened", "Records screened", "NA", "NA", tri["triados"]),
        ("records_excluded", "node10", "box5", "Records excluded", "Records excluded", "NA", "NA",
         tri["excluidos"]),
        ("dbr_sought_reports", "node11", "box6", "Reports sought for retrieval", "Reports sought for retrieval",
         "NA", "NA", ele["buscados"]),
        ("dbr_notretrieved_reports", "node12", "box7", "Reports not retrieved", "Reports not retrieved", "NA",
         "NA", ele["nao_recuperados"]),
        ("dbr_assessed", "node13", "box8", "Reports assessed for eligibility", "Reports assessed for eligibility",
         "NA", "NA", ele["avaliados"]),
        ("dbr_excluded", "node14", "box9", "Reports excluded", "Reports excluded:", "NA", "NA", exc),
        ("NA", "node15", "othstud", "Grey title box; Identification of new studies via other methods",
         "Identification of new studies via other methods", "NA", "NA", "NA"),
        ("website_results", "node16", "box10", "Records identified from: Websites", "Websites", "NA", "NA", 0),
        ("organisation_results", "node16", "box10", "Records identified from: Organisations", "Organisations",
         "NA", "NA", 0),
        ("citations_results", "node16", "box10", "Records identified from: Citation searching",
         "Citation searching", "NA", "NA", 0),
        ("other_sought_reports", "node17", "box11", "Reports sought for retrieval",
         "Reports sought for retrieval", "NA", "NA", 0),
        ("other_notretrieved_reports", "node18", "box12", "Reports not retrieved", "Reports not retrieved",
         "NA", "NA", 0),
        ("other_assessed", "node19", "box13", "Reports assessed for eligibility",
         "Reports assessed for eligibility", "NA", "NA", 0),
        ("other_excluded", "node20", "box14", "Reports excluded", "Reports excluded:", "NA", "NA", 0),
        ("new_studies", "node21", "box15", "New studies included in review", "New studies included in review",
         "NA", "NA", inc["total"]),
        ("new_reports", "node21", "box15", "Reports of new included studies", "Reports of new included studies",
         "NA", "NA", inc["total"]),
        ("total_studies", "node22", "box16", "Total studies included in review", "Total studies included in review",
         "NA", "NA", inc["total"]),
        ("total_reports", "node22", "box16", "Reports of total included studies",
         "Reports of total included studies", "NA", "NA", inc["total"]),
        ("identification", "node23", "identification", "Blue identification box", "Identification", "NA", "NA",
         "NA"),
        ("screening", "node24", "screening", "Blue screening box", "Screening", "NA", "NA", "NA"),
        ("included", "node25", "included", "Blue included box", "Included", "NA", "NA", "NA"),
    ]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["data", "node", "box", "description", "boxtext", "tooltips", "url", "n"])
    w.writerows(linhas)
    return buf.getvalue()


# --------------------------------------------------------------------------- SVG

FONTE = "system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
FS = 13
LH = 18
PAD = 12
CHAR_W = FS * 0.56


def _wrap(linhas: list[str], largura: int) -> list[tuple[str, bool]]:
    """Quebra linhas; retorna (texto, negrito). Linha iniciada por '**' é negrito."""
    max_c = max(10, int((largura - 2 * PAD) / CHAR_W))
    out = []
    for l in linhas:
        bold = l.startswith("**")
        l = l[2:] if bold else l
        indent = len(l) - len(l.lstrip(" "))
        partes = textwrap.wrap(l.strip(), max_c - indent, subsequent_indent="  ") or [""]
        for p in partes:
            out.append((" " * indent + p, bold))
    return out


def _altura(linhas_w) -> int:
    return 2 * PAD + LH * len(linhas_w)


def _caixa(x, y, w, h, linhas_w, fill="#ffffff") -> str:
    s = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="{fill}" stroke="#0a0a0a" stroke-width="1.25"/>']
    ty = y + PAD + FS
    for texto, bold in linhas_w:
        indent = len(texto) - len(texto.lstrip(" "))
        peso = ' font-weight="600"' if bold else ""
        s.append(f'<text x="{x + PAD + indent * CHAR_W:.1f}" y="{ty}"{peso}>{escape(texto.strip())}</text>')
        ty += LH
    return "\n".join(s)


def _seta(x1, y1, x2, y2) -> str:
    return (f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#3a3a3a" stroke-width="1.25" '
            f'marker-end="url(#seta)"/>')


def _barra(x, y, w, h, rotulo) -> str:
    cx, cy = x + w / 2, y + h / 2
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="#2b2b2b"/>'
            f'<text x="{cx}" y="{cy}" fill="#ffffff" font-weight="600" text-anchor="middle" '
            f'dominant-baseline="middle" transform="rotate(-90 {cx} {cy})">{escape(rotulo)}</text>')


def gerar_svg(p: dict) -> str:
    idf, tri, ele, inc = p["identificacao"], p["triagem"], p["elegibilidade"], p["incluidos"]
    W = 880
    MARG = 16
    BAR_X, BAR_W = MARG, 30
    LX, LW = BAR_X + BAR_W + 20, 380
    RX = LX + LW + 50
    RW = W - MARG - RX
    GAP = 34

    def n(v):
        return f"(n = {v})"

    esquerda_ident = ["**Registros identificados em:", f"Bases de dados {n(idf['total'])}"] + [
        f"   {k} {n(v)}" for k, v in idf["por_base"].items()]
    direita_ident = ["**Registros removidos antes da triagem:",
                     f"Registros duplicados {n(idf['duplicatas'])}",
                     f"Marcados como inelegíveis por ferramentas de automação {n(idf['automacao'])}",
                     f"Removidos por outros motivos {n(idf['outros_removidos'])}"]
    motivos_ta = [f"   {k} {n(v)}" for k, v in tri["por_motivo"].items() if v]
    linhas_rows = [
        ("Identificação", esquerda_ident, direita_ident),
        ("Triagem", [f"**Registros triados {n(tri['triados'])}"]
         + ([f"Sem decisão {n(tri['pendentes'])}"] if tri["pendentes"] else []),
         [f"**Registros excluídos {n(tri['excluidos'])}"] + motivos_ta),
        ("Triagem", [f"**Relatórios buscados para recuperação {n(ele['buscados'])}"],
         [f"**Relatórios não recuperados {n(ele['nao_recuperados'])}"]),
        ("Triagem", [f"**Relatórios avaliados para elegibilidade {n(ele['avaliados'])}"]
         + ([f"Sem decisão final {n(ele['pendentes'])}"] if ele["pendentes"] else []),
         [f"**Relatórios excluídos {n(ele['excluidos'])}"]
         + [f"   {k} {n(v)}" for k, v in sorted(ele["por_motivo"].items())]),
        ("Incluídos", [f"**Estudos incluídos na revisão {n(inc['total'])}",
                       f"Relatórios dos estudos incluídos {n(inc['total'])}"]
         + ([f"   Via bases de dados {n(inc['bases'])}", f"   Via outros métodos {n(inc['outros_metodos'])}"]
            if inc["outros_metodos"] else []), None),
    ]

    partes = []
    y = MARG
    # cabeçalho
    cab = _wrap(["**Identificação de estudos via bases de dados"], LW + 50 + RW)
    hcab = _altura(cab)
    partes.append(_caixa(LX, y, RX + RW - LX, hcab, cab, fill="#f6f6f6"))
    y += hcab + 22

    fases: dict[str, list[float]] = {}
    caixas_esq = []
    for fase, esq, dir_ in linhas_rows:
        le = _wrap(esq, LW)
        ld = _wrap(dir_, RW) if dir_ else []
        h = max(_altura(le), _altura(ld) if ld else 0)
        partes.append(_caixa(LX, y, LW, h, le))
        if ld:
            partes.append(_caixa(RX, y, RW, h, ld))
            partes.append(_seta(LX + LW, y + h / 2, RX - 3, y + h / 2))
        caixas_esq.append((y, h))
        f = fases.setdefault(fase, [y, y + h])
        f[1] = y + h
        y += h + GAP
    for (y1, h1), (y2, _h2) in zip(caixas_esq, caixas_esq[1:]):
        partes.append(_seta(LX + LW / 2, y1 + h1, LX + LW / 2, y2 - 3))
    for fase, (y0, y1) in fases.items():
        partes.append(_barra(BAR_X, y0, BAR_W, y1 - y0, fase))

    H = int(y - GAP + MARG)
    if not p.get("final_ok"):
        nota = "Diagrama provisório: " + ("; ".join(p.get("avisos", [])[:3]) or "há pendências")
        nl = textwrap.wrap(nota, int((W - 2 * MARG) / (11 * 0.56)))
        for i, l in enumerate(nl):
            partes.append(f'<text x="{LX}" y="{H + 4 + i * 15}" font-size="11" fill="#6b6b6b">{escape(l)}</text>')
        H += 10 + 15 * len(nl)

    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'font-family="{FONTE}" font-size="{FS}" fill="#0a0a0a">\n'
        f'<title>Diagrama de fluxo PRISMA 2020</title>\n'
        f'<defs><marker id="seta" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
        f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#3a3a3a"/></marker></defs>\n'
        f'<rect width="100%" height="100%" fill="#ffffff"/>\n'
        + "\n".join(partes) + "\n</svg>\n")
