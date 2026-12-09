"""Sanidade de desempenho: deduplicação de 10.000 registros sintéticos."""
import random
import time

import pytest
from sqlalchemy import func, select

from rsl.api import create_app
from rsl.dedup import deduplicar
from rsl.models import DedupCandidate, RawRecord, SearchRun, Study
from rsl.normalize import first_author_surname, normalize_doi, normalize_title

PALAVRAS = ("host anomaly detection malware ransomware cpu memory telemetry container virtual machine process "
            "resource utilization explainable zero day attack intrusion learning isolation forest kernel cloud "
            "metrics profiling behaviour unsupervised one class autoencoder streaming drift evasion overhead "
            "kubernetes linux windows dataset benchmark framework approach system").split()
SOBRENOMES = ["Silva", "Souza", "Costa", "Pereira", "Oliveira", "Santos", "Lima", "Rocha", "Ramos", "Melo",
              "Smith", "Chen", "Wang", "Kumar", "Garcia", "Muller", "Rossi", "Kim", "Ivanov", "Novak"]


@pytest.mark.slow
def test_dedup_10k_registros(tmp_path):
    rnd = random.Random(42)
    app = create_app(tmp_path / "d")
    s = app.state.SessionLocal()
    run = s.scalar(select(SearchRun))
    n = 10_000
    raws = [RawRecord(search_run_id=run.id, campos_brutos_json="{}") for _ in range(n)]
    s.add_all(raws)
    s.flush()
    estudos = []
    for i, raw in enumerate(raws):
        if i >= 9_700 and i % 2 == 0:      # 150 duplicatas exatas por DOI
            base = estudos[i - 9_000]
            titulo, autor, ano, doi = base.titulo, base.autores, base.ano, base.doi
        elif i >= 9_700:                    # 150 quase-duplicatas (palavra extra)
            base = estudos[i - 9_000]
            titulo, autor, ano, doi = base.titulo + " revisited", base.autores, base.ano, None
        else:
            titulo = " ".join(rnd.sample(PALAVRAS, 9)) + f" {i}"
            autor = f"{rnd.choice(SOBRENOMES)}, A."
            ano = rnd.randint(2015, 2026)
            doi = f"10.9999/perf.{i}"
        estudos.append(Study(titulo=titulo, titulo_normalizado=normalize_title(titulo), autores=autor,
                             primeiro_autor=first_author_surname(autor), ano=ano, doi=doi,
                             doi_normalizado=normalize_doi(doi), raw_record_id=raw.id))
    s.add_all(estudos)
    s.flush()
    t0 = time.perf_counter()
    res = deduplicar(s, [e.id for e in estudos], "teste")
    s.commit()
    dt = time.perf_counter() - t0
    print(f"\ndedup de {n} registros: {dt:.1f}s; automáticas={res.automaticas}; suspeitas={res.suspeitas}")
    assert dt < 60
    assert res.automaticas >= 150
    assert s.scalar(select(func.count(Study.id)).where(Study.merged_into_id.is_not(None))) == res.automaticas
    assert s.scalar(select(func.count(DedupCandidate.id))) == res.suspeitas
    s.close()
    app.state.engine.dispose()
