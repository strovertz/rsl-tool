import json

from sqlalchemy import func, select

from rsl.importers import importar_bytes
from rsl.models import RawRecord, Study

from conftest import FIX, busca_scopus, importar, nova_busca


def test_init_semeia_protocolo_fontes_strings_e_busca(client):
    st = client.get("/api/status").json()
    assert st["protocolo"]["numero"] == 1
    assert st["review"]["revisor_principal"] == "principal"
    prot = client.get("/api/protocolo").json()["conteudo"]
    assert [c["codigo"] for c in prot["criterios_exclusao"]] == [f"EC{i}" for i in range(1, 10)]
    assert {c["codigo"] for c in prot["criterios_exclusao"] if c["pendente"]} == {"EC4", "EC5"}
    assert len(prot["qualidade"]["itens"]) == 8 and prot["qualidade"]["corte"] == 4
    assert len(prot["controles"]) == 6 and len(prot["rqs"]) == 4
    nomes = {f["nome"]: f["origem"] for f in client.get("/api/fontes").json()}
    assert nomes == {"Scopus": "bases", "IEEE Xplore": "bases", "ACM Digital Library": "bases",
                     "Web of Science": "bases", "Snowballing": "outros"}
    strings = client.get("/api/strings").json()
    assert [s["versao"] for s in strings] == ["v1", "v2", "v3", "v5", "final"]
    assert [s["resultados"] for s in strings] == [13281, 2453, 1793, 604, 596]
    final = strings[-1]
    assert final["executado_em"] == "2026-12-08" and final["string"].startswith("TITLE-ABS-KEY ( ( \"intrusion")
    b = busca_scopus(client)
    assert b["total_informado"] == 596 and b["executado_em"] == "2026-12-08" and b["arquivo_sha256"] is None
    assert b["string"] == final["string"]


def test_ca1_contagem_exata_e_associacao_a_busca(client):
    run = busca_scopus(client)["id"]
    r = importar(client, run, "scopus_sintetico.bib")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["importados"] == 12
    assert body["total_informado"] == 596 and body["divergencia"] is True
    assert any("Divergência" in a for a in body["avisos"])
    b = busca_scopus(client)
    assert b["total_importado"] == 12 and b["formato"] == "bibtex" and b["divergencia"] is True
    assert b["protocolo_numero"] == 1 and b["arquivo_nome"] == "scopus_sintetico.bib"
    s = client.app.state.SessionLocal()
    assert s.scalar(select(func.count(RawRecord.id)).where(RawRecord.search_run_id == run)) == 12
    assert s.scalar(select(func.count(Study.id))) == 12
    bruto = json.loads(s.scalar(select(RawRecord.campos_brutos_json).order_by(RawRecord.id)))
    assert bruto["author_keywords"].startswith("malware detection") and bruto["ENTRYTYPE"] == "article"
    s.close()
    # cópia do arquivo guardada pelo hash
    assert (client.app.state.data_dir / "imports" / f"{b['arquivo_sha256']}.bib").is_file()


def test_sem_divergencia_quando_total_confere(client):
    run = nova_busca(client, "IEEE Xplore", 7)
    body = importar(client, run, "ieee_sintetico.csv").json()
    assert body["importados"] == 7 and body["divergencia"] is False


def test_ca2_mesmo_arquivo_bloqueado_por_hash(client):
    run = busca_scopus(client)["id"]
    assert importar(client, run, "scopus_sintetico.bib").status_code == 200
    # mesma busca já tem arquivo
    r = importar(client, run, "scopus_sintetico.bib")
    assert r.status_code == 409
    # outra busca, mesmo conteúdo (mesmo nome ou não) -> bloqueado pelo SHA-256
    outra = nova_busca(client, "Scopus", 12)
    r = importar(client, outra, "outro_nome.bib", (FIX / "scopus_sintetico.bib").read_bytes())
    assert r.status_code == 409 and "SHA-256" in r.json()["detail"]
    assert client.get("/api/status").json()["contagens"]["identificados"] == 12


def test_formatos_ris_csv_wos_e_codificacao():
    ris = importar_bytes("x.ris", (FIX / "acm_sintetico.ris").read_bytes())
    assert ris.formato == "ris" and len(ris.registros) == 3
    assert ris.registros[0].doi == "DOI: 10.9999/synth.c1" and ris.registros[0].ano == 2026
    csv_ = importar_bytes("x.csv", (FIX / "ieee_sintetico.csv").read_bytes())
    assert csv_.formato == "csv" and len(csv_.registros) == 7
    assert csv_.registros[0].venue == "IEEE Access" and csv_.registros[0].autores.startswith("A. Aloseel")
    wos = importar_bytes("savedrecs.txt", (FIX / "wos_sintetico.txt").read_bytes())
    assert len(wos.registros) == 2 and wos.registros[0].doi == "10.9999/synth.w1"
    assert wos.registros[0].resumo == 'Synthetic "quoted" abstract' and wos.registros[0].tipo == "Article"
    # sem extensão: detecção por conteúdo
    assert importar_bytes("export", (FIX / "scopus_sintetico.bib").read_bytes()).formato == "bibtex"
    assert importar_bytes("export", (FIX / "acm_sintetico.ris").read_bytes()).formato == "ris"
    # latin-1 e ponto e vírgula (CSV Scopus)
    txt = "Title;Authors;Year;Source title;DOI;Abstract;Author Keywords;Document Type\n" \
          "Detecção sintética;Silva J.;2020;Revista;;Resumo é;a;Article\n"
    r = importar_bytes("scopus.csv", txt.encode("latin-1"))
    assert r.registros[0].titulo == "Detecção sintética" and r.registros[0].resumo == "Resumo é"
    # WoS texto marcado
    marcado = "FN Clarivate\nVR 1.0\nPT J\nAU Silva, J\n   Souza, M\nTI Synthetic tagged\n   record title\nPY 2020\nDI 10.9999/t1\nER\n\nPT J\nTI Second\nER\nEF\n"
    r = importar_bytes("savedrecs.txt", marcado.encode())
    assert r.formato == "wos_txt" and len(r.registros) == 2
    assert r.registros[0].titulo == "Synthetic tagged record title" and r.registros[0].autores == "Silva, J; Souza, M"


def test_arquivo_vazio_ou_invalido(client):
    run = nova_busca(client, "Web of Science", 1)
    r = importar(client, run, "vazio.bib", b"")
    assert r.status_code == 422
