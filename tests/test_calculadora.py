import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from decimal import Decimal as D
import pytest
from calculadora import calcular_orcamento, calcular_item, parse_num


def total(itens, acrescimo=10):
    return D(calcular_orcamento(itens, acrescimo)["total"])


def test_box_altura_padrao():
    assert total([{"tipo": "box", "largura": "1,00"}]) == D("1463.00")


def test_engenharia():
    assert total([{"tipo": "engenharia", "largura": "1,5", "altura": "2"}]) == D("3432.00")


def test_acrescimo_15():
    assert total([{"tipo": "engenharia", "largura": "1", "altura": "1"}], 15) == D("1196.00")


def test_acrescimo_invalido():
    with pytest.raises(ValueError):
        calcular_orcamento([], 13)


def test_sacada_minimo_final():
    r = calcular_orcamento([{"tipo": "sacada", "largura": "1", "altura": "1"}])
    assert D(r["total"]) == D("4000") and D(r["ajuste_minimo"]) == D("1580.00")


def test_sacada_acima_do_minimo():
    r = calcular_orcamento([{"tipo": "sacada", "largura": "2", "altura": "2"}])
    assert D(r["total"]) == D("9680.00") and D(r["ajuste_minimo"]) == 0


def test_minimo_considera_acrescimo_e_cor():
    r = calcular_orcamento([{"tipo": "sacada", "largura": "1", "altura": "1", "cor": "fume"}], 15)
    assert D(r["total"]) == D("4000")
    assert total([{"tipo": "sacada", "largura": "1,5", "altura": "1", "cor": "fume"}]) == D("4537.50")


def test_minimo_e_so_da_sacada_outros_itens_somam_por_cima():
    itens = [{"tipo": "sacada", "largura": "1", "altura": "1"},
             {"tipo": "espelho", "largura": "1", "altura": "1"}]
    r = calcular_orcamento(itens)
    assert D(r["total"]) == D("4770.00") and D(r["ajuste_minimo"]) == D("1580.00")


def test_minimo_por_sacada_com_quantidade():
    assert total([{"tipo": "sacada", "largura": "1", "altura": "1", "qtd": 2}]) == D("8000.00")


def test_duas_sacadas_uma_pequena_outra_grande():
    itens = [{"tipo": "sacada", "largura": "1", "altura": "1"},
             {"tipo": "sacada", "largura": "2", "altura": "2"}]
    assert total(itens) == D("13680.00")


def test_sem_sacada_nao_tem_minimo():
    assert total([{"tipo": "box", "largura": "0,5"}]) == D("731.50")


def test_fume_em_box():
    assert total([{"tipo": "box", "largura": "1", "cor": "fume"}]) == D("1828.75")


def test_espelho_bisote():
    assert total([{"tipo": "espelho", "largura": "1", "altura": "1", "bisote": True}]) == D("962.50")


def test_espelho_ignora_cor():
    assert total([{"tipo": "espelho", "largura": "1", "altura": "1", "cor": "fume"}]) == D("770.00")


def test_bisote_ignorado_fora_do_espelho():
    assert total([{"tipo": "engenharia", "largura": "1", "altura": "1", "bisote": True}]) == D("1144.00")


def test_quantidade():
    assert total([{"tipo": "box", "largura": "1", "qtd": 2}]) == D("2926.00")


def test_erro_item_nao_entra_no_total():
    r = calcular_orcamento([{"tipo": "box", "largura": ""}, {"tipo": "box", "largura": "1"}])
    assert r["tem_erros"] and D(r["total"]) == D("1463.00")


def test_parse_num():
    assert parse_num("1.100,50") == D("1100.50") and parse_num("1,9") == D("1.9") and parse_num("") is None


def test_aviso_box_alto():
    assert calcular_item({"tipo": "box", "largura": "1", "altura": "2,2"})["avisos"]


def test_engenharia_pequena_respeita_o_minimo_de_350():
    assert total([{"tipo": "engenharia", "largura": "0,3", "altura": "0,3"}]) == D("700.00")
    assert total([{"tipo": "engenharia", "largura": "1", "altura": "1"}]) == D("1144.00")


def test_nome_exibido_vai_para_o_pdf():
    import pdf_orcamento as P
    r = calcular_orcamento([{"tipo": "engenharia", "largura": "1", "altura": "2", "nome_exibido": "Porta da sala"}], 10)
    it = P.itens_para_pdf(r["itens"], r["total"])
    assert it[0]["servico"].startswith("Porta da sala — 1,00 × 2,00 m")
