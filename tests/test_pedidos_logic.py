import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from datetime import date
from decimal import Decimal as D
import pytest
import pedidos_logic as L

HOJE = date(2026, 11, 26)


def soma(p):
    return sum(D(x["valor"]) for x in p)


def test_integral():
    p = L.gerar_parcelas("integral", "4000", HOJE)
    assert len(p) == 1 and p[0]["valor"] == "4000.00" and p[0]["vencimento"] == "2026-11-26"


def test_entrada_e_restante_usa_data_prevista():
    p = L.gerar_parcelas("entrada_restante_conclusao", "4000", HOJE, previsao=date(2026, 12, 15), entrada="2000")
    assert [x["descricao"] for x in p] == ["Entrada", "Restante"] and p[1]["vencimento"] == "2026-12-15" and soma(p) == 4000


def test_restante_sem_previsao_vence_em_30_dias():
    p = L.gerar_parcelas("entrada_restante_conclusao", "1000", HOJE, entrada="500")
    assert p[1]["vencimento"] == "2026-12-26"


def test_parcelado_sem_entrada_soma_exata_e_meses():
    p = L.gerar_parcelas("parcelado", "1000", date(2026, 1, 31), n=3)
    assert [x["valor"] for x in p] == ["333.33", "333.33", "333.34"] and soma(p) == 1000
    assert [x["vencimento"] for x in p] == ["2026-02-28", "2026-03-28", "2026-04-28"]


def test_parcelado_com_entrada():
    p = L.gerar_parcelas("parcelado", "3000", HOJE, entrada="1000", n=2)
    assert [x["descricao"] for x in p] == ["Entrada", "Parcela 1/2", "Parcela 2/2"] and soma(p) == 3000
    assert [x["numero"] for x in p] == [1, 2, 3]


@pytest.mark.parametrize("args", [
    ("integral", "0", HOJE), ("entrada_restante_conclusao", "1000", HOJE),
    ("entrada_restante_conclusao", "1000", HOJE, None, "1000"), ("parcelado", "1000", HOJE, None, 0, 1), ("xx", "1000", HOJE)])
def test_erros(args):
    with pytest.raises(ValueError):
        L.gerar_parcelas(*args)


FORM = {"cliente_nome": " Maria  Souza ", "valor_bruto": "4.000,00", "desconto": "", "condicao_pagamento": "entrada_restante_conclusao",
        "entrada": "2000", "data_fechamento": "2026-11-26"}


def test_validar_pedido_ok():
    d, p, e = L.validar_pedido(FORM, HOJE)
    assert e is None and d["pedido"]["cliente_nome"] == "Maria Souza" and d["pedido"]["valor_bruto"] == "4000.00" and len(p) == 2
    assert d["entrada_recebida"] is None


def test_validar_com_desconto_e_entrada_recebida():
    d, p, e = L.validar_pedido({**FORM, "desconto": "400,00", "entrada": "1800", "recebido_agora": "1"}, HOJE)
    assert e is None and soma(p) == 3600 and d["entrada_recebida"]["valor"] == "1800.00" and d["entrada_recebida"]["parcela_numero"] == 1


@pytest.mark.parametrize("campo,valor", [("cliente_nome", ""), ("valor_bruto", ""), ("valor_bruto", "abc"), ("desconto", "5000"),
                                         ("entrada", ""), ("data_fechamento", "31/12/2026")])
def test_validar_erros(campo, valor):
    assert L.validar_pedido({**FORM, campo: valor}, HOJE)[2]


def test_historico_legivel():
    ev = [{"tabela": "pedidos", "acao": "UPDATE", "criado_em": "2026-11-26T15:00:00+00:00",
           "dados_antes": {"status_operacional": "fechado", "valor_bruto": "4000.00"},
           "dados_depois": {"status_operacional": "agendado", "valor_bruto": "3800.00"}},
          {"tabela": "itens_pedido", "acao": "INSERT", "criado_em": "2026-11-26T15:00:00+00:00", "dados_antes": None, "dados_depois": {}}]
    h = L.formatar_historico(ev)
    assert [x["texto"] for x in h] == ["Status: Fechado → Agendado", "Valor: R$ 4.000,00 → R$ 3.800,00"] and h[0]["quando"] == "26/11/2026 12:00"
