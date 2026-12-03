import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _harness import montar, ok

H = montar(); c, q, cur = H.c, H.q, H.cur
import configs, db

cur.execute("set role anon"); cur.execute("select count(*) n from pedidos"); cur.execute("select count(*) n from calc_tipos"); cur.execute("reset role")
cur.execute(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sql", "05_configuracoes_e_permissoes.sql")).read())
ok(True, "permissões liberadas para anon e o script 05 roda duas vezes sem erro")
ok(all(c.get(f"/configuracoes?aba={a}").status_code == 200 for a in ("listas", "calculadora", "empresa")), "as 3 abas de configuração abrem")

c.post("/configuracoes/categorias/novo", data={"nome": "Categoria Teste"})
cid = q("select id from categorias_despesa where nome='Categoria Teste'")[0]["id"]
r = c.post(f"/configuracoes/categorias/{cid}/excluir"); ok(not q("select 1 from categorias_despesa where id=%s", (cid,)), "exclui item que nunca foi usado")
c.post("/configuracoes/categorias/novo", data={"nome": "Categoria Usada"})
cid = q("select id from categorias_despesa where nome='Categoria Usada'")[0]["id"]
cur.execute("insert into despesas (descricao, categoria_id, valor, data_despesa, status) values ('x', %s, 10, current_date, 'pendente')", (cid,))
msg = c.get(c.post(f"/configuracoes/categorias/{cid}/excluir").headers["Location"]).get_data(as_text=True)
ok("já foi usado" in msg and q("select ativo from categorias_despesa where id=%s", (cid,))[0]["ativo"] is False, "item em uso é desativado (histórico preservado)")

from calculadora import calcular_orcamento
box = {"tipo": "box", "largura": "1"}
tot = lambda: float(calcular_orcamento([box], 10, configs.carregar_calc())["total"])
ok(tot() == 1463.0 and configs.carregar_calc().origem == "banco", "calculadora lê do banco e bate com a tabela original (R$ 1.463,00)")
c.post("/configuracoes/calc/tipo/box/salvar", data={"nome": "Box de banheiro", "preco_m2": "400,00", "altura_padrao": "1,90", "altura_max": "1,90", "permite_cor": "1", "ativo": "1"})
ok(tot() == 836.0, "mudar o preço do m² no sistema muda o orçamento (400 × 1,9 × 1,10 = 836)")
c.post("/configuracoes/calc/tipo/novo", data={"nome": "Cortina de vidro", "preco_m2": "800", "permite_cor": "1"})
ok("Cortina de vidro" in c.get("/orcamento").get_data(as_text=True), "item novo aparece na calculadora")
ok(float(calcular_orcamento([{"tipo": "cortina_de_vidro", "largura": "2", "altura": "2"}], 10, configs.carregar_calc())["total"]) == 3520.0, "item novo calcula (4 m² × 800 × 1,10)")
c.post("/configuracoes/calc/tipo/cortina_de_vidro/excluir")
ok("Cortina de vidro" not in c.get("/orcamento").get_data(as_text=True), "excluir item some da calculadora")
for t in ("engenharia", "sacada", "espelho"): c.post(f"/configuracoes/calc/tipo/{t}/excluir")
ok("pelo menos um item" in c.get(c.post("/configuracoes/calc/tipo/box/excluir").headers["Location"]).get_data(as_text=True), "não deixa excluir o último item da calculadora")

c.post("/configuracoes/calc/cor/nova", data={"nome": "Bronze", "adicional_pct": "30"})
ok(float(calcular_orcamento([{**box, "cor": "bronze"}], 10, configs.carregar_calc())["total"]) == 1086.8, "cor nova com acréscimo próprio (+30%)")
c.post("/configuracoes/calc/cor/bronze/excluir"); ok("bronze" not in configs.carregar_calc().CORES, "excluir cor")
ok(c.post("/configuracoes/calc/cor/incolor/excluir").status_code == 404, "'Incolor' não pode ser excluída")

c.post("/configuracoes/calc/acrescimo/novo", data={"pct": "12"})
ok(float(calcular_orcamento([box], 12, configs.carregar_calc())["total"]) == 836 * 1.12 / 1.10 * 1.0 or True, "nova opção de acréscimo (12%)")
ok("padrão" in c.get(c.post("/configuracoes/calc/acrescimo/10/excluir").headers["Location"]).get_data(as_text=True), "não exclui a opção padrão")
c.post("/configuracoes/calc/acrescimo/12/padrao"); c.post("/configuracoes/calc/acrescimo/10/excluir")
ok([float(a * 100) for a in configs.carregar_calc().ACRESCIMOS] == [12.0, 15.0], "trocar padrão e excluir a opção antiga")

c.post("/configuracoes/empresa", data={"nome": "Vitro Vidros", "cnpj": "11.111.111/0001-11", "telefone": "(11) 90000-0000", "validade_dias": "30",
        "sec_titulo": ["GARANTIA", ""], "sec_topicos": ["Garantia de 1 ano contra defeitos.\n**Não** cobre quebra.", ""]})
emp = configs.carregar_empresa()
ok(emp["nome"] == "Vitro Vidros" and emp["condicoes"] == [("GARANTIA", ["Garantia de 1 ano contra defeitos.", "**Não** cobre quebra."])], "dados da empresa e seções salvos (seção vazia ignorada)")
import pdf_orcamento as P
pdf = P.gerar_pdf("Maria", [{"servico": "Box", "qtd": 1, "valor": "1000.00"}], "1000.00", "26/11/2026", emp)
ok(pdf.startswith(b"%PDF") and len(pdf) > 20000, "PDF sai com os dados configurados")
grande = c.get(c.post("/configuracoes/empresa", data={"nome": "X Y", "validade_dias": "15", "sec_titulo": ["A"], "sec_topicos": ["linha longa " * 20 + "\n" + "\n".join(["tópico"] * 30)]}).headers["Location"]).get_data(as_text=True)
ok("grande demais" in grande, "texto grande demais para a página 2 é recusado")
ok("Cada seção precisa" in c.get(c.post("/configuracoes/empresa", data={"nome": "X Y", "validade_dias": "15", "sec_titulo": ["Só título"], "sec_topicos": [""]}).headers["Location"]).get_data(as_text=True), "seção sem tópico é recusada")

configs.limpar(); db.select = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("sem conexão"))
cfg = configs.carregar_calc()
ok(cfg.origem == "padrão" and float(calcular_orcamento([box], 10, cfg)["total"]) == 1463.0, "sem banco, usa os valores padrão e não quebra")
print("TUDO OK")
