from conftest import triar_tudo


def _primeiro(client):
    return client.get("/api/triagem/fila?fase=TA").json()[0]["id"]


def test_ca5_excluir_sem_motivo_valido_422(client, tres_bases):
    sid = _primeiro(client)
    for motivo in (None, "", "EC99", "IC1"):
        body = {"study_id": sid, "fase": "TA", "decisao": "excluir"}
        if motivo is not None:
            body["motivo"] = motivo
        r = client.post("/api/decisoes", json=body)
        assert r.status_code == 422 and isinstance(r.json()["detail"], str)
    assert client.get("/api/status").json()["contagens"]["excluidos_ta"] == 0
    # pendentes (EC4/EC5) continuam válidos como motivo
    r = client.post("/api/decisoes", json={"study_id": sid, "fase": "TA", "decisao": "excluir", "motivo": "EC4"})
    assert r.status_code == 200 and r.json()["motivo"] == "EC4"


def test_validacoes_basicas(client, tres_bases):
    sid = _primeiro(client)
    assert client.post("/api/decisoes", json={"study_id": sid, "decisao": "talvez"}).status_code == 422
    assert client.post("/api/decisoes", json={"study_id": 10**6, "decisao": "incluir"}).status_code == 404
    assert client.post("/api/decisoes", json={"decisao": "incluir"}).status_code == 422
    links = client.get("/api/duplicatas/links").json()
    r = client.post("/api/decisoes", json={"study_id": links[0]["removido"]["id"], "decisao": "incluir"})
    assert r.status_code == 409


def test_ca7_desfazer_e_editar_geram_auditoria_e_atualizam_contagens(client, tres_bases):
    fila = client.get("/api/triagem/fila").json()
    a, b = fila[0]["id"], fila[1]["id"]
    assert client.post("/api/decisoes", json={"study_id": a, "fase": "TA", "decisao": "incluir"}).status_code == 200
    r = client.post("/api/decisoes", json={"study_id": b, "fase": "TA", "decisao": "excluir", "motivo": "EC2",
                                           "nota": "só tráfego"})
    assert r.status_code == 200
    c = client.get("/api/status").json()["contagens"]
    assert (c["incluidos_ta"], c["excluidos_ta"], c["pendentes_ta"]) == (1, 1, 14)
    # editar = nova decisão
    r = client.post("/api/decisoes", json={"study_id": a, "fase": "TA", "decisao": "duvida"})
    assert r.status_code == 200
    c = client.get("/api/status").json()["contagens"]
    assert (c["incluidos_ta"], c["duvidas_ta"]) == (0, 1)
    det = client.get(f"/api/estudos/{a}").json()
    assert det["decisoes"]["TA"]["decisao"] == "duvida" and len(det["historico"]) == 2
    assert det["historico"][0]["protocolo_numero"] == 1
    # desfazer anula a última decisão do revisor (a edição de 'a')
    r = client.post("/api/decisoes/desfazer", json={"fase": "TA"})
    assert r.status_code == 200
    assert r.json() == {"study_id": a, "decisao_vigente": {"decisao": "incluir", "motivo": None}}
    c = client.get("/api/status").json()["contagens"]
    assert (c["incluidos_ta"], c["duvidas_ta"], c["excluidos_ta"]) == (1, 0, 1)
    # desfazer de novo -> exclusão de b anulada (a anulada não conta)
    r = client.post("/api/decisoes/desfazer", json={"fase": "TA"})
    assert r.json() == {"study_id": b, "decisao_vigente": None}
    r = client.post("/api/decisoes/desfazer", json={"fase": "TA"})
    assert r.json()["study_id"] == a and r.json()["decisao_vigente"] is None
    assert client.post("/api/decisoes/desfazer", json={"fase": "TA"}).status_code == 404
    c = client.get("/api/status").json()["contagens"]
    assert (c["incluidos_ta"], c["excluidos_ta"], c["pendentes_ta"]) == (0, 0, 16)
    log = client.get("/api/auditoria?limite=50").json()
    acoes = [x["acao"] for x in log if x["entidade"] == "decision"]
    assert acoes.count("anular") == 3 and acoes.count("editar") == 1 and acoes.count("decidir") == 2
    editar = next(x for x in log if x["acao"] == "editar")
    assert editar["antes"]["decisao"] == "incluir" and editar["depois"]["decisao"] == "duvida"
    # decisoes.csv traz tudo, inclusive anuladas, com versão do protocolo
    csv_ = client.get("/api/export/decisoes.csv").text
    linhas = csv_.strip().splitlines()
    assert len(linhas) == 1 + 3 and ",1," in linhas[1]  # 3 decisões, todas anuladas


def test_desfazer_so_do_proprio_revisor(client, tres_bases):
    sid = _primeiro(client)
    client.post("/api/decisoes", json={"study_id": sid, "decisao": "incluir"}, headers={"X-Revisor": "segundo"})
    # decisão do segundo revisor não conta como vigente
    assert client.get("/api/status").json()["contagens"]["incluidos_ta"] == 0
    assert client.post("/api/decisoes/desfazer", json={"fase": "TA"}).status_code == 404
    r = client.post("/api/decisoes/desfazer", json={"fase": "TA"}, headers={"X-Revisor": "segundo"})
    assert r.status_code == 200
    assert client.get("/api/auditoria?limite=1").json()[0]["usuario"] == "segundo"


def test_nota_com_auditoria(client, tres_bases):
    sid = _primeiro(client)
    assert client.put(f"/api/estudos/{sid}/nota", json={"nota": "ver seção 4"}).json() == {"ok": True}
    assert client.get(f"/api/estudos/{sid}").json()["nota"] == "ver seção 4"
    ult = client.get("/api/auditoria?limite=1").json()[0]
    assert ult["acao"] == "nota" and ult["depois"] == {"nota": "ver seção 4"} and ult["antes"] == {"nota": None}


def test_protocolo_versionado(client):
    prot = client.get("/api/protocolo").json()
    assert client.post("/api/protocolo", json={"conteudo": prot["conteudo"]}).status_code == 422
    novo = dict(prot["conteudo"])
    novo["criterios_exclusao"] = novo["criterios_exclusao"] + [{"codigo": "EC10", "texto": "Teste", "pendente": False}]
    r = client.post("/api/protocolo", json={"conteudo": novo, "justificativa": "Adiciona EC10"})
    assert r.status_code == 200 and r.json()["numero"] == 2
    assert [v["numero"] for v in client.get("/api/protocolo/versoes").json()] == [2, 1]
    assert client.get("/api/protocolo/versoes/1").json()["numero"] == 1
    assert client.get("/api/protocolo/versoes/9").status_code == 404
