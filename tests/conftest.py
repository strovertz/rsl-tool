from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rsl.api import create_app

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def data_dir(tmp_path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def client(data_dir):
    app = create_app(data_dir)
    with TestClient(app) as c:
        yield c
    app.state.engine.dispose()


def fonte_id(client, nome: str) -> int:
    return next(f["id"] for f in client.get("/api/fontes").json() if f["nome"] == nome)


def busca_scopus(client) -> dict:
    return next(b for b in client.get("/api/buscas").json() if b["fonte"] == "Scopus")


def nova_busca(client, fonte: str, total: int | None, string: str = "(sintética)") -> int:
    r = client.post("/api/buscas", json={"fonte_id": fonte_id(client, fonte), "string": string,
                                         "executado_em": "2026-12-09", "total_informado": total, "filtros": ""})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def importar(client, run_id: int, nome: str, conteudo: bytes | None = None):
    data = conteudo if conteudo is not None else (FIX / nome).read_bytes()
    return client.post(f"/api/buscas/{run_id}/importar", files={"arquivo": (nome, data, "application/octet-stream")})


@pytest.fixture
def tres_bases(client):
    """Importa Scopus (12, busca semeada), IEEE (7) e ACM (3) sintéticos."""
    rs = importar(client, busca_scopus(client)["id"], "scopus_sintetico.bib")
    assert rs.status_code == 200, rs.text
    ri = importar(client, nova_busca(client, "IEEE Xplore", 7), "ieee_sintetico.csv")
    assert ri.status_code == 200, ri.text
    ra = importar(client, nova_busca(client, "ACM Digital Library", 3), "acm_sintetico.ris")
    assert ra.status_code == 200, ra.text
    return {"scopus": rs.json(), "ieee": ri.json(), "acm": ra.json()}


def triar_tudo(client, fase="TA", decisao_por_indice=None):
    fila = client.get(f"/api/triagem/fila?fase={fase}").json()
    for i, e in enumerate(fila):
        dec = decisao_por_indice(i) if decisao_por_indice else ("incluir" if i % 2 == 0 else "excluir")
        body = {"study_id": e["id"], "fase": fase, "decisao": dec}
        if dec == "excluir":
            body["motivo"] = "EC2" if i % 3 else "EC1"
        r = client.post("/api/decisoes", json=body)
        assert r.status_code == 200, r.text
    return fila
