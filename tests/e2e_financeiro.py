import os, sys
from datetime import date, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import montar, ok

H = montar()
A, c, q, cur, forma, cat, cat_al = H.A, H.c, H.q, H.cur, H.forma, H.cat, H.cat_aluguel
hoje = date.today()
d = lambda n: (hoje + timedelta(days=n)).isoformat()
mes = hoje.strftime("%Y-%m")


def pedido(nome, bruto, cond, entrada, recebido, fechamento, previsao, n=""):
    f = {"cliente_nome": nome, "valor_bruto": bruto, "condicao_pagamento": cond, "entrada": entrada,
         "data_fechamento": fechamento, "data_prevista": previsao, "n_parcelas": n}
    if recebido:
        f.update(recebido_agora="1", forma_pagamento_id=forma, data_recebimento=hoje.isoformat())
    r = c.post("/pedidos/novo", data=f)
    assert r.status_code == 302, r.get_data(as_text=True)[:300]
    return r.headers["Location"].rsplit("/", 1)[-1]


pa = pedido("Maria Souza", "4.000,00", "entrada_restante_conclusao", "2000", True, hoje.isoformat(), d(20))
pb = pedido("Paula Rocha", "1.380,00", "entrada_restante_conclusao", "690", False, d(-40), d(-10))

h = c.get(f"/financeiro?aba=visao&mes={mes}").get_data(as_text=True)
ok("Saldo do período" in h and "R$ 2.000,00" in h, "visão geral: saldo do período e recebido do mês")
r = q("select * from resumo_financeiro(%s,%s)", (hoje.replace(day=1).isoformat(), (hoje.replace(day=1) + timedelta(days=32)).replace(day=1).isoformat()))[0]
ok(r["vencido"] == 1380 and r["a_receber"] == 3380 and r["recebido"] == 2000, f"resumo no banco: vencido {r['vencido']}, a receber {r['a_receber']}")

h = c.get("/financeiro?aba=receber").get_data(as_text=True)
ok("Maria Souza" in h and "Paula Rocha" in h and "Em atraso" in h, "contas a receber lista as pendentes")
h = c.get("/financeiro?aba=receber&sit=em_atraso").get_data(as_text=True)
ok("Paula Rocha" in h and "Maria Souza" not in h, "filtro 'em atraso' mostra só quem está atrasado")
ok("Maria Souza" in c.get("/financeiro?aba=receber&q=mari").get_data(as_text=True) and "Paula Rocha" not in c.get("/financeiro?aba=receber&q=mari").get_data(as_text=True), "busca por cliente")

parc = q("select id from v_parcelas where pedido_id=%s and numero=1", (pb,))[0]["id"]
resp = c.post(f"/pedidos/{pb}/receber", data={"voltar": "financeiro", "parcela_id": parc, "valor": "9999,00", "data": d(0)})
ok(resp.status_code == 302 and "/financeiro" in resp.headers["Location"], "receber pela tela do financeiro volta para o financeiro")
ok("excede" in c.get(resp.headers["Location"]).get_data(as_text=True), "valor acima do saldo é bloqueado com mensagem")
resp = c.post(f"/pedidos/{pb}/receber", data={"voltar": "financeiro", "parcela_id": parc, "valor": "690,00", "data": d(0), "forma_pagamento_id": forma})
ok("Recebimento registrado" in c.get(resp.headers["Location"]).get_data(as_text=True), "recebimento registrado direto em contas a receber")
sit = q("select situacao from v_parcelas where id=%s", (parc,))[0]["situacao"]
ok(sit == "paga", f"parcela virou {sit}")
ok("Paula Rocha" in c.get("/financeiro?aba=receber&sit=pagas").get_data(as_text=True), "aba 'pagas' mostra a parcela quitada")

r = c.post("/despesas/nova", data={"descricao": "Vidro temperado 8mm", "categoria_id": cat, "valor": "300,00", "situacao": "paga",
                                   "forma_pagamento_id": forma, "data_despesa": d(0), "fornecedor": "Vidraçaria Sul"})
ok(r.status_code == 302, "despesa paga registrada")
r = c.post("/despesas/nova", data={"descricao": "Aluguel da oficina", "categoria_id": cat_al, "valor": "1.500,00", "situacao": "pendente",
                                   "data_despesa": d(0), "recorrente": "1", "repetir": "3"})
ok(r.status_code == 302, "despesa recorrente registrada")
ok(len(q("select 1 from despesas where descricao='Aluguel da oficina'")) == 3, "recorrente gerou 3 meses")
bad = c.post("/despesas/nova", data={"descricao": "x", "categoria_id": "", "valor": "10"})
ok(bad.status_code == 200 and "categoria" in bad.get_data(as_text=True).lower(), "despesa sem categoria mostra erro")

h = c.get(f"/financeiro?aba=despesas&mes={mes}").get_data(as_text=True)
ok("Vidro temperado" in h and "Aluguel da oficina" in h and "A pagar" in h, "lista de despesas do mês")
ok("Aluguel da oficina" not in c.get(f"/financeiro?aba=despesas&mes={mes}&st=paga").get_data(as_text=True), "filtro por status")
al = q("select id from despesas where descricao='Aluguel da oficina' order by data_despesa")
c.post(f"/despesas/{al[0]['id']}/pagar", data={"data_pagamento": d(0), "forma_pagamento_id": forma})
ok(q("select status from despesas where id=%s", (al[0]["id"],))[0]["status"] == "paga", "marcar como paga")
c.post(f"/despesas/{al[2]['id']}/cancelar", data={"motivo": "contrato encerrado"})
ok(q("select status, motivo_cancelamento m from despesas where id=%s", (al[2]["id"],))[0] == {"status": "cancelada", "m": "contrato encerrado"}, "cancelamento guarda o motivo")
ok(c.get(f"/despesas/{al[2]['id']}/editar").status_code == 302, "despesa cancelada não pode ser editada")
c.post(f"/despesas/{al[1]['id']}/editar", data={"descricao": "Aluguel da oficina", "categoria_id": cat_al, "valor": "1.650,00", "data_despesa": q("select data_despesa x from despesas where id=%s", (al[1]["id"],))[0]["x"]})
ok(float(q("select valor from despesas where id=%s", (al[1]["id"],))[0]["valor"]) == 1650, "edição de valor")
ok(len(q("select 1 from historico where tabela='despesas' and registro_id=%s", (al[1]["id"],))) == 2, "edição fica no histórico")

h = c.get(f"/financeiro?aba=fluxo&mes={mes}").get_data(as_text=True)
ok("Recebimento - Pedido" in h and "Vidro temperado 8mm" in h and "Aluguel da oficina" in h, "fluxo mostra entradas e saídas")
ok("Aluguel da oficina" not in c.get(f"/financeiro?aba=fluxo&mes={mes}&cat=Recebimentos").get_data(as_text=True), "fluxo filtrado por categoria")
r = q("select * from resumo_financeiro(%s,%s)", (hoje.replace(day=1).isoformat(), (hoje.replace(day=1) + timedelta(days=32)).replace(day=1).isoformat()))[0]
ok(r["recebido"] == 2690 and r["despesas_pagas"] == 1800 and r["saldo_periodo"] == 890, f"saldo do período = {r['saldo_periodo']} (2690 entradas - 1800 saídas)")
saldo_final = q("select saldo_acumulado from v_fluxo_caixa order by data desc, tipo desc, id desc limit 1")[0]["saldo_acumulado"]
ok(abs(saldo_final - (r["saldo_anterior"] + r["saldo_periodo"])) < 0.01, "saldo acumulado do fluxo bate com o resumo")
ok(len(q("select * from fluxo_mensal(6)")) == 6, "série mensal do gráfico")

ok(all(c.get(u).status_code == 200 for u in ("/financeiro?mes=2026-13", "/financeiro?mes=abc&aba=fluxo", "/financeiro?aba=xyz", "/despesas/nova", "/dashboard", "/pedidos")), "telas abrem com parâmetros inválidos")
ok(c.get("/despesas/xyz/editar").status_code == 404, "id inválido -> 404")
print("TUDO OK")
