from conftest import importar, nova_busca


def test_ca3_controles_recuperados_e_recall_por_base(client, tres_bases):
    assert tres_bases["scopus"]["controles_marcados"] == 6
    rel = client.get("/api/controles").json()
    ctrls = {c["codigo"]: c for c in rel["controles"]}
    assert set(ctrls) == {f"C{i}" for i in range(1, 7)}
    assert all(c["encontrado"] for c in ctrls.values())
    assert ctrls["C1"]["bases"] == ["ACM Digital Library", "Scopus"]
    assert ctrls["C2"]["bases"] == ["IEEE Xplore", "Scopus"]
    assert ctrls["C3"]["bases"] == ["Scopus"]
    assert ctrls["C6"]["bases"] == ["ACM Digital Library", "Scopus"]
    rec = rel["recall_por_base"]
    assert rec["Scopus"] == {"recuperados": 6, "total": 6}
    assert rec["IEEE Xplore"] == {"recuperados": 3, "total": 6}
    assert rec["ACM Digital Library"] == {"recuperados": 2, "total": 6}
    assert rec["Web of Science"] == {"recuperados": 0, "total": 6}
    # study_id aponta para o canônico ativo e ele está marcado como controle
    for c in ctrls.values():
        e = client.get(f"/api/estudos/{c['study_id']}").json()
        assert e["is_controle"] is True and e["merged_into_id"] is None
    # o "Part I" NÃO é o controle C2 ("Part II")
    fila = client.get("/api/triagem/fila").json()
    part1 = next(e for e in fila if e["titulo"].endswith("Part I"))
    assert client.get(f"/api/estudos/{part1['id']}").json()["is_controle"] is False
    assert any(a["acao"] == "marcar_controle" for a in client.get("/api/auditoria?limite=1000").json())


def test_controles_sem_importacao(client):
    rel = client.get("/api/controles").json()
    assert not any(c["encontrado"] for c in rel["controles"])
    assert rel["recall_por_base"]["Scopus"] == {"recuperados": 0, "total": 6}


def test_marcacao_manual_de_controle(client):
    importar(client, nova_busca(client, "Scopus", 1), "x.bib", b"@article{x, title={Synthetic}, year={2020}}\n")
    sid = client.get("/api/triagem/fila").json()[0]["id"]
    assert client.post(f"/api/estudos/{sid}/controle", json={"is_controle": True}).json() == {"ok": True}
    assert client.get(f"/api/estudos/{sid}").json()["is_controle"] is True
