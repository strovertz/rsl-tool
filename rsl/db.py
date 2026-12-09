"""Engine SQLite (chaves estrangeiras + WAL) e fábrica de sessões."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

DB_NAME = "rsl.db"


def db_path(data_dir: Path) -> Path:
    return Path(data_dir) / DB_NAME


def make_engine(data_dir: Path) -> Engine:
    path = db_path(data_dir)
    engine = create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False, "timeout": 30},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _record):  # pragma: no cover - trivial
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.close()

    return engine


def make_session_factory(engine: Engine) -> sessionmaker:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


def ensure_dirs(data_dir: Path) -> None:
    data_dir = Path(data_dir)
    for sub in ("", "imports", "pdfs"):
        (data_dir / sub).mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------- inicialização

SEED_DIR = Path(__file__).resolve().parent / "seed"

FONTES_INICIAIS = [
    ("Scopus", "bases"),
    ("IEEE Xplore", "bases"),
    ("ACM Digital Library", "bases"),
    ("Web of Science", "bases"),
    ("Snowballing", "outros"),
]


def inicializar(data_dir: Path, revisor: str = "principal") -> bool:
    """Cria o banco e semeia protocolo v1, fontes, histórico de strings e a busca Scopus.

    Idempotente: retorna False se o banco já estava semeado.
    """
    import json

    from sqlalchemy import select

    from . import audit
    from .models import Base, ProtocolVersion, Review, SearchRun, SearchString, Source

    ensure_dirs(data_dir)
    engine = make_engine(data_dir)
    try:
        Base.metadata.create_all(engine)
        Session = make_session_factory(engine)
        with Session() as s:
            if s.scalar(select(Review.id)) is not None:
                return False
            conteudo = json.loads((SEED_DIR / "protocolo_inicial.json").read_text(encoding="utf-8"))
            strings = json.loads((SEED_DIR / "strings_scopus.json").read_text(encoding="utf-8"))
            review = Review(titulo=conteudo.get("titulo", "Revisão sistemática"), revisor_principal=revisor)
            s.add(review)
            s.flush()
            pv = ProtocolVersion(review_id=review.id, numero=1,
                                 conteudo_json=json.dumps(conteudo, ensure_ascii=False),
                                 justificativa="Versão inicial do protocolo (especificação v0.1, 08/12/2026).")
            s.add(pv)
            fontes = {}
            for nome, origem in FONTES_INICIAIS:
                f = Source(nome=nome, origem=origem)
                s.add(f)
                fontes[nome] = f
            s.flush()
            scopus = fontes["Scopus"]
            final = None
            for v in strings["versoes"]:
                s.add(SearchString(source_id=scopus.id, versao=v["versao"], string=v["string"],
                                   executado_em=v.get("executado_em"), resultados=v.get("resultados"),
                                   observacao=v.get("observacao")))
                if v["versao"] == "final":
                    final = v
            run = SearchRun(source_id=scopus.id, string=final["string"], executado_em="2026-12-08",
                            total_informado=596,
                            filtros="SUBJAREA(COMP); DOCTYPE(ar) OR DOCTYPE(cp); PUBYEAR > 2014; "
                                    "LANGUAGE(english) OR LANGUAGE(portuguese)",
                            protocol_version_id=pv.id)
            s.add(run)
            s.flush()
            audit.registrar(s, "review", review.id, "inicializar", None,
                            {"titulo": review.titulo, "revisor_principal": revisor, "protocolo": 1,
                             "fontes": [n for n, _ in FONTES_INICIAIS], "busca_scopus_id": run.id}, revisor)
            s.commit()
            return True
    finally:
        engine.dispose()
