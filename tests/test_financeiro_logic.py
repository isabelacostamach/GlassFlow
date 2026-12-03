import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from datetime import date
import pytest
import financeiro_logic as F

HOJE = date(2026, 11, 26)
CAT = "11111111-1111-1111-1111-111111111111"
FORMA = "22222222-2222-2222-2222-222222222222"


def test_periodo_normal_e_virada_de_ano():
    p = F.periodo("2026-01", HOJE)
    assert (p["ini"], p["fim"], p["ant"], p["prox"]) == (date(2026, 1, 1), date(2026, 2, 1), "2025-12", "2026-02")
    assert p["rotulo"] == "janeiro de 2026" and not p["atual"]
    assert F.periodo("2026-12", HOJE)["prox"] == "2027-01"


@pytest.mark.parametrize("entrada", [None, "", "abc", "2026-13", "x-y"])
def test_periodo_invalido_usa_mes_atual(entrada):
    p = F.periodo(entrada, HOJE)
    assert p["mes"] == "2026-11" and p["atual"]


def test_despesa_paga_simples():
    linhas, e = F.validar_despesa({"descricao": " Vidro  temperado ", "categoria_id": CAT, "valor": "1.250,50", "situacao": "paga",
                                   "forma_pagamento_id": FORMA, "data_despesa": "2026-11-20"}, HOJE)
    assert e is None and len(linhas) == 1
    l = linhas[0]
    assert l["descricao"] == "Vidro temperado" and l["valor"] == "1250.50" and l["status"] == "paga"
    assert l["data_pagamento"] == "2026-11-20" and l["forma_pagamento_id"] == FORMA and not l["recorrente"]


def test_despesa_a_pagar_nao_tem_data_de_pagamento():
    l = F.validar_despesa({"descricao": "Aluguel", "categoria_id": CAT, "valor": "800", "situacao": "pendente"}, HOJE)[0][0]
    assert l["status"] == "pendente" and l["data_pagamento"] is None and l["data_despesa"] == "2026-11-26"


def test_recorrente_gera_meses_seguintes_a_pagar():
    linhas, e = F.validar_despesa({"descricao": "Aluguel", "categoria_id": CAT, "valor": "1500", "situacao": "paga",
                                   "data_despesa": "2026-11-30", "recorrente": "1", "repetir": "3"}, HOJE)
    assert e is None and [x["data_despesa"] for x in linhas] == ["2026-11-30", "2026-12-30", "2027-01-30"]
    assert [x["status"] for x in linhas] == ["paga", "pendente", "pendente"]
    assert all(x["recorrencia"] == "mensal" for x in linhas) and linhas[1]["data_pagamento"] is None


@pytest.mark.parametrize("campo,valor", [("descricao", ""), ("categoria_id", ""), ("categoria_id", "xyz"), ("valor", "0"),
                                         ("valor", "abc"), ("data_despesa", "20/11/2026"), ("repetir", "1"), ("repetir", "30")])
def test_erros_de_validacao(campo, valor):
    f = {"descricao": "Aluguel", "categoria_id": CAT, "valor": "800", "recorrente": "1", "repetir": "3", campo: valor}
    assert F.validar_despesa(f, HOJE)[1]


def test_edicao_e_pagamento():
    d, e = F.validar_edicao_despesa({"descricao": "Combustível", "categoria_id": CAT, "valor": "200,00", "fornecedor": "Posto X"}, HOJE)
    assert e is None and d["valor"] == "200.00" and d["fornecedor"] == "Posto X" and "status" not in d
    pg, e = F.validar_pagamento({"data_pagamento": "2026-11-25", "forma_pagamento_id": FORMA}, HOJE)
    assert e is None and pg == {"data_pagamento": "2026-11-25", "forma_pagamento_id": FORMA}
    assert F.validar_pagamento({"data_pagamento": "ontem"}, HOJE)[1]


def test_totais():
    t = F.totais_despesas([{"valor": 100, "status": "paga"}, {"valor": "50.5", "status": "pendente"}, {"valor": 70, "status": "cancelada"}])
    assert t == {"pagas": "100", "pendentes": "50.5"}
