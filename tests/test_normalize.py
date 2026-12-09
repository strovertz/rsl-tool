from rsl.normalize import (first_author_surname, normalize_doi, normalize_title, number_tokens, parse_year,
                           split_authors)


def test_doi():
    assert normalize_doi("https://doi.org/10.1109/ACCESS.2021.3069 ") == "10.1109/access.2021.3069"
    assert normalize_doi("http://dx.doi.org/10.1/X") == "10.1/x"
    assert normalize_doi("DOI: 10.1145/ABC") == "10.1145/abc"
    assert normalize_doi("doi:10.1/ x y") == "10.1/xy"
    assert normalize_doi("") is None and normalize_doi(None) is None


def test_titulo():
    assert normalize_title("Análise  de Séries—Temporais: um Estudo!") == "analise de series temporais um estudo"
    assert normalize_title("Disk I/O <i>patterns</i>") == "disk i o patterns"
    assert normalize_title(None) == ""


def test_sobrenome_primeiro_autor():
    casos = {
        "Diamantopoulos, T. and Natsos, M.": "diamantopoulos",
        "Diamantopoulos T.; Natsos M.": "diamantopoulos",
        "Diamantopoulos T., Natsos M., Symeonidis A.": "diamantopoulos",
        "T. Diamantopoulos; M. Natsos": "diamantopoulos",
        "Themistoklis Diamantopoulos and Michail Natsos": "diamantopoulos",
        "Beltrán-López, P.": "lopez",
        "P. Beltran-Lopez": "lopez",
        "Gil Pérez, M.": "perez",
        "Smith JA; Doe J": "smith",
        "Li, X": "li",
        "J.-P. Dupont": "dupont",
    }
    for entrada, esperado in casos.items():
        assert first_author_surname(entrada) == esperado, entrada
    assert first_author_surname("") is None
    assert split_authors("A, B and C, D") == ["A, B", "C, D"]


def test_numerais_e_ano():
    assert number_tokens(normalize_title("Framework – Part II")) == {"ii"}
    assert number_tokens(normalize_title("Framework – Part I")) == {"i"}
    assert number_tokens("i think this is a mix") == frozenset()
    assert parse_year("2021-05-01") == 2021 and parse_year("n.d.") is None and parse_year(2019) == 2019
