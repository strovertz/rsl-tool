"""API HTTP (CONTRATO §5) e servidor dos arquivos estáticos do frontend."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import audit, controls, dedup, prisma
from .db import db_path, ensure_dirs, inicializar, make_engine, make_session_factory
from .importers import ErroImportacao, importar_bytes
from .models import (AuditLog, Base, DedupCandidate, Decision, DuplicateLink, ProtocolVersion, RawRecord,
                     Review, SearchRun, SearchString, Source, Study, agora)
from .normalize import first_author_surname, normalize_doi, normalize_title

WEB_DIR = Path(__file__).resolve().parent / "web"
FASES = ("TA", "FT")
DECISOES = ("incluir", "excluir", "duvida")


# --------------------------------------------------------------------------- corpos

class ProtocoloIn(BaseModel):
    conteudo: dict
    justificativa: Optional[str] = None


class FonteIn(BaseModel):
    nome: str
    origem: str = "bases"


class StringIn(BaseModel):
    fonte_id: int
    versao: str
    string: str
    executado_em: Optional[str] = None
    resultados: Optional[int] = None
    observacao: Optional[str] = None


class BuscaIn(BaseModel):
    fonte_id: int
    string: str = ""
    executado_em: Optional[str] = None
    total_informado: Optional[int] = None
    filtros: Optional[str] = None


class MesclarIn(BaseModel):
    manter_id: int


class NotaIn(BaseModel):
    nota: Optional[str] = None


class ControleIn(BaseModel):
    is_controle: bool


class DecisaoIn(BaseModel):
    study_id: int
    fase: str = "TA"
    decisao: str
    motivo: Optional[str] = None
    nota: Optional[str] = None


class DesfazerIn(BaseModel):
    fase: str = "TA"


# --------------------------------------------------------------------------- utilidades

def iso(v: Any):
    return v.isoformat() if isinstance(v, datetime) else v


def erro(status: int, msg: str):
    raise HTTPException(status_code=status, detail=msg)


def review_de(s: Session) -> Review:
    return s.scalar(select(Review).order_by(Review.id))


def protocolo_vigente(s: Session) -> ProtocolVersion:
    return s.scalar(select(ProtocolVersion).order_by(ProtocolVersion.numero.desc()))


def protocolo_dict(pv: ProtocolVersion) -> dict:
    return {"id": pv.id, "numero": pv.numero, "conteudo": json.loads(pv.conteudo_json),
            "justificativa": pv.justificativa, "criado_em": iso(pv.criado_em)}


def estudo_dict(st: Study) -> dict:
    return {"id": st.id, "titulo": st.titulo, "autores": st.autores, "ano": st.ano, "venue": st.venue,
            "doi": st.doi, "resumo": st.resumo, "palavras_chave": st.palavras_chave, "tipo": st.tipo,
            "is_controle": bool(st.is_controle), "nota": st.nota, "origem": st.origem,
            "primeiro_autor": st.primeiro_autor}


def fontes_do_estudo(s: Session, st: Study) -> list[str]:
    """Bases de origem do estudo canônico = as suas + as dos estudos mesclados nele."""
    ids = [st.id] + list(s.scalars(select(Study.id).where(Study.merged_into_id == st.id)))
    nomes = s.scalars(
        select(Source.nome).select_from(Study)
        .join(RawRecord, RawRecord.id == Study.raw_record_id)
        .join(SearchRun, SearchRun.id == RawRecord.search_run_id)
        .join(Source, Source.id == SearchRun.source_id)
        .where(Study.id.in_(ids))).all()
    return sorted(set(nomes))


def decisao_dict(d: Decision | None, numeros: dict[int, int] | None = None) -> dict | None:
    if d is None:
        return None
    out = {"id": d.id, "fase": d.fase, "decisao": d.decisao, "motivo": d.reason_code, "nota": d.nota,
           "revisor": d.revisor, "decidido_em": iso(d.decidido_em), "anulada_em": iso(d.anulada_em)}
    if numeros is not None:
        out["protocolo_numero"] = numeros.get(d.protocol_version_id)
    return out


def busca_dict(s: Session, r: SearchRun) -> dict:
    fonte = s.get(Source, r.source_id)
    pv = s.get(ProtocolVersion, r.protocol_version_id) if r.protocol_version_id else None
    div = (r.total_importado is not None and r.total_informado is not None
           and r.total_importado != r.total_informado)
    return {"id": r.id, "fonte_id": r.source_id, "fonte": fonte.nome if fonte else None, "string": r.string,
            "executado_em": r.executado_em, "total_informado": r.total_informado, "filtros": r.filtros,
            "arquivo_nome": r.arquivo_nome, "arquivo_sha256": r.arquivo_sha256, "formato": r.formato,
            "total_importado": r.total_importado, "divergencia": div,
            "protocolo_numero": pv.numero if pv else None, "criado_em": iso(r.criado_em)}


def string_dict(s: Session, x: SearchString) -> dict:
    fonte = s.get(Source, x.source_id)
    return {"id": x.id, "fonte_id": x.source_id, "fonte": fonte.nome if fonte else None, "versao": x.versao,
            "string": x.string, "executado_em": x.executado_em, "resultados": x.resultados,
            "observacao": x.observacao, "criado_em": iso(x.criado_em)}


def vigente(s: Session, study_id: int, fase: str, revisor: str) -> Decision | None:
    return s.scalar(select(Decision).where(Decision.study_id == study_id, Decision.fase == fase,
                                           Decision.revisor == revisor, Decision.anulada_em.is_(None))
                    .order_by(Decision.id.desc()))


def ext_de(nome: str) -> str:
    e = Path(nome or "").suffix.lower().lstrip(".")
    return e if e and e.isalnum() and len(e) <= 8 else "dat"


# --------------------------------------------------------------------------- backup

def snapshot_sqlite(origem: Path, destino: Path) -> None:
    """Cópia consistente do banco (API de backup do SQLite, inclui o WAL)."""
    src = sqlite3.connect(str(origem))
    dst = sqlite3.connect(str(destino))
    try:
        with dst:
            src.backup(dst)
    finally:
        dst.close()
        src.close()


def gerar_backup(data_dir: Path) -> bytes:
    data_dir = Path(data_dir)
    buf = io.BytesIO()
    with tempfile.TemporaryDirectory() as tmp:
        snap = Path(tmp) / "rsl.db"
        snapshot_sqlite(db_path(data_dir), snap)
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(snap, "rsl.db")
            for sub in ("imports", "pdfs"):
                pasta = data_dir / sub
                z.writestr(f"{sub}/", "")
                if pasta.is_dir():
                    for f in sorted(pasta.rglob("*")):
                        if f.is_file():
                            z.write(f, f"{sub}/{f.relative_to(pasta).as_posix()}")
            z.writestr("manifesto.json", json.dumps(
                {"ferramenta": "rsl-tool", "criado_em": agora().isoformat(), "conteudo": ["rsl.db", "imports/", "pdfs/"]},
                ensure_ascii=False, indent=2))
    return buf.getvalue()


# --------------------------------------------------------------------------- app

def create_app(data_dir: Path | str = Path("data")) -> FastAPI:
    data_dir = Path(data_dir).resolve()
    ensure_dirs(data_dir)
    if not db_path(data_dir).exists():
        inicializar(data_dir)
    engine = make_engine(data_dir)
    Base.metadata.create_all(engine)
    with make_session_factory(engine)() as s0:
        if s0.scalar(select(Review.id)) is None:
            engine.dispose()
            inicializar(data_dir)
            engine = make_engine(data_dir)
    SessionLocal = make_session_factory(engine)

    app = FastAPI(title="rsl-tool", version="0.1.0")
    app.state.data_dir = data_dir
    app.state.engine = engine
    app.state.SessionLocal = SessionLocal

    @app.exception_handler(RequestValidationError)
    async def _validacao(_req: Request, exc: RequestValidationError):
        partes = []
        for e in exc.errors():
            loc = ".".join(str(x) for x in e.get("loc", []) if x not in ("body", "query", "path"))
            partes.append(f"{loc or 'corpo'}: {e.get('msg')}")
        return JSONResponse(status_code=422, content={"detail": "Dados inválidos — " + "; ".join(partes)})

    def get_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    def usuario_dep(x_revisor: Optional[str] = Header(default=None), s: Session = Depends(get_db)) -> str:
        if x_revisor and x_revisor.strip():
            return x_revisor.strip()
        return review_de(s).revisor_principal

    # ------------------------------------------------------------------ status
    @app.get("/api/status")
    def status(s: Session = Depends(get_db)):
        rv = review_de(s)
        pv = protocolo_vigente(s)
        ativos = list(s.scalars(select(Study.id).where(Study.merged_into_id.is_(None))))
        vig = prisma.decisoes_vigentes(s, "TA")
        cont = {"incluir": 0, "excluir": 0, "duvida": 0}
        pend = 0
        for sid in ativos:
            d = vig.get((sid, "TA"))
            if d is None:
                pend += 1
            else:
                cont[d.decisao] = cont.get(d.decisao, 0) + 1
        ativos_set = set(ativos)
        suspeitas = sum(1 for a, b in s.execute(
            select(DedupCandidate.study_a_id, DedupCandidate.study_b_id).where(DedupCandidate.status == "pendente"))
            if a in ativos_set and b in ativos_set)
        return {
            "review": {"titulo": rv.titulo, "revisor_principal": rv.revisor_principal},
            "protocolo": {"numero": pv.numero, "criado_em": iso(pv.criado_em)},
            "contagens": {
                "identificados": s.scalar(select(func.count(Study.id))),
                "duplicatas": s.scalar(select(func.count(Study.id)).where(Study.merged_into_id.is_not(None))),
                "ativos": len(ativos), "pendentes_ta": pend, "incluidos_ta": cont["incluir"],
                "excluidos_ta": cont["excluir"], "duvidas_ta": cont["duvida"], "suspeitas_pendentes": suspeitas,
            },
        }

    # ------------------------------------------------------------------ protocolo
    @app.get("/api/protocolo")
    def protocolo(s: Session = Depends(get_db)):
        return protocolo_dict(protocolo_vigente(s))

    @app.get("/api/protocolo/versoes")
    def protocolo_versoes(s: Session = Depends(get_db)):
        return [{"id": p.id, "numero": p.numero, "justificativa": p.justificativa, "criado_em": iso(p.criado_em)}
                for p in s.scalars(select(ProtocolVersion).order_by(ProtocolVersion.numero.desc()))]

    @app.get("/api/protocolo/versoes/{numero}")
    def protocolo_versao(numero: int, s: Session = Depends(get_db)):
        pv = s.scalar(select(ProtocolVersion).where(ProtocolVersion.numero == numero))
        if not pv:
            erro(404, f"Versão {numero} do protocolo não encontrada.")
        return protocolo_dict(pv)

    @app.post("/api/protocolo")
    def protocolo_novo(body: ProtocoloIn, s: Session = Depends(get_db), usuario: str = Depends(usuario_dep)):
        if not (body.justificativa or "").strip():
            erro(422, "A justificativa é obrigatória para criar uma nova versão do protocolo.")
        ce = body.conteudo.get("criterios_exclusao", [])
        if not isinstance(ce, list) or any(not isinstance(c, dict) or not c.get("codigo") for c in ce):
            erro(422, "criterios_exclusao deve ser uma lista de objetos com 'codigo'.")
        codigos = [c["codigo"] for c in ce]
        if len(codigos) != len(set(codigos)):
            erro(422, "Há códigos de critério de exclusão repetidos.")
        atual = protocolo_vigente(s)
        rv = review_de(s)
        pv = ProtocolVersion(review_id=rv.id, numero=atual.numero + 1,
                             conteudo_json=json.dumps(body.conteudo, ensure_ascii=False),
                             justificativa=body.justificativa.strip())
        s.add(pv)
        s.flush()
        audit.registrar(s, "protocol_version", pv.id, "nova_versao", {"numero": atual.numero},
                        {"numero": pv.numero, "justificativa": pv.justificativa}, usuario)
        s.commit()
        return protocolo_dict(pv)

    # ------------------------------------------------------------------ fontes e strings
    @app.get("/api/fontes")
    def fontes(s: Session = Depends(get_db)):
        return [{"id": f.id, "nome": f.nome, "origem": f.origem} for f in s.scalars(select(Source).order_by(Source.id))]

    @app.post("/api/fontes")
    def fonte_nova(body: FonteIn, s: Session = Depends(get_db), usuario: str = Depends(usuario_dep)):
        nome = body.nome.strip()
        if not nome:
            erro(422, "O nome da fonte é obrigatório.")
        if body.origem not in ("bases", "outros"):
            erro(422, "origem deve ser 'bases' ou 'outros'.")
        if s.scalar(select(Source.id).where(Source.nome == nome)):
            erro(409, f"A fonte '{nome}' já existe.")
        f = Source(nome=nome, origem=body.origem)
        s.add(f)
        s.flush()
        audit.registrar(s, "source", f.id, "criar", None, {"nome": nome, "origem": f.origem}, usuario)
        s.commit()
        return {"id": f.id, "nome": f.nome, "origem": f.origem}

    @app.get("/api/strings")
    def strings(fonte_id: Optional[int] = None, s: Session = Depends(get_db)):
        q = select(SearchString).order_by(SearchString.source_id, SearchString.id)
        if fonte_id is not None:
            q = q.where(SearchString.source_id == fonte_id)
        return [string_dict(s, x) for x in s.scalars(q)]

    @app.post("/api/strings")
    def string_nova(body: StringIn, s: Session = Depends(get_db), usuario: str = Depends(usuario_dep)):
        if not s.get(Source, body.fonte_id):
            erro(404, "Fonte não encontrada.")
        if not body.string.strip() or not body.versao.strip():
            erro(422, "Versão e string são obrigatórias.")
        x = SearchString(source_id=body.fonte_id, versao=body.versao.strip(), string=body.string,
                         executado_em=body.executado_em, resultados=body.resultados, observacao=body.observacao)
        s.add(x)
        s.flush()
        audit.registrar(s, "search_string", x.id, "criar", None, string_dict(s, x), usuario)
        s.commit()
        return string_dict(s, x)

    # ------------------------------------------------------------------ buscas e importação
    @app.get("/api/buscas")
    def buscas(s: Session = Depends(get_db)):
        return [busca_dict(s, r) for r in s.scalars(select(SearchRun).order_by(SearchRun.id))]

    @app.post("/api/buscas")
    def busca_nova(body: BuscaIn, s: Session = Depends(get_db), usuario: str = Depends(usuario_dep)):
        if not s.get(Source, body.fonte_id):
            erro(404, "Fonte não encontrada.")
        if body.total_informado is not None and body.total_informado < 0:
            erro(422, "total_informado não pode ser negativo.")
        r = SearchRun(source_id=body.fonte_id, string=body.string, executado_em=body.executado_em,
                      total_informado=body.total_informado, filtros=body.filtros,
                      protocol_version_id=protocolo_vigente(s).id)
        s.add(r)
        s.flush()
        audit.registrar(s, "search_run", r.id, "criar", None, busca_dict(s, r), usuario)
        s.commit()
        return busca_dict(s, r)

    @app.post("/api/buscas/{run_id}/importar")
    def importar(run_id: int, arquivo: UploadFile = File(...), s: Session = Depends(get_db),
                 usuario: str = Depends(usuario_dep)):
        run = s.get(SearchRun, run_id)
        if not run:
            erro(404, "Execução de busca não encontrada.")
        if run.arquivo_sha256:
            erro(409, f"Esta busca já tem um arquivo importado ({run.arquivo_nome}).")
        data = arquivo.file.read()
        if not data:
            erro(422, "Arquivo vazio.")
        sha = hashlib.sha256(data).hexdigest()
        outra = s.scalar(select(SearchRun).where(SearchRun.arquivo_sha256 == sha))
        if outra:
            erro(409, f"Este arquivo já foi importado (busca #{outra.id}, SHA-256 {sha[:12]}…).")
        try:
            res = importar_bytes(arquivo.filename or "", data)
        except ErroImportacao as e:
            erro(422, f"Não foi possível ler o arquivo: {e}")
        except Exception as e:  # noqa: BLE001
            erro(422, f"Não foi possível ler o arquivo ({type(e).__name__}): {e}")
        if not res.registros:
            erro(422, "Nenhum registro encontrado no arquivo.")
        fonte = s.get(Source, run.source_id)
        destino = data_dir / "imports" / f"{sha}.{ext_de(arquivo.filename)}"
        destino.write_bytes(data)

        raws = [RawRecord(search_run_id=run.id,
                          campos_brutos_json=json.dumps(r.bruto, ensure_ascii=False, default=str))
                for r in res.registros]
        s.add_all(raws)
        s.flush()
        estudos = []
        for raw, r in zip(raws, res.registros):
            estudos.append(Study(
                titulo=r.titulo, titulo_normalizado=normalize_title(r.titulo), autores=r.autores,
                primeiro_autor=first_author_surname(r.autores), ano=r.ano, venue=r.venue, doi=r.doi,
                doi_normalizado=normalize_doi(r.doi), resumo=r.resumo, palavras_chave=r.palavras_chave,
                tipo=r.tipo, origem=fonte.origem, raw_record_id=raw.id))
        s.add_all(estudos)
        s.flush()
        rd = dedup.deduplicar(s, [e.id for e in estudos], usuario)
        n_ctrl = controls.marcar(s, usuario)

        antes = busca_dict(s, run)
        run.arquivo_nome = arquivo.filename
        run.arquivo_sha256 = sha
        run.formato = res.formato
        run.total_importado = len(estudos)
        run.protocol_version_id = protocolo_vigente(s).id
        avisos = list(res.avisos)
        div = run.total_informado is not None and run.total_informado != len(estudos)
        if div:
            avisos.append(f"Divergência: {len(estudos)} registros importados, mas a base informou "
                          f"{run.total_informado}.")
        audit.registrar(s, "search_run", run.id, "importar", antes,
                        {**busca_dict(s, run), "duplicatas_automaticas": rd.automaticas,
                         "suspeitas": rd.suspeitas, "controles_marcados": n_ctrl}, usuario)
        s.commit()
        return {"importados": len(estudos), "total_informado": run.total_informado, "divergencia": div,
                "duplicatas_automaticas": rd.automaticas, "suspeitas": rd.suspeitas,
                "controles_marcados": n_ctrl, "avisos": avisos}

    # ------------------------------------------------------------------ duplicatas
    @app.get("/api/duplicatas/fila")
    def dup_fila(s: Session = Depends(get_db)):
        out = []
        for c in s.scalars(select(DedupCandidate).where(DedupCandidate.status == "pendente")
                           .order_by(DedupCandidate.score.desc(), DedupCandidate.id)):
            a, b = s.get(Study, c.study_a_id), s.get(Study, c.study_b_id)
            if a.merged_into_id is not None or b.merged_into_id is not None:
                continue
            out.append({"id": c.id, "score": c.score, "motivo": c.motivo,
                        "a": {**estudo_dict(a), "fontes": fontes_do_estudo(s, a)},
                        "b": {**estudo_dict(b), "fontes": fontes_do_estudo(s, b)}})
        return out

    def _cand_pendente(s: Session, cid: int) -> DedupCandidate:
        c = s.get(DedupCandidate, cid)
        if not c:
            erro(404, "Par suspeito não encontrado.")
        if c.status != "pendente":
            erro(409, f"Este par já foi decidido ({c.status}).")
        return c

    @app.post("/api/duplicatas/{cid}/mesclar")
    def dup_mesclar(cid: int, body: MesclarIn, s: Session = Depends(get_db), usuario: str = Depends(usuario_dep)):
        c = _cand_pendente(s, cid)
        if body.manter_id not in (c.study_a_id, c.study_b_id):
            erro(422, "manter_id deve ser um dos dois estudos do par.")
        mantido = s.get(Study, body.manter_id)
        removido = s.get(Study, c.study_b_id if body.manter_id == c.study_a_id else c.study_a_id)
        if mantido.merged_into_id is not None or removido.merged_into_id is not None:
            erro(409, "Um dos estudos já foi mesclado em outro registro.")
        dedup.mesclar(s, mantido, removido, "manual", c.score, usuario)
        c.status, c.decidido_em = "mesclado", agora()
        audit.registrar(s, "dedup_candidate", c.id, "mesclar", {"status": "pendente"},
                        {"status": "mesclado", "manter_id": mantido.id, "removido_id": removido.id}, usuario)
        s.commit()
        return {"ok": True}

    @app.post("/api/duplicatas/{cid}/distintos")
    def dup_distintos(cid: int, s: Session = Depends(get_db), usuario: str = Depends(usuario_dep)):
        c = _cand_pendente(s, cid)
        c.status, c.decidido_em = "distinto", agora()
        audit.registrar(s, "dedup_candidate", c.id, "distintos", {"status": "pendente"}, {"status": "distinto"},
                        usuario)
        s.commit()
        return {"ok": True}

    @app.get("/api/duplicatas/links")
    def dup_links(s: Session = Depends(get_db)):
        out = []
        for l in s.scalars(select(DuplicateLink).order_by(DuplicateLink.id.desc())):
            m, r = s.get(Study, l.study_id_mantido), s.get(Study, l.study_id_removido)
            out.append({"id": l.id, "metodo": l.metodo, "score": l.score, "decidido_em": iso(l.decidido_em),
                        "desfeito_em": iso(l.desfeito_em), "mantido": {"id": m.id, "titulo": m.titulo},
                        "removido": {"id": r.id, "titulo": r.titulo}})
        return out

    @app.post("/api/duplicatas/links/{lid}/desfazer")
    def dup_desfazer(lid: int, s: Session = Depends(get_db), usuario: str = Depends(usuario_dep)):
        l = s.get(DuplicateLink, lid)
        if not l:
            erro(404, "Vínculo de duplicata não encontrado.")
        if l.desfeito_em is not None:
            erro(409, "Esta mesclagem já foi desfeita.")
        dedup.desfazer_link(s, l, usuario)
        s.commit()
        return {"ok": True}

    # ------------------------------------------------------------------ triagem e estudos
    @app.get("/api/triagem/fila")
    def triagem_fila(fase: str = Query("TA"), s: Session = Depends(get_db)):
        if fase not in FASES:
            erro(422, "fase deve ser TA ou FT.")
        vig = prisma.decisoes_vigentes(s)
        out = []
        for sid, titulo, ano in s.execute(select(Study.id, Study.titulo, Study.ano)
                                          .where(Study.merged_into_id.is_(None)).order_by(Study.id)):
            if fase == "FT":
                ta = vig.get((sid, "TA"))
                if not ta or ta.decisao not in prisma.INCLUI:
                    continue
            d = vig.get((sid, fase))
            out.append({"id": sid, "titulo": titulo, "ano": ano, "decisao": d.decisao if d else None,
                        "motivo": d.reason_code if d else None})
        return out

    def _estudo(s: Session, sid: int) -> Study:
        st = s.get(Study, sid)
        if not st:
            erro(404, "Estudo não encontrado.")
        return st

    @app.get("/api/estudos/{sid}")
    def estudo(sid: int, s: Session = Depends(get_db)):
        st = _estudo(s, sid)
        rv = review_de(s)
        numeros = {p.id: p.numero for p in s.scalars(select(ProtocolVersion))}
        hist = list(s.scalars(select(Decision).where(Decision.study_id == sid).order_by(Decision.id)))
        mesclados = list(s.scalars(select(Study).where(Study.merged_into_id == sid).order_by(Study.id)))
        return {
            **estudo_dict(st),
            "merged_into_id": st.merged_into_id,
            "fontes": fontes_do_estudo(s, st),
            "decisoes": {f: decisao_dict(vigente(s, sid, f, rv.revisor_principal)) for f in FASES},
            "historico": [decisao_dict(d, numeros) for d in hist],
            "mesclados": [{"id": m.id, "titulo": m.titulo, "doi": m.doi} for m in mesclados],
        }

    @app.put("/api/estudos/{sid}/nota")
    def estudo_nota(sid: int, body: NotaIn, s: Session = Depends(get_db), usuario: str = Depends(usuario_dep)):
        st = _estudo(s, sid)
        antes = st.nota
        st.nota = body.nota
        audit.registrar(s, "study", sid, "nota", {"nota": antes}, {"nota": st.nota}, usuario)
        s.commit()
        return {"ok": True}

    @app.post("/api/estudos/{sid}/controle")
    def estudo_controle(sid: int, body: ControleIn, s: Session = Depends(get_db),
                        usuario: str = Depends(usuario_dep)):
        st = _estudo(s, sid)
        antes = bool(st.is_controle)
        st.is_controle = body.is_controle
        audit.registrar(s, "study", sid, "marcar_controle" if body.is_controle else "desmarcar_controle",
                        {"is_controle": antes}, {"is_controle": body.is_controle}, usuario)
        s.commit()
        return {"ok": True}

    # ------------------------------------------------------------------ decisões
    @app.post("/api/decisoes")
    def decidir(body: DecisaoIn, s: Session = Depends(get_db), usuario: str = Depends(usuario_dep)):
        if body.fase not in FASES:
            erro(422, "fase deve ser TA ou FT.")
        if body.decisao not in DECISOES:
            erro(422, "decisao deve ser incluir, excluir ou duvida.")
        st = _estudo(s, body.study_id)
        if st.merged_into_id is not None:
            erro(409, f"O estudo {st.id} foi mesclado no estudo {st.merged_into_id}; decida sobre o registro canônico.")
        pv = protocolo_vigente(s)
        codigos = [c["codigo"] for c in json.loads(pv.conteudo_json).get("criterios_exclusao", [])]
        motivo = (body.motivo or "").strip() or None
        if body.decisao == "excluir":
            if not motivo or motivo not in codigos:
                erro(422, "Excluir exige exatamente um motivo válido do protocolo vigente ("
                     + ", ".join(codigos) + ").")
        else:
            motivo = None
        anterior = vigente(s, st.id, body.fase, usuario)
        d = Decision(study_id=st.id, fase=body.fase, revisor=usuario, decisao=body.decisao, reason_code=motivo,
                     nota=body.nota, protocol_version_id=pv.id, decidido_em=agora())
        s.add(d)
        s.flush()
        audit.registrar(s, "decision", d.id, "editar" if anterior else "decidir",
                        decisao_dict(anterior),
                        {**decisao_dict(d), "study_id": st.id, "protocolo_numero": pv.numero}, usuario)
        s.commit()
        return {"id": d.id, "study_id": st.id, "decisao": d.decisao, "motivo": d.reason_code}

    @app.post("/api/decisoes/desfazer")
    def desfazer(body: DesfazerIn, s: Session = Depends(get_db), usuario: str = Depends(usuario_dep)):
        if body.fase not in FASES:
            erro(422, "fase deve ser TA ou FT.")
        d = s.scalar(select(Decision).where(Decision.fase == body.fase, Decision.revisor == usuario,
                                            Decision.anulada_em.is_(None)).order_by(Decision.id.desc()))
        if not d:
            erro(404, "Nada a desfazer nesta fase.")
        d.anulada_em = agora()
        s.flush()
        nova = vigente(s, d.study_id, body.fase, usuario)
        audit.registrar(s, "decision", d.id, "anular", {**decisao_dict(d), "anulada_em": None, "study_id": d.study_id},
                        {"anulada_em": d.anulada_em, "study_id": d.study_id,
                         "decisao_vigente": decisao_dict(nova)}, usuario)
        s.commit()
        return {"study_id": d.study_id,
                "decisao_vigente": {"decisao": nova.decisao, "motivo": nova.reason_code} if nova else None}

    # ------------------------------------------------------------------ PRISMA, controles, auditoria
    @app.get("/api/prisma")
    def prisma_json(s: Session = Depends(get_db)):
        return prisma.calcular(s)

    @app.get("/api/prisma.svg")
    def prisma_svg(s: Session = Depends(get_db)):
        return Response(prisma.gerar_svg(prisma.calcular(s)), media_type="image/svg+xml")

    @app.get("/api/controles")
    def controles(s: Session = Depends(get_db)):
        return controls.relatorio(s)

    @app.get("/api/auditoria")
    def auditoria(limite: int = Query(200, ge=1, le=100000), s: Session = Depends(get_db)):
        return [audit.to_dict(a) for a in s.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limite))]

    # ------------------------------------------------------------------ exportações
    def _download(conteudo: str | bytes, nome: str, mime: str) -> Response:
        return Response(conteudo, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{nome}"'})

    @app.get("/api/export/log.csv")
    def exp_log_csv(s: Session = Depends(get_db)):
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(["id", "entidade", "entidade_id", "acao", "antes_json", "depois_json", "usuario", "momento"])
        for a in s.scalars(select(AuditLog).order_by(AuditLog.id)):
            w.writerow([a.id, a.entidade, a.entidade_id, a.acao, a.antes_json or "", a.depois_json or "",
                        a.usuario, iso(a.momento)])
        return _download("﻿" + buf.getvalue(), "log.csv", "text/csv; charset=utf-8")

    @app.get("/api/export/log.json")
    def exp_log_json(s: Session = Depends(get_db)):
        dados = [audit.to_dict(a) for a in s.scalars(select(AuditLog).order_by(AuditLog.id))]
        return _download(json.dumps(dados, ensure_ascii=False, indent=2), "log.json", "application/json")

    @app.get("/api/export/decisoes.csv")
    def exp_decisoes(s: Session = Depends(get_db)):
        numeros = {p.id: p.numero for p in s.scalars(select(ProtocolVersion))}
        vig_ids = {d.id for d in prisma.decisoes_vigentes(s).values()}
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(["id", "study_id", "titulo", "doi", "fase", "revisor", "decisao", "motivo", "nota",
                    "protocolo_versao", "decidido_em", "anulada_em", "vigente"])
        rows = s.execute(select(Decision, Study.titulo, Study.doi).join(Study, Study.id == Decision.study_id)
                         .order_by(Decision.id))
        for d, titulo, doi in rows:
            w.writerow([d.id, d.study_id, titulo, doi or "", d.fase, d.revisor, d.decisao, d.reason_code or "",
                        d.nota or "", numeros.get(d.protocol_version_id, ""), iso(d.decidido_em),
                        iso(d.anulada_em) or "", "sim" if d.id in vig_ids else "não"])
        return _download("﻿" + buf.getvalue(), "decisoes.csv", "text/csv; charset=utf-8")

    @app.get("/api/export/prisma.csv")
    def exp_prisma_csv(s: Session = Depends(get_db)):
        return _download(prisma.gerar_csv(prisma.calcular(s)), "prisma.csv", "text/csv; charset=utf-8")

    @app.get("/api/export/backup.zip")
    def exp_backup():
        nome = f"rsl-backup-{agora().strftime('%Y%m%d-%H%M%S')}.zip"
        return _download(gerar_backup(data_dir), nome, "application/zip")

    # ------------------------------------------------------------------ frontend estático
    @app.get("/", include_in_schema=False)
    def index():
        idx = WEB_DIR / "index.html"
        if idx.is_file():
            return FileResponse(idx, media_type="text/html")
        return HTMLResponse("<!doctype html><meta charset=utf-8><title>rsl-tool</title>"
                            "<p>rsl-tool: interface web não encontrada (rsl/web/index.html). "
                            "A API está em <a href='/api/status'>/api/status</a>.</p>")

    if WEB_DIR.is_dir():
        from fastapi.staticfiles import StaticFiles
        app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True, check_dir=False), name="web")

    return app
