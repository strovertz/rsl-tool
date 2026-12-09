from sqlalchemy import func, select

from rsl.models import DuplicateLink, Study

from conftest import busca_scopus, importar, nova_busca


def _ativo_por_titulo(client, trecho):
    fila = client.get("/api/triagem/fila").json()
    return [e for e in fila if trecho.lower() in e["titulo"].lower()]


def test_ca4_duplicatas_entre_bases_por_doi_e_titulo(client, tres_bases):
    assert tres_bases["scopus"]["duplicatas_automaticas"] == 0
    assert tres_bases["ieee"]["duplicatas_automaticas"] == 4   # 2 por DOI + 2 por título
    assert tres_bases["acm"]["duplicatas_automaticas"] == 2    # 1 por DOI + 1 por similaridade (≥95)
    metodos = sorted(l["metodo"] for l in client.get("/api/duplicatas/links").json())
    assert metodos == ["doi", "doi", "doi", "similaridade", "titulo", "titulo"]
    p = client.get("/api/prisma").json()
    assert p["identificacao"]["por_base"] == {"Scopus": 12, "IEEE Xplore": 7, "ACM Digital Library": 3,
                                              "Web of Science": 0}
    assert p["identificacao"]["total"] == 22 and p["identificacao"]["duplicatas"] == 6
    assert p["triagem"]["triados"] == 16
    st = client.get("/api/status").json()["contagens"]
    assert st["identificados"] == 22 and st["duplicatas"] == 6 and st["ativos"] == 16
    # o canônico guarda as bases de origem de todos os mesclados
    c5 = _ativo_por_titulo(client, "Non Stationary")
    assert len(c5) == 1
    det = client.get(f"/api/estudos/{c5[0]['id']}").json()
    assert det["fontes"] == ["IEEE Xplore", "Scopus"]
    assert det["doi"] == "10.9999/synth.c5"  # mantido o registro com DOI e resumo


def test_part_i_e_part_ii_nao_sao_mesclados(client, tres_bases):
    partes = _ativo_por_titulo(client, "Resource Utilization – Part")
    assert len(partes) == 2
    fila = client.get("/api/duplicatas/fila").json()
    par = [c for c in fila if {c["a"]["id"], c["b"]["id"]} == {p["id"] for p in partes}]
    assert len(par) == 1 and "numerais" in par[0]["motivo"]


def test_fila_mesclar_distintos_e_desfazer(client, tres_bases):
    fila = client.get("/api/duplicatas/fila").json()
    assert len(fila) == 2
    assert client.get("/api/status").json()["contagens"]["suspeitas_pendentes"] == 2
    cripto = next(c for c in fila if "cryptojacking" in c["a"]["titulo"].lower())
    assert 85 <= cripto["score"] < 95
    partes = next(c for c in fila if c is not cripto)
    assert client.post(f"/api/duplicatas/{partes['id']}/distintos").json() == {"ok": True}
    r = client.post(f"/api/duplicatas/{cripto['id']}/mesclar", json={"manter_id": 999999})
    assert r.status_code == 422
    assert client.post(f"/api/duplicatas/{cripto['id']}/mesclar",
                       json={"manter_id": cripto["a"]["id"]}).json() == {"ok": True}
    assert client.post(f"/api/duplicatas/{cripto['id']}/distintos").status_code == 409
    assert client.get("/api/duplicatas/fila").json() == []
    p = client.get("/api/prisma").json()
    assert p["identificacao"]["duplicatas"] == 7 and p["triagem"]["triados"] == 15
    assert all(i["ok"] for i in p["invariantes"])
    # desfazer a mesclagem manual
    link = next(l for l in client.get("/api/duplicatas/links").json() if l["metodo"] == "manual")
    assert client.post(f"/api/duplicatas/links/{link['id']}/desfazer").json() == {"ok": True}
    assert client.post(f"/api/duplicatas/links/{link['id']}/desfazer").status_code == 409
    p = client.get("/api/prisma").json()
    assert p["identificacao"]["duplicatas"] == 6 and p["triagem"]["triados"] == 16
    assert all(i["ok"] for i in p["invariantes"])
    acoes = [a["acao"] for a in client.get("/api/auditoria").json()]
    assert "desfazer_mesclagem" in acoes and "mesclar_manual" in acoes and "distintos" in acoes
    # o par desfeito não volta para a fila
    assert client.get("/api/duplicatas/fila").json() == []


def test_mescla_reaponta_estudos_ja_mesclados(client):
    """A mescla em cadeia mantém um único nível: os mesclados no removido passam ao mantido."""
    bib = b"""@article{a, author={Ramos, T.}, title={Synthetic chained duplicate detection study for hosts}, year={2020}}
"""
    run1 = nova_busca(client, "Scopus", 1)
    assert importar(client, run1, "a.bib", bib).status_code == 200
    csv1 = ("Document Title,Authors,Publication Year,DOI,Abstract\n"
            "Synthetic chained duplicate detection study for hosts,T. Ramos,2020,10.9999/chain,Has abstract\n").encode()
    r = importar(client, nova_busca(client, "IEEE Xplore", 1), "b.csv", csv1)
    assert r.json()["duplicatas_automaticas"] == 1
    ris = b"TY  - JOUR\nTI  - Synthetic chained duplicate detection study for hosts\nAU  - Ramos, T.\nPY  - 2020\nDO  - 10.9999/CHAIN\nAB  - Longer synthetic abstract\nKW  - k\nJO  - J\nER  - \n"
    r = importar(client, nova_busca(client, "ACM Digital Library", 1), "c.ris", ris)
    assert r.json()["duplicatas_automaticas"] == 1
    s = client.app.state.SessionLocal()
    ativos = s.scalars(select(Study).where(Study.merged_into_id.is_(None))).all()
    assert len(ativos) == 1
    canon = ativos[0].id
    assert all(x.merged_into_id == canon for x in s.scalars(select(Study).where(Study.id != canon)))
    assert s.scalar(select(func.count(DuplicateLink.id)).where(DuplicateLink.desfeito_em.is_(None))) == 2
    s.close()
    assert sorted(client.get(f"/api/estudos/{canon}").json()["fontes"]) == ["ACM Digital Library", "IEEE Xplore",
                                                                          "Scopus"]
    assert all(i["ok"] for i in client.get("/api/prisma").json()["invariantes"])


def test_titulo_igual_sem_ano_vai_para_fila(client):
    a = b"@article{a, author={Ramos, T.}, title={Synthetic record with a missing publication year}}\n"
    b = b"@article{b, author={Ramos, T.}, title={Synthetic record with a missing publication year}, year={2020}}\n"
    assert importar(client, nova_busca(client, "Scopus", 1), "a.bib", a).json()["suspeitas"] == 0
    r = importar(client, nova_busca(client, "IEEE Xplore", 1), "b.bib", b).json()
    assert r["duplicatas_automaticas"] == 0 and r["suspeitas"] == 1
    assert "ano ausente" in client.get("/api/duplicatas/fila").json()[0]["motivo"]
