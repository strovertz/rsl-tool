import csv
import io
import xml.etree.ElementTree as ET

from conftest import triar_tudo


def test_ca6_invariantes_ok_apos_triagem_completa(client, tres_bases):
    p = client.get("/api/prisma").json()
    assert all(i["ok"] for i in p["invariantes"]) and p["final_ok"] is False
    assert p["triagem"]["pendentes"] == 16
    assert "16 registros sem decisão na triagem" in p["avisos"]
    assert "2 duplicatas suspeitas pendentes" in p["avisos"]

    fila = triar_tudo(client)
    p = client.get("/api/prisma").json()
    assert all(i["ok"] for i in p["invariantes"]), p["invariantes"]
    t = p["triagem"]
    assert t["triados"] == 16 and t["pendentes"] == 0 and t["excluidos"] == 8
    assert sum(t["por_motivo"].values()) == 8 and set(t["por_motivo"]) >= {f"EC{i}" for i in range(1, 10)}
    assert p["elegibilidade"]["buscados"] == 8
    assert p["final_ok"] is False  # suspeitas e texto completo pendentes

    # resolve a fila de duplicatas (ambos distintos) e decide o texto completo
    for c in client.get("/api/duplicatas/fila").json():
        assert client.post(f"/api/duplicatas/{c['id']}/distintos").status_code == 200
    ft = client.get("/api/triagem/fila?fase=FT").json()
    assert len(ft) == 8
    for i, e in enumerate(ft):
        if i == 0:
            body = {"decisao": "excluir", "motivo": "EC7"}       # não recuperado
        elif i in (1, 2):
            body = {"decisao": "excluir", "motivo": "EC5"}
        else:
            body = {"decisao": "incluir"}
        assert client.post("/api/decisoes", json={"study_id": e["id"], "fase": "FT", **body}).status_code == 200
    p = client.get("/api/prisma").json()
    el = p["elegibilidade"]
    assert (el["buscados"], el["nao_recuperados"], el["avaliados"], el["excluidos"]) == (8, 1, 7, 2)
    assert el["por_motivo"] == {"EC5": 2}
    assert p["incluidos"] == {"bases": 5, "outros_metodos": 0, "total": 5}
    assert all(i["ok"] for i in p["invariantes"]) and p["final_ok"] is True
    assert len(p["invariantes"]) >= 5
    assert p["invariantes"][0]["expressao"] == "22 − 6 − 0 − 0 = 16"


def test_invariante_detecta_inconsistencia(client, tres_bases):
    """Uma decisão FT 'incluir' para estudo excluído na triagem quebra a invariante do total."""
    fila = client.get("/api/triagem/fila").json()
    sid = fila[0]["id"]
    client.post("/api/decisoes", json={"study_id": sid, "fase": "TA", "decisao": "excluir", "motivo": "EC1"})
    client.post("/api/decisoes", json={"study_id": sid, "fase": "FT", "decisao": "incluir"})
    p = client.get("/api/prisma").json()
    falhas = [i for i in p["invariantes"] if not i["ok"]]
    assert falhas and "total incluído" in falhas[0]["nome"]
    assert p["final_ok"] is False


def test_svg_valido(client, tres_bases):
    triar_tudo(client)
    r = client.get("/api/prisma.svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    raiz = ET.fromstring(r.content)
    assert raiz.tag.endswith("svg")
    assert raiz.get("width") and raiz.get("height") and raiz.get("viewBox")
    texto = r.text
    for t in ("Identificação de estudos via bases de dados", "Identificação", "Triagem", "Incluídos",
              "Scopus (n = 12)", "IEEE Xplore (n = 7)", "Registros duplicados (n = 6)", "Registros triados (n = 16)",
              "Registros excluídos (n = 8)", "Relatórios buscados para recuperação (n = 8)"):
        assert t in texto, t


def test_prisma_csv_formato_prisma2020(client, tres_bases):
    triar_tudo(client)
    r = client.get("/api/export/prisma.csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert list(rows[0].keys()) == ["data", "node", "box", "description", "boxtext", "tooltips", "url", "n"]
    d = {row["data"]: row["n"] for row in rows if row["data"] != "NA"}
    assert d["database_results"] == "22"
    assert d["database_specific_results"] == "Scopus, 12; IEEE Xplore, 7; ACM Digital Library, 3; Web of Science, 0"
    assert d["duplicates"] == "6" and d["records_screened"] == "16" and d["records_excluded"] == "8"
    assert d["dbr_sought_reports"] == "8" and d["dbr_excluded"] == "0"
    for k in ("excluded_automatic", "excluded_other", "dbr_notretrieved_reports", "dbr_assessed", "new_studies",
              "new_reports", "total_studies", "total_reports", "website_results", "organisation_results",
              "citations_results", "other_sought_reports", "other_notretrieved_reports", "other_assessed",
              "other_excluded"):
        assert k in d


def test_exportacoes_log(client, tres_bases):
    triar_tudo(client)
    r = client.get("/api/export/log.csv")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    linhas = list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
    assert linhas[0][:4] == ["id", "entidade", "entidade_id", "acao"]
    j = client.get("/api/export/log.json").json()
    assert len(j) == len(linhas) - 1 and any(x["acao"] == "importar" for x in j)
