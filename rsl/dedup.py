"""Deduplicação (especificação §7).

Ordem, aplicada a cada importação aos estudos novos (em ordem de id) contra todos os
estudos ativos e contra os novos anteriores:

1. DOI normalizado igual                                     -> mescla automática
2. Título normalizado igual e anos presentes com |Δ| <= 1     -> mescla automática
   (ano ausente em um dos dois                               -> fila de suspeitas)
3. token_sort_ratio >= 95 + mesmo sobrenome do 1º autor + anos a ±1 + mesmos
   numerais no título (Part I × Part II)                     -> mescla automática
4. 85 <= similaridade < 95, ou >= 95 sem as salvaguardas     -> fila de suspeitas

Nunca recria um par já decidido (mesclado/distinto) nem um par já na fila.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as _np
from rapidfuzz import fuzz, process
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import audit
from .models import DedupCandidate, Decision, DuplicateLink, Study, agora
from .normalize import first_author_surname, number_tokens

LIMIAR_AUTO = 95.0
LIMIAR_SUSPEITA = 85.0
MIN_TITULO_AUTO = 20  # títulos muito curtos ("Editorial", "Preface") nunca são mesclados só pelo título


@dataclass
class ResultadoDedup:
    automaticas: int = 0
    suspeitas: int = 0


def _peso(s: Study) -> int:
    p = 0
    for campo in ("titulo", "autores", "ano", "venue", "palavras_chave", "tipo"):
        if getattr(s, campo) not in (None, ""):
            p += 1
    if s.resumo:
        p += 3
    if s.doi_normalizado:
        p += 3
    return p


def escolher_mantido(session: Session, a: Study, b: Study,
                     com_decisao: set[int] | None = None) -> tuple[Study, Study]:
    """Retorna (mantido, removido). Estudo já com decisão (não anulada) tem prioridade,
    para não órfãos de triagem; depois, o mais completo (resumo e DOI pesam mais);
    empate -> menor id (o mais antigo)."""
    if com_decisao is None:
        com_decisao = set(session.scalars(
            select(Decision.study_id).where(Decision.study_id.in_([a.id, b.id]), Decision.anulada_em.is_(None))))
    if (a.id in com_decisao) != (b.id in com_decisao):
        return (a, b) if a.id in com_decisao else (b, a)
    pa, pb = _peso(a), _peso(b)
    if pa != pb:
        return (a, b) if pa > pb else (b, a)
    return (a, b) if a.id < b.id else (b, a)


def snapshot(s: Study) -> dict:
    return {"id": s.id, "titulo": s.titulo, "doi": s.doi, "ano": s.ano, "merged_into_id": s.merged_into_id}


def mesclar(session: Session, mantido: Study, removido: Study, metodo: str, score: float | None,
            usuario: str, tem_filhos: set[int] | None = None,
            em_fila: set[int] | None = None) -> DuplicateLink:
    """Mescla ``removido`` em ``mantido``; reaponta estudos já mesclados no removido."""
    antes = {"mantido": snapshot(mantido), "removido": snapshot(removido)}
    removido.merged_into_id = mantido.id
    link = DuplicateLink(study_id_mantido=mantido.id, study_id_removido=removido.id, metodo=metodo,
                         score=score, decidido_em=agora())
    session.add(link)
    if tem_filhos is None or removido.id in tem_filhos:
        session.execute(update(Study).where(Study.merged_into_id == removido.id)
                        .values(merged_into_id=mantido.id).execution_options(synchronize_session="fetch"))
        session.execute(update(DuplicateLink).where(DuplicateLink.study_id_mantido == removido.id,
                                                    DuplicateLink.desfeito_em.is_(None))
                        .values(study_id_mantido=mantido.id).execution_options(synchronize_session="fetch"))
    if tem_filhos is not None:
        tem_filhos.add(mantido.id)
        tem_filhos.discard(removido.id)
    # suspeitas pendentes que envolviam o removido passam a apontar para o mantido
    pend = []
    if em_fila is None or removido.id in em_fila:
        pend = session.scalars(select(DedupCandidate).where(
            DedupCandidate.status == "pendente",
            (DedupCandidate.study_a_id == removido.id) | (DedupCandidate.study_b_id == removido.id))).all()
    for c in pend:
        outro = c.study_b_id if c.study_a_id == removido.id else c.study_a_id
        if outro == mantido.id:
            c.status, c.decidido_em = "mesclado", agora()
            continue
        existe = session.scalar(select(DedupCandidate.id).where(
            ((DedupCandidate.study_a_id == mantido.id) & (DedupCandidate.study_b_id == outro))
            | ((DedupCandidate.study_a_id == outro) & (DedupCandidate.study_b_id == mantido.id))))
        if existe is None:
            if c.study_a_id == removido.id:
                c.study_a_id = mantido.id
            else:
                c.study_b_id = mantido.id
            if em_fila is not None:
                em_fila.add(mantido.id)
    audit.registrar(session, "study", removido.id, f"mesclar_{metodo}", antes,
                    {"mantido_id": mantido.id, "removido_id": removido.id, "metodo": metodo, "score": score},
                    usuario)
    return link


def _ordenado(t: str) -> str:
    return " ".join(sorted(t.split()))


def deduplicar(session: Session, novos_ids: list[int], usuario: str = "sistema") -> ResultadoDedup:
    res = ResultadoDedup()
    if not novos_ids:
        return res
    session.flush()
    novos_set = set(novos_ids)
    ativos: list[Study] = list(session.scalars(
        select(Study).where(Study.merged_into_id.is_(None)).order_by(Study.id)))
    por_id = {s.id: s for s in ativos}
    novos = sorted((por_id[i] for i in novos_ids if i in por_id), key=lambda s: s.id)
    if not novos:
        return res

    canon: dict[int, int] = {}

    def c(i: int) -> int:
        while i in canon:
            i = canon[i]
        return i

    pares: set[frozenset] = set()
    for a, b in session.execute(select(DedupCandidate.study_a_id, DedupCandidate.study_b_id)):
        pares.add(frozenset((a, b)))
    distintos: set[frozenset] = set(
        frozenset((a, b)) for a, b in session.execute(
            select(DedupCandidate.study_a_id, DedupCandidate.study_b_id)
            .where(DedupCandidate.status == "distinto")))
    tem_filhos = set(session.scalars(select(DuplicateLink.study_id_mantido)
                                     .where(DuplicateLink.desfeito_em.is_(None))))
    com_decisao = set(session.scalars(select(Decision.study_id).where(Decision.anulada_em.is_(None))))
    em_fila: set[int] = set()
    for a, b in session.execute(select(DedupCandidate.study_a_id, DedupCandidate.study_b_id)
                                .where(DedupCandidate.status == "pendente")):
        em_fila.update((a, b))

    sobrenome = {s.id: first_author_surname(s.autores) for s in ativos}
    numerais = {}

    def nums(s: Study):
        if s.id not in numerais:
            numerais[s.id] = number_tokens(s.titulo_normalizado or "")
        return numerais[s.id]

    # índices: existentes ativos + novos já processados (os novos entram ao serem processados)
    idx_doi: dict[str, list[int]] = {}
    idx_tit: dict[str, list[int]] = {}

    def indexar(s: Study):
        if s.doi_normalizado:
            idx_doi.setdefault(s.doi_normalizado, []).append(s.id)
        if s.titulo_normalizado:
            idx_tit.setdefault(s.titulo_normalizado, []).append(s.id)

    for s in ativos:
        if s.id not in novos_set:
            indexar(s)

    # similaridade em bloco (cdist em pedaços): novos × (existentes + novos)
    pool = [s for s in ativos if s.titulo_normalizado]
    pool_pos = {s.id: k for k, s in enumerate(pool)}
    pool_txt = [_ordenado(s.titulo_normalizado) for s in pool]
    consultas = [s for s in novos if s.titulo_normalizado]
    similares: dict[int, list[tuple[int, float]]] = {}
    BLOCO = 512
    for ini in range(0, len(consultas), BLOCO):
        bloco = consultas[ini:ini + BLOCO]
        m = process.cdist([pool_txt[pool_pos[s.id]] for s in bloco], pool_txt, scorer=fuzz.ratio,
                          score_cutoff=LIMIAR_SUSPEITA, dtype=_np.float32, workers=-1)
        linhas, colunas = m.nonzero()
        for li, co in zip(linhas.tolist(), colunas.tolist()):
            s, o = bloco[li], pool[co]
            if o.id == s.id or (o.id in novos_set and o.id > s.id):
                continue
            similares.setdefault(s.id, []).append((o.id, float(m[li, co])))

    def suspeita(a_id: int, b_id: int, score: float, motivo: str):
        a_id, b_id = c(a_id), c(b_id)
        if a_id == b_id:
            return
        k = frozenset((a_id, b_id))
        if k in pares:
            return
        pares.add(k)
        a_id, b_id = sorted((a_id, b_id))
        session.add(DedupCandidate(study_a_id=a_id, study_b_id=b_id, score=round(score, 1),
                                   motivo=motivo, status="pendente", criado_em=agora()))
        em_fila.update((a_id, b_id))
        res.suspeitas += 1

    def fundir(n: Study, o: Study, metodo: str, score: float) -> bool:
        a, b = por_id[c(n.id)], por_id[c(o.id)]
        if a.id == b.id or frozenset((a.id, b.id)) in distintos:
            return False
        mantido, removido = escolher_mantido(session, a, b, com_decisao)
        mesclar(session, mantido, removido, metodo, score, usuario, tem_filhos, em_fila)
        canon[removido.id] = mantido.id
        pares.add(frozenset((a.id, b.id)))
        res.automaticas += 1
        return True

    def anos_proximos(a: Study, b: Study) -> bool | None:
        if a.ano is None or b.ano is None:
            return None
        return abs(a.ano - b.ano) <= 1

    for n in novos:
        if c(n.id) != n.id:
            continue
        feito = False
        # 1. DOI
        if n.doi_normalizado:
            for oid in idx_doi.get(n.doi_normalizado, []):
                if c(oid) != n.id and fundir(n, por_id[c(oid)], "doi", 100.0):
                    feito = True
                    break
        # 2. título normalizado igual
        if not feito and n.titulo_normalizado:
            for oid in idx_tit.get(n.titulo_normalizado, []):
                o = por_id[c(oid)]
                if o.id == c(n.id):
                    continue
                prox = anos_proximos(n, o)
                if prox is True and len(n.titulo_normalizado) >= MIN_TITULO_AUTO:
                    if fundir(n, o, "titulo", 100.0):
                        feito = True
                        break
                elif prox is None:
                    suspeita(n.id, o.id, 100.0, "Título idêntico; ano ausente em um dos registros")
                elif prox is True:
                    suspeita(n.id, o.id, 100.0, "Título idêntico, porém muito curto para mescla automática")
                # anos distantes: tratado pela etapa 3 (vira suspeita)
        # 3/4. similaridade
        if not feito:
            cands = sorted(similares.get(n.id, []), key=lambda t: (-t[1], t[0]))
            for oid, score in cands:
                o = por_id[c(oid)]
                if o.id == c(n.id):
                    continue
                if feito:
                    suspeita(n.id, o.id, score,
                             f"Similaridade de título {score:.1f}; o registro novo já foi mesclado com outro estudo")
                    continue
                if score < LIMIAR_AUTO:
                    suspeita(n.id, o.id, score, f"Similaridade de título {score:.1f} (entre 85 e 95)")
                    continue
                motivos = []
                sn, so = sobrenome.get(n.id), sobrenome.get(oid)
                if not sn or not so or sn != so:
                    motivos.append("primeiro autor difere ou ausente")
                prox = anos_proximos(n, por_id[oid])
                if prox is None:
                    motivos.append("ano ausente")
                elif not prox:
                    motivos.append("anos distantes")
                if nums(n) != nums(por_id[oid]):
                    motivos.append("numerais diferentes no título (ex.: Part I × Part II)")
                if len(n.titulo_normalizado) < MIN_TITULO_AUTO:
                    motivos.append("título muito curto")
                if not motivos and fundir(n, o, "similaridade", score):
                    feito = True
                    continue
                suspeita(n.id, o.id, score,
                         f"Similaridade {score:.1f} ≥ 95, mas: " + "; ".join(motivos or ["par já decidido como distinto"]))
        indexar(n)
    session.flush()
    return res


def desfazer_link(session: Session, link: DuplicateLink, usuario: str) -> None:
    removido = session.get(Study, link.study_id_removido)
    antes = {"link_id": link.id, "removido": snapshot(removido)}
    link.desfeito_em = agora()
    removido.merged_into_id = None
    for cand in session.scalars(select(DedupCandidate).where(
            ((DedupCandidate.study_a_id == link.study_id_mantido) & (DedupCandidate.study_b_id == link.study_id_removido))
            | ((DedupCandidate.study_a_id == link.study_id_removido) & (DedupCandidate.study_b_id == link.study_id_mantido)))):
        cand.status, cand.decidido_em = "distinto", agora()
    audit.registrar(session, "duplicate_link", link.id, "desfazer_mesclagem", antes,
                    {"desfeito_em": link.desfeito_em, "removido": snapshot(removido)}, usuario)
