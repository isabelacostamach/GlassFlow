import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from datetime import date
from urllib.parse import parse_qs, urlparse
import pytest
import agenda_logic as A

PED = "11111111-1111-1111-1111-111111111111"


def ok(**kw):
    base = {"tipo": "instalacao", "data": "2026-12-03", "cliente_nome": "  Maria   Souza "}
    dados, erro = A.validar_agendamento({**base, **kw})
    assert erro is None, erro
    return dados


def err(**kw):
    base = {"tipo": "instalacao", "data": "2026-12-03", "cliente_nome": "Maria"}
    dados, erro = A.validar_agendamento({**base, **kw})
    assert dados is None
    return erro


def test_agendamento_valido_limpa_texto_e_vazios():
    d = ok(hora_inicio="08:00", hora_fim="10:30", endereco=" Rua A,  10 ", observacoes="", pedido_id=PED)
    assert d["cliente_nome"] == "Maria Souza" and d["endereco"] == "Rua A, 10"
    assert d["hora_inicio"] == "08:00" and d["hora_fim"] == "10:30" and d["observacoes"] is None
    assert d["pedido_id"] == PED and d["tecnico_id"] is None and "status" not in d


def test_hora_aceita_formato_do_banco():
    assert ok(hora_inicio="08:00:00")["hora_inicio"] == "08:00"


def test_sem_horario_e_permitido_dia_inteiro():
    d = ok()
    assert d["hora_inicio"] is None and d["hora_fim"] is None


@pytest.mark.parametrize("campos,trecho", [
    ({"tipo": "xyz"}, "tipo"), ({"data": ""}, "data"), ({"data": "03/12/2026"}, "Data inválida"),
    ({"hora_inicio": "25:00"}, "Hora inválida"), ({"hora_fim": "10:00"}, "início"),
    ({"hora_inicio": "10:00", "hora_fim": "09:00"}, "depois"), ({"hora_inicio": "10:00", "hora_fim": "10:00"}, "depois"),
    ({"cliente_nome": "  "}, "cliente, o pedido ou um título"),
])
def test_erros(campos, trecho):
    assert trecho.lower() in err(**campos).lower()


def test_pedido_ou_titulo_bastam_sem_cliente():
    assert ok(cliente_nome="", pedido_id=PED)["pedido_id"] == PED
    assert ok(cliente_nome="", titulo="Reunião")["titulo"] == "Reunião"


def test_status_so_entra_se_valido():
    assert ok(status="confirmado")["status"] == "confirmado"
    assert "status" not in ok(status="qualquer")


def test_agrupar_por_dia_ordena_e_marca_hoje():
    linhas = [{"data": "2026-11-30"}, {"data": "2026-11-29"}, {"data": "2026-11-30"}]
    g = A.agrupar_por_dia(sorted(linhas, key=lambda x: x["data"]), date(2026, 11, 29))
    assert [x["data"] for x in g] == ["2026-11-29", "2026-11-30"]
    assert g[0]["hoje"] and not g[1]["hoje"] and len(g[1]["itens"]) == 2
    assert g[0]["rotulo"] == "Domingo, 29"


def test_embed_url_modo_invalido_vira_mes():
    q = parse_qs(urlparse(A.embed_url("agenda.demo@example.com", "xx")).query)
    assert q["mode"] == ["MONTH"] and q["src"] == ["agenda.demo@example.com"] and q["ctz"] == ["America/Sao_Paulo"]
    assert parse_qs(urlparse(A.embed_url("a@b.c", "AGENDA")).query)["mode"] == ["AGENDA"]


def test_link_google_com_horario_sem_fim_dura_1h():
    a = {"tipo": "instalacao", "data": "2026-12-03", "hora_inicio": "08:00:00", "cliente_nome": "Maria",
         "endereco": "Rua A, 10", "observacoes": "Levar escada"}
    q = parse_qs(urlparse(A.link_google(a, "cal@x.com", 128)).query)
    assert q["dates"] == ["20261203T080000/20261203T090000"]
    assert q["text"] == ["Instalação - Maria"] and q["location"] == ["Rua A, 10"] and q["src"] == ["cal@x.com"]
    assert q["details"] == ["Pedido #128\nLevar escada"]


def test_link_google_dia_inteiro_vira_o_mes():
    a = {"tipo": "medicao", "data": "2026-12-31", "cliente_nome": "João"}
    assert parse_qs(urlparse(A.link_google(a, "c")).query)["dates"] == ["20261231/20270101"]
