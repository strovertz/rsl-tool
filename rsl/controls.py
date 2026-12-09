"""Artigos de controle: localização nos estudos importados e recall por base (§3.5)."""
from __future__ import annotations

import json

from rapidfuzz import fuzz, process
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import audit
from .models import ProtocolVersion, RawRecord, SearchRun, Source, Study
from .normalize import normalize_doi, normalize_title, number_tokens

LIMIAR_CONTROLE = 90.0


def _controles(session: Session) -> list[dict]:
    pv = session.scalar(select(ProtocolVersion).order_by(ProtocolVersion.numero.desc()))
    return json.loads(pv.conteudo_json).get("controles", []) if pv else []


def localizar(session: Session) -> list[dict]:
    """Para cada controle do protocolo: estudos correspondentes (ativos ou mesclados)."""
    linhas = session.execute(
        select(Study.id, Study.titulo_normalizado, Study.doi_normalizado, Study.merged_into_id, Source.nome)
        .select_from(Study)
        .outerjoin(RawRecord, RawRecord.id == Study.raw_record_id)
        .outerjoin(SearchRun, SearchRun.id == RawRecord.search_run_id)
        .outerjoin(Source, Source.id == SearchRun.source_id)).all()
    merged = {sid: m for sid, _t, _d, m, _f in linhas}

    def canon(sid):
        seen = set()
        while merged.get(sid) is not None and sid not in seen:
            seen.add(sid)
            sid = merged[sid]
        return sid

    titulos = [t or "" for _sid, t, _d, _m, _f in linhas]
    por_doi: dict[str, list[int]] = {}
    for k, (_sid, _t, d, _m, _f) in enumerate(linhas):
        if d:
            por_doi.setdefault(d, []).append(k)

    out = []
    for c in _controles(session):
        idx = set()
        d = normalize_doi(c.get("doi"))
        if d:
            idx.update(por_doi.get(d, []))
        t = normalize_title(c.get("titulo"))
        if t:
            nt = number_tokens(t)
            for _m, _score, k in process.extract(t, titulos, scorer=fuzz.token_sort_ratio,
                                                 score_cutoff=LIMIAR_CONTROLE, limit=None):
                if number_tokens(titulos[k]) == nt:  # "Part I" não é o controle "Part II"
                    idx.add(k)
        ids = sorted({linhas[k][0] for k in idx})
        bases = sorted({linhas[k][4] for k in idx if linhas[k][4]})
        canonicos = sorted({canon(i) for i in ids})
        out.append({
            "codigo": c.get("codigo"),
            "referencia": c.get("referencia"),
            "titulo": c.get("titulo"),
            "encontrado": bool(ids),
            "study_id": canonicos[0] if canonicos else None,
            "study_ids": ids,
            "bases": bases,
        })
    return out


def relatorio(session: Session) -> dict:
    ctrls = localizar(session)
    total = len(ctrls)
    fontes = [s.nome for s in session.scalars(select(Source).where(Source.origem == "bases").order_by(Source.id))]
    recall = {f: {"recuperados": sum(1 for c in ctrls if f in c["bases"]), "total": total} for f in fontes}
    return {
        "controles": [{k: c[k] for k in ("codigo", "referencia", "titulo", "encontrado", "study_id", "bases")}
                      for c in ctrls],
        "recall_por_base": recall,
    }


def marcar(session: Session, usuario: str = "sistema") -> int:
    """Marca is_controle=True nos estudos que correspondem a controles. Retorna quantos mudaram."""
    n = 0
    for c in localizar(session):
        alvo = set(c["study_ids"])
        if c["study_id"]:
            alvo.add(c["study_id"])
        for sid in sorted(alvo):
            s = session.get(Study, sid)
            if s and not s.is_controle:
                s.is_controle = True
                audit.registrar(session, "study", sid, "marcar_controle", {"is_controle": False},
                                {"is_controle": True, "controle": c["codigo"]}, usuario)
                n += 1
    return n
