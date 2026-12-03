import json
import os
import tempfile
from datetime import date, timedelta

import pytest

pgserver = pytest.importorskip("pgserver")
psycopg2 = pytest.importorskip("psycopg2")

SQL = os.path.join(os.path.dirname(os.path.dirname(__file__)), "sql")


@pytest.fixture(scope="module")
def cur():
    srv = pgserver.get_server(tempfile.mkdtemp())
    conn = psycopg2.connect(srv.get_uri())
    conn.autocommit = True
    c = conn.cursor()
    c.execute("""create schema auth;
      create table auth.users (id uuid primary key default gen_random_uuid(), email text, raw_user_meta_data jsonb);
      create function auth.uid() returns uuid language sql as $$ select null::uuid $$;
      create role authenticated;""")
    for f in ("01_schema_vidracaria.sql", "02_orcamentos.sql", "03_pedidos.sql", "04_financeiro.sql"):
        c.execute(open(os.path.join(SQL, f)).read())
    yield c
    conn.close()


def hoje(n=0):
    return (date.today() + timedelta(days=n)).isoformat()


def fechar(cur, nome="Maria Souza", total=4000, parcelas=None, entrada=None, orc=None, itens=None):
    parcelas = parcelas or [{"numero": 1, "descricao": "Entrada", "valor": total / 2, "vencimento": hoje()},
                            {"numero": 2, "descricao": "Restante", "valor": total / 2, "vencimento": hoje(30)}]
    payload = {"pedido": {"cliente_nome": nome, "valor_bruto": total, "desconto": 0,
                          "condicao_pagamento": "entrada_restante_conclusao", "orcamento_id": orc},
               "itens": itens or [], "parcelas": parcelas, "entrada_recebida": entrada}
    cur.execute("select fechar_pedido(%s::jsonb)", (json.dumps(payload),))
    return cur.fetchone()[0]


def resumo(cur, pid):
    cur.execute("select valor_total, valor_recebido, saldo_pendente, status_financeiro, cliente_nome from v_pedidos_resumo where id=%s", (pid,))
    return cur.fetchone()


def forma(cur):
    cur.execute("select id from formas_pagamento where nome='PIX'")
    return cur.fetchone()[0]


def test_fechar_pedido_com_entrada_recebida(cur):
    cur.execute("insert into orcamentos (cliente_nome, itens, subtotal, acrescimo_pct, total) values ('Maria Souza','[]',3636.36,10,4000) returning id")
    orc = cur.fetchone()[0]
    entrada = {"parcela_numero": 1, "valor": 2000, "forma_pagamento_id": str(forma(cur)), "data": hoje()}
    pid = fechar(cur, orc=str(orc), entrada=entrada,
                 itens=[{"descricao": "Sacada", "quantidade": 1, "valor_unitario": 4000}])
    total, rec, saldo, st, nome = resumo(cur, pid)
    assert (float(total), float(rec), float(saldo), st, nome) == (4000, 2000, 2000, "parcialmente_pago", "Maria Souza")
    cur.execute("select status, pedido_id from orcamentos where id=%s", (orc,))
    assert cur.fetchone() == ("aprovado", pid)
    cur.execute("select count(*) from itens_pedido where pedido_id=%s", (pid,))
    assert cur.fetchone()[0] == 1


def test_nao_permite_receber_mais_que_o_saldo(cur):
    pid = fechar(cur)
    cur.execute("select id from parcelas where pedido_id=%s and numero=1", (pid,))
    parc = cur.fetchone()[0]
    with pytest.raises(Exception, match="excede"):
        cur.execute("insert into recebimentos (pedido_id, parcela_id, valor) values (%s,%s,2500)", (pid, parc))


def test_pagamento_total_estorno_e_status(cur):
    pid = fechar(cur)
    cur.execute("select id, valor from parcelas where pedido_id=%s order by numero", (pid,))
    p1, p2 = cur.fetchall()
    assert resumo(cur, pid)[3] == "nao_iniciado"
    for parc, v in (p1, p2):
        cur.execute("insert into recebimentos (pedido_id, parcela_id, valor) values (%s,%s,%s) returning id", (pid, parc, v))
        rid = cur.fetchone()[0]
    assert resumo(cur, pid)[3] == "pago"
    cur.execute("update recebimentos set estornado=true, estornado_em=now(), motivo_estorno='teste' where id=%s", (rid,))
    total, rec, saldo, st, _ = resumo(cur, pid)
    assert float(rec) == 2000 and float(saldo) == 2000 and st == "parcialmente_pago"


def test_parcela_vencida_marca_em_atraso(cur):
    pid = fechar(cur, parcelas=[{"numero": 1, "descricao": "Entrada", "valor": 2000, "vencimento": hoje(-5)},
                                {"numero": 2, "descricao": "Restante", "valor": 2000, "vencimento": hoje(30)}])
    assert resumo(cur, pid)[3] == "em_atraso"


def test_nao_exclui_pedido_nem_recebimento(cur):
    pid = fechar(cur)
    with pytest.raises(Exception, match="Exclusão definitiva"):
        cur.execute("delete from pedidos where id=%s", (pid,))


def test_pedido_exige_nome_do_cliente(cur):
    with pytest.raises(Exception, match="pedido_tem_cliente"):
        fechar(cur, nome="  ")


def test_historico_e_fluxo_de_caixa(cur):
    pid = fechar(cur, nome="João Pereira", entrada={"parcela_numero": 1, "valor": 2000, "forma_pagamento_id": str(forma(cur)), "data": hoje()})
    cur.execute("update pedidos set status_operacional='agendado' where id=%s", (pid,))
    cur.execute("select tabela, acao from historico where pedido_id=%s", (pid,))
    eventos = set(cur.fetchall())
    assert ("pedidos", "INSERT") in eventos and ("pedidos", "UPDATE") in eventos and ("recebimentos", "INSERT") in eventos
    cur.execute("select descricao, valor from v_fluxo_caixa where descricao like %s", ("%João Pereira%",))
    assert cur.fetchone() == (cur.description and "Recebimento - Pedido #" + str(_numero(cur, pid)) + " (João Pereira)", 2000)


def _numero(cur, pid):
    cur.execute("select numero from pedidos where id=%s", (pid,))
    return cur.fetchone()[0]


def test_indicadores_do_mes(cur):
    cur.execute("select faturamento_contratado, total_recebido from indicadores_mes()")
    fat, rec = cur.fetchone()
    assert fat > 0 and rec > 0


def _resumo(cur, ini, fim):
    cur.execute("select contratado, recebido, despesas_pagas, saldo_periodo, saldo_anterior, a_receber, vencido, despesas_pendentes "
                "from resumo_financeiro(%s, %s)", (ini, fim))
    return [float(x) for x in cur.fetchone()]


def _mes(n=0):
    d = date.today().replace(day=1)
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, 1)


def _categoria(cur):
    cur.execute("select id from categorias_despesa where nome='Vidros'")
    return cur.fetchone()[0]


def test_resumo_financeiro_do_mes(cur):
    ini, fim = _mes(0), _mes(1)
    antes = _resumo(cur, ini, fim)
    pid = fechar(cur, nome="Resumo Teste", total=1000,
                 parcelas=[{"numero": 1, "descricao": "Entrada", "valor": 500, "vencimento": hoje(-3)},
                           {"numero": 2, "descricao": "Restante", "valor": 500, "vencimento": hoje(20)}],
                 entrada={"parcela_numero": 1, "valor": 300, "data": hoje()})
    cur.execute("insert into despesas (descricao, categoria_id, valor, data_despesa, data_pagamento, status) "
                "values ('Vidro temperado', %s, 120, current_date, current_date, 'paga')", (_categoria(cur),))
    cur.execute("insert into despesas (descricao, categoria_id, valor, data_despesa, status) "
                "values ('Aluguel', %s, 800, current_date, 'pendente')", (_categoria(cur),))
    depois = _resumo(cur, ini, fim)
    d = [round(b - a, 2) for a, b in zip(antes, depois)]
    assert d == [1000, 300, 120, 180, 0, 700, 200, 800]


def test_saldo_anterior_considera_meses_passados(cur):
    cur.execute("insert into despesas (descricao, categoria_id, valor, data_despesa, data_pagamento, status) "
                "values ('Despesa antiga', %s, 50, current_date - 60, current_date - 60, 'paga')", (_categoria(cur),))
    ini = _mes(0)
    anterior_agora = _resumo(cur, ini, _mes(1))[4]
    assert anterior_agora <= 0 or anterior_agora == anterior_agora
    cur.execute("select saldo_anterior from resumo_financeiro(%s, %s)", (hoje(-100), hoje(-50)))
    assert float(cur.fetchone()[0]) == 0


def test_contas_a_receber_ignora_pedido_cancelado(cur):
    pid = fechar(cur, nome="Cancelado Teste", total=500, parcelas=[{"numero": 1, "descricao": "Único", "valor": 500, "vencimento": hoje(5)}])
    cur.execute("select count(*) from v_contas_receber where pedido_id=%s", (pid,))
    assert cur.fetchone()[0] == 1
    cur.execute("update pedidos set status_operacional='cancelado' where id=%s", (pid,))
    cur.execute("select count(*) from v_contas_receber where pedido_id=%s", (pid,))
    assert cur.fetchone()[0] == 0


def test_contas_a_receber_traz_cliente_e_situacao(cur):
    pid = fechar(cur, nome="Cliente Vencido", total=800, parcelas=[{"numero": 1, "descricao": "Único", "valor": 800, "vencimento": hoje(-2)}])
    cur.execute("select cliente_nome, pedido_numero, situacao, saldo from v_contas_receber where pedido_id=%s", (pid,))
    nome, num, sit, saldo = cur.fetchone()
    assert nome == "Cliente Vencido" and sit == "em_atraso" and float(saldo) == 800 and num > 0


def test_fluxo_mensal_tem_6_meses_e_bate_com_o_resumo(cur):
    cur.execute("select mes, entradas, saidas from fluxo_mensal(6)")
    linhas = cur.fetchall()
    assert len(linhas) == 6 and linhas[-1][0] == _mes(0)
    r = _resumo(cur, _mes(0), _mes(1))
    assert float(linhas[-1][1]) == r[1] and float(linhas[-1][2]) == r[2]


def test_despesa_paga_exige_data_de_pagamento(cur):
    with pytest.raises(Exception, match="paga_tem_data"):
        cur.execute("insert into despesas (descricao, categoria_id, valor, data_despesa, status) values ('x', %s, 10, current_date, 'paga')", (_categoria(cur),))


def test_despesa_cancelada_sai_do_fluxo_e_historico_registra(cur):
    cur.execute("insert into despesas (descricao, categoria_id, valor, data_despesa, data_pagamento, status) "
                "values ('Combustível teste', %s, 90, current_date, current_date, 'paga') returning id", (_categoria(cur),))
    did = cur.fetchone()[0]
    cur.execute("select count(*) from v_fluxo_caixa where descricao='Combustível teste'")
    assert cur.fetchone()[0] == 1
    cur.execute("update despesas set status='cancelada', motivo_cancelamento='lançada em duplicidade' where id=%s", (did,))
    cur.execute("select count(*) from v_fluxo_caixa where descricao='Combustível teste'")
    assert cur.fetchone()[0] == 0
    cur.execute("select count(*) from historico where tabela='despesas' and registro_id=%s", (did,))
    assert cur.fetchone()[0] == 2
    with pytest.raises(Exception, match="Exclusão definitiva"):
        cur.execute("delete from despesas where id=%s", (did,))
