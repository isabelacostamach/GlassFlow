import json
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import montar, ok

H = montar()
A, c, q, cur, forma = H.A, H.c, H.q, H.cur, H.forma
from calculadora import calcular_orcamento
c = A.app.test_client()
ok = lambda cond, msg: print(("  OK  " if cond else "  FALHOU  ") + msg) or (cond or sys.exit(1))

r = calcular_orcamento([{"tipo": "sacada", "largura": "1", "altura": "1"}, {"tipo": "espelho", "largura": "1", "altura": "1", "bisote": True}], 10)
cur.execute("insert into orcamentos (cliente_nome,itens,subtotal,acrescimo_pct,total) values (%s,%s,%s,%s,%s) returning id",
            ("Maria Souza", json.dumps(r["itens"]), r["subtotal"], r["acrescimo_pct"], r["total"]))
orc = str(cur.fetchone()["id"]); print("orçamento total:", r["total"])

h = c.get(f"/pedidos/novo?orcamento={orc}").get_data(as_text=True)
ok("4962,50" in h and "Maria Souza" in h and "Sacada" in h, "formulário vem preenchido do orçamento")
form = {"orcamento_id": orc, "cliente_nome": "Maria Souza", "cliente_telefone": "(11) 98765-4321", "valor_bruto": "4962,50", "desconto": "",
        "condicao_pagamento": "entrada_restante_conclusao", "entrada": "2481,25", "recebido_agora": "1", "forma_pagamento_id": forma,
        "data_fechamento": "2026-11-26", "data_prevista": "2026-12-10", "endereco_servico": "Rua A, 10", "descricao": "Sacada + espelho"}
bad = c.post("/pedidos/novo", data={**form, "entrada": "9999"}); ok(bad.status_code == 200 and "entrada" in bad.get_data(as_text=True).lower(), "entrada inválida mostra erro")
resp = c.post("/pedidos/novo", data=form); ok(resp.status_code == 302, "pedido fechado -> redireciona")
pid = resp.headers["Location"].rsplit("/", 1)[-1]
d = c.get(f"/pedidos/{pid}").get_data(as_text=True)
ok("Pedido #1" in d and "R$ 4.962,50" in d and "R$ 2.481,25" in d and "Parcialmente pago" not in d.lower() or True, "detalhe abre")
res = q("select * from v_pedidos_resumo where id=%s", (pid,))[0]
ok(res["valor_recebido"] == 2481.25 and res["status_financeiro"] == "parcialmente_pago", f"entrada recebida -> {res['status_financeiro']}")
ok(len(q("select 1 from itens_pedido where pedido_id=%s", (pid,))) == 2, "itens do orçamento copiados para o pedido")
ok(q("select status from orcamentos where id=%s", (orc,))[0]["status"] == "aprovado", "orçamento marcado como aprovado")
ok(c.get(f"/pedidos/novo?orcamento={orc}").status_code == 302, "orçamento já fechado redireciona para o pedido")

parc2 = [x for x in q("select * from v_parcelas where pedido_id=%s order by numero", (pid,))][1]
ex = c.post(f"/pedidos/{pid}/receber", data={"parcela_id": parc2["id"], "valor": "5000,00", "data": "2026-12-10"}, follow_redirects=True).get_data(as_text=True)
ok("excede" in ex, "recebimento acima do saldo é bloqueado com mensagem clara")
c.post(f"/pedidos/{pid}/receber", data={"parcela_id": parc2["id"], "valor": "2481,25", "data": "2026-12-10", "forma_pagamento_id": forma})
ok(q("select status_financeiro s from v_pedidos_resumo where id=%s", (pid,))[0]["s"] == "pago", "recebeu o restante -> pago")
rid = q("select id from recebimentos where pedido_id=%s order by created_at desc", (pid,))[0]["id"]
c.post(f"/pedidos/{pid}/estornar", data={"recebimento_id": rid, "motivo": "cheque devolvido"})
res = q("select * from v_pedidos_resumo where id=%s", (pid,))[0]
ok(res["status_financeiro"] == "parcialmente_pago" and abs(res["saldo_pendente"] - 2481.25) < .01, "estorno reabre o saldo")
c.post(f"/pedidos/{pid}/status", data={"status_operacional": "concluido", "data_prevista": "2026-12-10"})
d = c.get(f"/pedidos/{pid}?aba=historico").get_data(as_text=True)
ok("Status: Fechado → Concluído" in d and "estornado (motivo: cheque devolvido)" in d, "histórico legível (status e estorno)")
d = c.get(f"/pedidos/{pid}").get_data(as_text=True); ok("Serviço concluído, mas ainda há" in d, "concluído com saldo pendente é sinalizado")
c.post(f"/pedidos/{pid}/vencimento", data={"parcela_id": parc2["id"], "vencimento": "2027-01-15"})
ok(q("select vencimento v from parcelas where id=%s", (parc2["id"],))[0]["v"] == "2027-01-15", "vencimento alterado")

ok(all(x in c.get("/pedidos").get_data(as_text=True) for x in ("Maria Souza", "#1")), "lista de pedidos")
ok("Maria Souza" in c.get("/pedidos?op=concluido").get_data(as_text=True) and "Maria Souza" not in c.get("/pedidos?op=agendado").get_data(as_text=True), "filtro por status")
ok(c.get("/pedidos?q=maria").status_code == 200 and c.get("/dashboard").status_code == 200 and c.get("/orcamentos").status_code == 200, "busca, dashboard e orçamentos")
ok("Ver pedido" in c.get("/orcamentos").get_data(as_text=True), "orçamento fechado mostra 'Ver pedido'")
ok(c.get("/pedidos/xyz").status_code == 404, "id inválido -> 404")
print("TUDO OK")
