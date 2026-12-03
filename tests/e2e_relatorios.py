import os, sys
from datetime import date, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import montar, ok

H = montar(); A, c, q, cur, forma, cat = H.A, H.c, H.q, H.cur, H.forma, H.cat
hoje = date.today(); d = lambda n: (hoje + timedelta(days=n)).isoformat()
cat_of = lambda nome: q("select id from categorias_despesa where nome=%s", (nome,))[0]["id"]

def pedido(nome, bruto, cond, entrada, recebido, fech, prev, desconto=""):
    f = {"cliente_nome": nome, "valor_bruto": bruto, "desconto": desconto, "condicao_pagamento": cond, "entrada": entrada,
         "data_fechamento": fech, "data_prevista": prev}
    if recebido: f.update(recebido_agora="1", forma_pagamento_id=forma, data_recebimento=hoje.isoformat())
    return c.post("/pedidos/novo", data=f).headers["Location"].rsplit("/", 1)[-1]

pa = pedido("Maria Souza", "4.000,00", "entrada_restante_conclusao", "2000", True, hoje.isoformat(), d(20))
c.post(f"/pedidos/{pa}/status", data={"status_operacional": "concluido"})
pb = pedido("Paula Rocha", "1.380,00", "entrada_restante_conclusao", "690", False, d(-60), d(-30))
c.post(f"/pedidos/{pb}/status", data={"status_operacional": "em_andamento", "data_prevista": d(-30)})
pc = pedido("Carlos Mendes", "8.900,00", "integral", "", False, d(-3), d(10))
c.post(f"/pedidos/{pc}/status", data={"status_operacional": "agendado"})
pedido("Ana Lima", "2.000,00", "integral", "", False, hoje.isoformat(), d(15), desconto="900")

primeiro = hoje.replace(day=1); mes_passado = primeiro - timedelta(days=5)
def desp(desc, categoria, valor, pago, status="paga"):
    cur.execute("insert into despesas (descricao, categoria_id, valor, data_despesa, data_pagamento, status) values (%s,%s,%s,%s,%s,%s)",
                (desc, cat_of(categoria), valor, pago or hoje, pago if status == "paga" else None, status))
desp("Vidro", "Vidros", 3000, hoje); desp("Diesel", "Combustível", 800, hoje); desp("Diesel ant.", "Combustível", 300, mes_passado)
desp("Diversos", "Outros gastos", 1500, hoje); desp("Aluguel atrasado", "Aluguel", 1200, None, "pendente")
cur.execute("update despesas set data_despesa = current_date - 10 where descricao='Aluguel atrasado'")

mes = hoje.strftime("%Y-%m")
h = c.get(f"/relatorios?aba=resumo&mes={mes}").get_data(as_text=True)
for trecho, msg in [("em atraso", "alerta de valor em atraso"), ("sem pagamento total", "serviço concluído sem pagamento total"),
                    ("sem nenhum recebimento", "pedidos em produção sem entrada"), ("Saiu mais dinheiro do que entrou", "saiu mais do que entrou"),
                    ("Combustível subiu", "categoria que subiu"), ("Outros gastos", "muito em 'Outros gastos'"),
                    ("a pagar com data vencida", "despesa a pagar vencida"), ("Descontos de", "descontos dados")]:
    ok(trecho in h, f"insight: {msg}")
g = q("select relatorio_geral(%s,%s,12) r", (primeiro.isoformat(), (primeiro + timedelta(days=32)).replace(day=1).isoformat()))[0]["r"]
_dbg = ("  números:", {"vencido": g["vencido"]["valor"], "conc_pend": g["concluidos_pendentes"]["valor"], "sem_receb": g["sem_recebimento"]["qtd"], "desp_pagas": g["despesas_pagas"]})
ok(g["vencido"]["valor"] == 10280 and g["concluidos_pendentes"]["valor"] == 2000 and g["sem_recebimento"]["qtd"] == 2 and g["despesas_pagas"] == 5300, "números do banco batem")
_dbg2 = ("  números 2:", {"meses": len(g["mensal"]), "atrasados": g["servicos_atrasados"], "devedores": [x["cliente"] for x in g["devedores"]]})
ok(len(g["mensal"]) == 12 and g["servicos_atrasados"] == 1 and len(g["devedores"]) == 2, "série de 12 meses, atrasos e devedores")
ok(all(c.get(f"/relatorios?aba={a}&mes={mes}").status_code == 200 for a in ("dinheiro", "receber", "servicos")), "as 4 abas abrem")
ok("31 a 60 dias" in c.get("/relatorios?aba=receber").get_data(as_text=True) and "Paula Rocha" in c.get("/relatorios?aba=receber").get_data(as_text=True), "receber: tempo parado e devedores")
ok(all(c.get(u).status_code == 200 for u in ("/relatorios?mes=abc", "/relatorios?aba=xyz", "/relatorios?mes=2020-01")), "parâmetros inválidos e mês sem dados")
print("TUDO OK")

import threading, time
threading.Thread(target=lambda: A.app.run(port=5058, use_reloader=False, threaded=False), daemon=True).start(); time.sleep(1.2)
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b = pw.chromium.launch(); pg = b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    pg.goto("http://localhost:5058/relatorios?aba=resumo"); pg.wait_for_timeout(500); pg.screenshot(path="/tmp/rel_resumo.png", full_page=True)
    pg.goto("http://localhost:5058/relatorios?aba=dinheiro"); pg.wait_for_timeout(500); pg.screenshot(path="/tmp/rel_dinheiro.png", full_page=True)
    b.close()
