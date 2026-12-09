import io
import zipfile

from fastapi.testclient import TestClient

from rsl.api import create_app
from rsl.cli import main

from conftest import triar_tudo


def test_ca9_backup_restaurado_reproduz_prisma(client, tres_bases, tmp_path):
    triar_tudo(client)
    client.put("/api/estudos/1/nota", json={"nota": "nota antes do backup"})
    p_antes = client.get("/api/prisma").json()
    ctrl_antes = client.get("/api/controles").json()
    r = client.get("/api/export/backup.zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    nomes = z.namelist()
    assert "rsl.db" in nomes and any(n.startswith("imports/") and n.endswith(".bib") for n in nomes)
    assert "pdfs/" in nomes
    zip_path = tmp_path / "backup.zip"
    zip_path.write_bytes(r.content)

    novo = tmp_path / "outra_maquina"
    assert main(["restaurar", str(zip_path), "--dir", str(novo)]) == 0
    assert len(list((novo / "imports").iterdir())) == 3
    app = create_app(novo)
    with TestClient(app) as c2:
        assert c2.get("/api/prisma").json() == p_antes
        assert c2.get("/api/controles").json() == ctrl_antes
        assert c2.get("/api/estudos/1").json()["nota"] == "nota antes do backup"
        assert len(c2.get("/api/auditoria?limite=100000").json()) == len(
            client.get("/api/auditoria?limite=100000").json())
    app.state.engine.dispose()
    # restaurar sobre banco existente exige --forcar
    assert main(["restaurar", str(zip_path), "--dir", str(novo)]) == 1
    assert main(["restaurar", str(zip_path), "--dir", str(novo), "--forcar"]) == 0
    assert (novo / "rsl.db.antes-restauracao").exists()


def test_cli_init(tmp_path, capsys):
    d = tmp_path / "d"
    assert main(["init", "--dir", str(d), "--revisor", "ana"]) == 0
    assert (d / "rsl.db").exists() and (d / "imports").is_dir() and (d / "pdfs").is_dir()
    assert main(["init", "--dir", str(d)]) == 0
    assert "já existe" in capsys.readouterr().out
    app = create_app(d)
    with TestClient(app) as c:
        assert c.get("/api/status").json()["review"]["revisor_principal"] == "ana"
        assert c.get("/").status_code == 200
    app.state.engine.dispose()
