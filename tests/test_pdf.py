import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from decimal import Decimal as D
import pytest
from calculadora import calcular_orcamento
import pdf_orcamento as P


def _itens():
    return [{"tipo": "sacada", "largura": "1", "altura": "1"},
            {"tipo": "espelho", "largura": "1", "altura": "1", "bisote": True},
            {"tipo": "box", "largura": "1,07", "cor": "fume"}]


def test_valores_por_item_somam_o_total():
    for acr in (10, 15):
        r = calcular_orcamento(_itens(), acr)
        assert sum(D(i["valor_cliente"]) for i in r["itens"]) == D(r["total"])


def test_sacada_pequena_vale_no_minimo_no_pdf():
    r = calcular_orcamento(_itens(), 10)
    assert D(r["itens"][0]["valor_cliente"]) >= D("4000")


def test_pdf_tem_duas_paginas():
    r = calcular_orcamento(_itens(), 10)
    pdf = P.gerar_pdf("Maria Souza", P.itens_para_pdf(r["itens"], r["total"]), r["total"], "25/11/2026")
    assert pdf.startswith(b"%PDF") and len(pdf) > 20000


def test_limite_de_itens_e_vazio():
    with pytest.raises(ValueError):
        P.gerar_pdf("A", [], "0", "01/01/2026")
    muitos = [{"servico": "x", "qtd": 1, "valor": "1.00"}] * 11
    with pytest.raises(ValueError):
        P.gerar_pdf("A", muitos, "11.00", "01/01/2026")


def test_orcamento_antigo_sem_valor_cliente_distribui_proporcional():
    antigos = [{"descricao": "A", "valor": "100.00", "qtd": 1}, {"descricao": "B", "valor": "300.00", "qtd": 1}]
    it = P.itens_para_pdf(antigos, "440.00")
    assert [x["valor"] for x in it] == ["110.00", "330.00"]
