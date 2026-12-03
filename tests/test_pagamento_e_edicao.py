import copy
import os
import sys
import unittest
from datetime import date
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pagamento
import pedidos_logic as L

HOJE = date(2026, 11, 29)
PID = "11111111-1111-1111-1111-111111111111"
TIPO_ID = "22222222-2222-2222-2222-222222222222"
FORMA_ID = "33333333-3333-3333-3333-333333333333"
ORC_NOVO = "44444444-4444-4444-4444-444444444444"
ORC_VELHO = "55555555-5555-5555-5555-555555555555"
ORC_PEDIDO = "66666666-6666-6666-6666-666666666666"


def orcamento(oid, numero, entrada, pedido_id=None):
    item = {"indice": 0, "descricao": "Box 1,20 × 1,90 m", "titulo": "Box de banheiro", "nome_exibido": "",
            "medidas": "1,20 × 1,90 m", "extras": [], "valor": "798.00", "valor_unitario": "798.00", "qtd": 1}
    if entrada:
        item["entrada"] = {"tipo": "box", "largura": "1,2", "altura": "1,9", "qtd": 1, "cor": "incolor", "bisote": False}
    return {"id": oid, "numero": numero, "cliente_nome": "Carlos", "itens": [item], "subtotal": "798.00",
            "acrescimo_pct": "10.00", "total": "877.80", "status": "aberto", "observacoes": None,
            "pedido_id": pedido_id, "created_at": "2026-11-20T12:00:00Z"}


def parc(numero, valor, recebido=0, cancelada=False, venc="2026-12-01"):
    return {"id": f"aaaaaaaa-0000-0000-0000-00000000000{numero}", "pedido_id": PID, "numero": numero,
            "descricao": f"P{numero}", "valor": str(valor), "vencimento": venc, "cancelada": cancelada,
            "valor_recebido": str(recebido), "saldo": str(valor - recebido), "ultimo_recebimento": None,
            "situacao": "cancelada" if cancelada else ("paga" if recebido >= valor else "a_vencer")}


class RegrasDePagamento(unittest.TestCase):
    def form(self, **kw):
        f = {"rotulo_integral": "À vista", "rotulo_entrada_restante_conclusao": "Sinal + restante",
             "rotulo_parcelado": "Parcelado", "ativa_integral": "1", "ativa_entrada_restante_conclusao": "1",
             "ativa_parcelado": "1", "condicao_padrao": "integral", "dias_restante": "15", "max_parcelas": "6",
             "entrada_sugerida_pct": "30"}
        f.update(kw)
        return {k: v for k, v in f.items() if v is not None}

    def test_form_valido(self):
        d, erro = pagamento.validar_form(self.form())
        self.assertIsNone(erro)
        self.assertEqual((d["dias_restante"], d["max_parcelas"], d["entrada_sugerida_pct"]), (15, 6, 30))
        self.assertEqual(d["rotulos"]["integral"], "À vista")

    def test_form_erros(self):
        casos = [dict(ativa_integral=None, ativa_entrada_restante_conclusao=None, ativa_parcelado=None),
                 dict(ativa_integral=None),
                 dict(max_parcelas="1"), dict(max_parcelas="abc"), dict(entrada_sugerida_pct="100"),
                 dict(dias_restante="-1"), dict(rotulo_integral="x"),
                 dict(rotulo_parcelado="À VISTA")]
        for c in casos:
            d, erro = pagamento.validar_form(self.form(**c))
            self.assertIsNone(d, c)
            self.assertTrue(erro, c)

    def test_normalizar_corrige_lixo(self):
        r = pagamento.normalizar({"dias_restante": 9999, "max_parcelas": None, "condicoes_ativas": ["x"],
                                  "condicao_padrao": "parcelado", "rotulos": {"integral": "  "}})
        self.assertEqual(r["dias_restante"], 30)
        self.assertEqual(r["max_parcelas"], 12)
        self.assertEqual(r["rotulos"]["integral"], "Pagamento integral")
        self.assertEqual(r["condicoes_ativas"], list(pagamento.CONDICOES))

    def test_padrao_cai_para_primeira_ativa(self):
        r = pagamento.normalizar({"condicoes_ativas": ["parcelado"], "condicao_padrao": "integral"})
        self.assertEqual(r["condicao_padrao"], "parcelado")
        self.assertEqual(list(pagamento.condicoes_ativas(r)), ["parcelado"])

    def test_pedido_usa_regras(self):
        regras = pagamento.normalizar({"dias_restante": 10, "max_parcelas": 4})
        base = {"cliente_nome": "Ana", "valor_bruto": "1000", "condicao_pagamento": "entrada_restante_conclusao", "entrada": "400"}
        dados, parcelas, erro = L.validar_pedido(base, HOJE, regras)
        self.assertEqual(parcelas[1]["vencimento"], "2026-12-09")
        _, _, erro = L.validar_pedido({**base, "condicao_pagamento": "parcelado", "n_parcelas": "5"}, HOJE, regras)
        self.assertIn("entre 2 e 4", erro)

    def test_condicao_desativada_e_recusada(self):
        regras = pagamento.normalizar({"condicoes_ativas": ["integral"]})
        _, _, erro = L.validar_pedido({"cliente_nome": "Ana", "valor_bruto": "100", "condicao_pagamento": "parcelado",
                                       "n_parcelas": "2"}, HOJE, regras)
        self.assertIn("desativada", erro)


class Renegociacao(unittest.TestCase):
    def test_refaz_o_que_falta_e_continua_a_numeracao(self):
        atuais = [parc(1, 500, recebido=500), parc(2, 500)]
        dados, novas, erro = L.validar_renegociacao(
            {"valor_bruto": "1200", "desconto": "0", "condicao_pagamento": "parcelado", "n_parcelas": "2"},
            atuais, 500, HOJE)
        self.assertIsNone(erro)
        self.assertEqual([p["numero"] for p in novas], [3, 4])
        self.assertEqual(sum(D(p["valor"]) for p in novas), D("700.00"))

    def test_soma_das_parcelas_ativas_fecha_com_o_total(self):
        atuais = [parc(1, 300, recebido=100), parc(2, 700)]
        dados, novas, _ = L.validar_renegociacao(
            {"valor_bruto": "1500", "desconto": "100", "condicao_pagamento": "integral"}, atuais, 100, HOJE)
        total = D("1400.00")
        self.assertEqual(D("300") + sum(D(p["valor"]) for p in novas), total)

    def test_total_abaixo_do_recebido(self):
        _, _, erro = L.validar_renegociacao({"valor_bruto": "400", "condicao_pagamento": "integral"},
                                            [parc(1, 500, recebido=500)], 500, HOJE)
        self.assertIn("não pode ficar abaixo", erro)

    def test_travadas_maiores_que_o_novo_total(self):
        _, _, erro = L.validar_renegociacao({"valor_bruto": "600", "condicao_pagamento": "integral"},
                                            [parc(1, 500, recebido=100), parc(2, 500, recebido=100)], 200, HOJE)
        self.assertIn("mais que o novo total", erro)

    def test_pago_cobre_tudo_nao_gera_parcela(self):
        dados, novas, erro = L.validar_renegociacao({"valor_bruto": "500", "condicao_pagamento": "integral"},
                                                    [parc(1, 500, recebido=500)], 500, HOJE)
        self.assertIsNone(erro)
        self.assertEqual(novas, [])

    def test_parcela_cancelada_nao_conta(self):
        atuais = [parc(1, 500, recebido=0, cancelada=True), parc(2, 500)]
        self.assertEqual(L.parcelas_travadas(atuais), [])
        _, novas, _ = L.validar_renegociacao({"valor_bruto": "900", "condicao_pagamento": "integral"}, atuais, 0, HOJE)
        self.assertEqual(novas[0]["numero"], 3)

    def test_desconto_invalido(self):
        _, _, erro = L.validar_renegociacao({"valor_bruto": "100", "desconto": "100", "condicao_pagamento": "integral"}, [], 0, HOJE)
        self.assertIn("desconto", erro)


class Edicao(unittest.TestCase):
    def test_edicao_basica(self):
        d, erro = L.validar_edicao({"cliente_nome": "  Ana   Souza ", "data_fechamento": "2026-11-20", "data_prevista": ""})
        self.assertIsNone(erro)
        self.assertEqual((d["cliente_nome"], d["data_prevista"]), ("Ana Souza", None))

    def test_edicao_erros(self):
        self.assertIn("nome", L.validar_edicao({"cliente_nome": "A", "data_fechamento": "2026-11-20"})[1])
        self.assertIn("fechamento", L.validar_edicao({"cliente_nome": "Ana"})[1])
        self.assertIn("inválida", L.validar_edicao({"cliente_nome": "Ana", "data_fechamento": "31/12"})[1])


class Historico(unittest.TestCase):
    def ev(self, tabela, acao, antes, depois, t):
        return {"tabela": tabela, "acao": acao, "dados_antes": antes, "dados_depois": depois, "criado_em": t}

    def test_frases_novas(self):
        eventos = [
            self.ev("pedidos", "INSERT", None, {"id": PID}, "2026-11-01T10:00:00Z"),
            self.ev("parcelas", "INSERT", None, {"numero": 1, "valor": "100", "vencimento": "2026-11-01"}, "2026-11-01T10:00:01Z"),
            self.ev("parcelas", "UPDATE", {"numero": 1, "cancelada": False}, {"numero": 1, "valor": "100", "cancelada": True}, "2026-11-10T10:00:00Z"),
            self.ev("parcelas", "INSERT", None, {"numero": 3, "valor": "250", "vencimento": "2026-12-10"}, "2026-11-10T10:00:01Z"),
            self.ev("pedidos", "UPDATE", {"cliente_nome": "A"}, {"cliente_nome": "B", "motivo_cancelamento": "desistiu"}, "2026-11-11T10:00:00Z"),
        ]
        textos = [x["texto"] for x in L.formatar_historico(eventos)]
        self.assertEqual(sum("criada" in t for t in textos), 1)
        self.assertTrue(any("cancelada" in t and "Parcela 1" in t for t in textos))
        self.assertTrue(any("Nome do cliente alterado" in t for t in textos))
        self.assertTrue(any("desistiu" in t for t in textos))


class FakeDB:
    def __init__(self):
        self.t = {
            "pedidos": [{"id": PID, "numero": 7, "cliente_nome": "Ana", "cliente_telefone": None, "tipo_servico_id": None,
                         "descricao": "Box", "endereco_servico": None, "data_fechamento": "2026-11-20", "data_prevista": None,
                         "valor_bruto": "1000.00", "desconto": "0.00", "valor_total": "1000.00",
                         "condicao_pagamento": "entrada_restante_conclusao", "status_operacional": "fechado",
                         "observacoes": None, "motivo_cancelamento": None}],
            "v_pedidos_resumo": [{"id": PID, "numero": 7, "cliente_nome": "Ana", "valor_total": "1000.00",
                                  "valor_recebido": "500.00", "saldo_pendente": "500.00",
                                  "status_operacional": "fechado", "status_financeiro": "parcialmente_pago"}],
            "v_parcelas": [parc(1, 500, recebido=500), parc(2, 500)],
            "tipos_servico": [{"id": TIPO_ID, "nome": "Box", "ativo": True}],
            "formas_pagamento": [{"id": FORMA_ID, "nome": "Pix", "ativo": True}],
            "categorias_despesa": [], "orcamentos": [orcamento(ORC_NOVO, 1, entrada=True), orcamento(ORC_VELHO, 2, entrada=False)], "historico": [], "recebimentos": [],
            "pagamento_config": [{"id": 1, "dias_restante": 30, "max_parcelas": 12, "entrada_sugerida_pct": 50,
                                  "condicao_padrao": "entrada_restante_conclusao",
                                  "condicoes_ativas": list(pagamento.CONDICOES), "rotulos": dict(pagamento.CONDICOES)}],
        }
        self.chamadas = []

    def _filtra(self, tabela, params):
        rows = self.t.get(tabela, [])
        for k, v in (params or {}).items():
            if k in ("select", "order", "limit", "or") or "." not in str(v):
                continue
            op, _, val = str(v).partition(".")
            if op == "eq":
                rows = [r for r in rows if str(r.get(k)) == val]
            elif op == "neq":
                rows = [r for r in rows if str(r.get(k)) != val]
        return rows

    def select(self, tabela, params=None):
        return copy.deepcopy(self._filtra(tabela, params))

    def update(self, tabela, filtros, dados):
        rows = self._filtra(tabela, filtros)
        for r in rows:
            r.update(dados)
        self.chamadas.append(("update", tabela, dados))
        return copy.deepcopy(rows)

    def insert(self, tabela, linha):
        self.t.setdefault(tabela, []).append(linha)
        return [linha]

    def delete(self, tabela, filtros):
        apagar = self._filtra(tabela, filtros)
        self.t[tabela] = [r for r in self.t.get(tabela, []) if r not in apagar]
        self.chamadas.append(("delete", tabela))

    def rpc(self, nome, args=None):
        self.chamadas.append(("rpc", nome, args))
        ped = self.t["pedidos"][0]
        if nome == "cancelar_pedido":
            if self.t["v_pedidos_resumo"][0]["valor_recebido"] != "0.00":
                raise RuntimeError('Erro do banco (400): {"message": "Este pedido tem recebimentos. Estorne todos."}')
            ped.update(status_operacional="cancelado", motivo_cancelamento=args["p_motivo"])
            self.t["v_pedidos_resumo"][0].update(status_operacional="cancelado", status_financeiro="cancelado")
        elif nome == "reativar_pedido":
            ped.update(status_operacional="fechado", motivo_cancelamento=None)
            self.t["v_pedidos_resumo"][0].update(status_operacional="fechado", status_financeiro="nao_iniciado")
        elif nome == "renegociar_pedido":
            pass


class BaseRotas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as app_mod
        import configs
        import db
        cls.db, cls.configs = db, configs
        cls.app = app_mod.app
        cls.app.testing = True
        cls.app.config["LOGIN_OBRIGATORIO"] = False
        cls.originais = {n: getattr(db, n) for n in ("select", "insert", "update", "delete", "rpc")}

    @classmethod
    def tearDownClass(cls):
        for n, f in cls.originais.items():
            setattr(cls.db, n, f)

    def setUp(self):
        self.fake = FakeDB()
        for n in ("select", "insert", "update", "delete", "rpc"):
            setattr(self.db, n, getattr(self.fake, n))
        self.configs.limpar()
        self.c = self.app.test_client()


class Rotas(BaseRotas):
    def test_telas_abrem(self):
        for url in (f"/pedidos/{PID}", f"/pedidos/{PID}?aba=execucao", f"/pedidos/{PID}/editar",
                    f"/pedidos/{PID}/renegociar", "/pedidos/novo", "/configuracoes?aba=pagamentos",
                    "/configuracoes?aba=listas", "/configuracoes?aba=empresa"):
            r = self.c.get(url)
            self.assertEqual(r.status_code, 200, url)

    def test_config_pagamentos_salva_e_afeta_o_pedido_novo(self):
        r = self.c.post("/configuracoes/pagamentos", data={
            "rotulo_integral": "À vista", "rotulo_entrada_restante_conclusao": "Sinal + restante",
            "rotulo_parcelado": "Parcelado", "ativa_integral": "1", "ativa_parcelado": "1",
            "condicao_padrao": "parcelado", "dias_restante": "10", "max_parcelas": "6", "entrada_sugerida_pct": "30"})
        self.assertEqual(r.status_code, 302)
        gravado = self.fake.t["pagamento_config"][0]
        self.assertEqual((gravado["max_parcelas"], gravado["condicoes_ativas"]), (6, ["integral", "parcelado"]))
        html = self.c.get("/pedidos/novo").get_data(as_text=True)
        self.assertIn("À vista", html)
        self.assertNotIn("Sinal + restante", html)
        self.assertIn('max="6"', html)
        self.assertIn("liquido * 30", html)
        det = self.c.get(f"/pedidos/{PID}").get_data(as_text=True)
        self.assertIn("Sinal + restante", det)

    def test_config_pagamentos_erro_nao_grava(self):
        antes = copy.deepcopy(self.fake.t["pagamento_config"])
        self.c.post("/configuracoes/pagamentos", data={"max_parcelas": "1"})
        self.assertEqual(self.fake.t["pagamento_config"], antes)

    def test_editar_pedido(self):
        r = self.c.post(f"/pedidos/{PID}/editar", data={"cliente_nome": "Ana Maria", "data_fechamento": "2026-11-21",
                                                         "descricao": "Box novo", "cliente_telefone": ""})
        self.assertEqual(r.status_code, 302)
        ped = self.fake.t["pedidos"][0]
        self.assertEqual((ped["cliente_nome"], ped["descricao"], ped["cliente_telefone"]), ("Ana Maria", "Box novo", None))
        r = self.c.post(f"/pedidos/{PID}/editar", data={"cliente_nome": "", "data_fechamento": "2026-11-21"})
        self.assertIn("Informe o nome", r.get_data(as_text=True))

    def test_renegociar_previa_nao_grava_e_confirmar_chama_rpc(self):
        form = {"valor_bruto": "1200,00", "desconto": "", "condicao_pagamento": "parcelado", "n_parcelas": "2"}
        r = self.c.post(f"/pedidos/{PID}/renegociar", data=form)
        self.assertEqual(r.status_code, 200)
        self.assertIn("Confira antes", r.get_data(as_text=True))
        self.assertFalse([c for c in self.fake.chamadas if c[0] == "rpc"])
        r = self.c.post(f"/pedidos/{PID}/renegociar", data={**form, "confirmar": "1"})
        self.assertEqual(r.status_code, 302)
        rpc = [c for c in self.fake.chamadas if c[0] == "rpc"][0]
        self.assertEqual(rpc[1], "renegociar_pedido")
        self.assertEqual(rpc[2]["pedido_id"], PID)
        novas = rpc[2]["dados"]["parcelas"]
        self.assertEqual(sum(D(p["valor"]) for p in novas), D("700.00"))
        self.assertEqual(rpc[2]["dados"]["valor_bruto"], "1200.00")

    def test_renegociar_total_abaixo_do_recebido(self):
        r = self.c.post(f"/pedidos/{PID}/renegociar", data={"valor_bruto": "300", "condicao_pagamento": "integral", "confirmar": "1"})
        self.assertIn("não pode ficar abaixo", r.get_data(as_text=True))
        self.assertFalse([c for c in self.fake.chamadas if c[0] == "rpc"])

    def test_cancelar_exige_motivo_e_respeita_recebimentos(self):
        self.c.post(f"/pedidos/{PID}/cancelar", data={"motivo": " "})
        self.assertFalse([c for c in self.fake.chamadas if c[0] == "rpc"])
        r = self.c.post(f"/pedidos/{PID}/cancelar", data={"motivo": "Cliente desistiu"}, follow_redirects=True)
        self.assertIn("Estorne todos", r.get_data(as_text=True))
        self.assertEqual(self.fake.t["pedidos"][0]["status_operacional"], "fechado")
        self.fake.t["v_pedidos_resumo"][0]["valor_recebido"] = "0.00"
        r = self.c.post(f"/pedidos/{PID}/cancelar", data={"motivo": "Cliente desistiu"}, follow_redirects=True)
        self.assertEqual(self.fake.t["pedidos"][0]["status_operacional"], "cancelado")
        self.assertIn("Cliente desistiu", r.get_data(as_text=True))

    def test_cancelado_bloqueia_edicao_status_e_pode_reativar(self):
        self.fake.t["pedidos"][0].update(status_operacional="cancelado", motivo_cancelamento="x")
        self.fake.t["v_pedidos_resumo"][0]["status_operacional"] = "cancelado"
        for url in (f"/pedidos/{PID}/editar", f"/pedidos/{PID}/renegociar"):
            self.assertEqual(self.c.get(url).status_code, 302, url)
        r = self.c.post(f"/pedidos/{PID}/status", data={"status_operacional": "em_andamento"}, follow_redirects=True)
        self.assertIn("Reative", r.get_data(as_text=True))
        self.assertEqual(self.fake.t["pedidos"][0]["status_operacional"], "cancelado")
        self.c.post(f"/pedidos/{PID}/reativar")
        self.assertEqual(self.fake.t["pedidos"][0]["status_operacional"], "fechado")

    def test_status_nao_aceita_cancelado_pelo_dropdown(self):
        r = self.c.post(f"/pedidos/{PID}/status", data={"status_operacional": "cancelado"}, follow_redirects=True)
        self.assertIn("Cancelar pedido", r.get_data(as_text=True))
        self.assertEqual(self.fake.t["pedidos"][0]["status_operacional"], "fechado")


class ListasEOrcamentos(BaseRotas):
    def test_renomear_item_de_lista(self):
        r = self.c.post(f"/configuracoes/formas/{FORMA_ID}/renomear", data={"nome": "  Pix   (QR Code) "})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.fake.t["formas_pagamento"][0]["nome"], "Pix (QR Code)")
        r = self.c.post(f"/configuracoes/formas/{FORMA_ID}/renomear", data={"nome": "x"}, follow_redirects=True)
        self.assertIn("2 a 60", r.get_data(as_text=True))
        self.assertEqual(self.fake.t["formas_pagamento"][0]["nome"], "Pix (QR Code)")
        self.assertEqual(self.c.post("/configuracoes/xyz/" + FORMA_ID + "/renomear", data={"nome": "Ok ok"}).status_code, 404)
        html = self.c.get("/configuracoes?aba=listas").get_data(as_text=True)
        self.assertIn("Renomear", html)

    def test_lista_de_orcamentos_mostra_acoes_certas(self):
        self.fake.t["orcamentos"].append(orcamento(ORC_PEDIDO, 3, True, pedido_id=PID))
        html = self.c.get("/orcamentos").get_data(as_text=True)
        self.assertEqual(html.count("Editar itens e valores"), 1)
        self.assertIn("orçamento antigo", html)
        self.assertEqual(html.count("/excluir"), 2)

    def test_editar_itens_abre_calculadora_preenchida(self):
        html = self.c.get(f"/orcamento?editar={ORC_NOVO}").get_data(as_text=True)
        self.assertIn("Editando o orçamento", html)
        self.assertIn('"largura": "1,2"', html)
        self.assertIn(ORC_NOVO, html)

    def test_editar_itens_recusado_quando_nao_da(self):
        for oid in (ORC_VELHO, "lixo"):
            r = self.c.get(f"/orcamento?editar={oid}", follow_redirects=False)
            self.assertEqual(r.status_code, 302, oid)
        self.fake.t["orcamentos"].append(orcamento(ORC_PEDIDO, 3, True, pedido_id=PID))
        self.assertEqual(self.c.get(f"/orcamento?editar={ORC_PEDIDO}").status_code, 302)

    def test_salvar_novo_guarda_entrada_e_edicao_atualiza(self):
        corpo = {"cliente": "Marta", "acrescimo": 10, "observacoes": "",
                 "itens": [{"tipo": "box", "largura": "1,0", "altura": "1,9", "qtd": 2, "cor": "incolor", "bisote": False,
                            "lixo": "x"}]}
        r = self.c.post("/api/orcamento/salvar", json=corpo)
        self.assertEqual(r.get_json(), {"ok": True})
        novo = self.fake.t["orcamentos"][-1]
        self.assertEqual(novo["itens"][0]["entrada"], {"tipo": "box", "largura": "1,0", "altura": "1,9", "qtd": 2,
                                                       "cor": "incolor", "bisote": False})
        n = len(self.fake.t["orcamentos"])
        r = self.c.post("/api/orcamento/salvar", json={**corpo, "cliente": "Marta Souza", "id": ORC_NOVO})
        self.assertEqual(r.get_json(), {"ok": True})
        self.assertEqual(len(self.fake.t["orcamentos"]), n)
        self.assertEqual(self.fake.t["orcamentos"][0]["cliente_nome"], "Marta Souza")

    def test_nao_atualiza_orcamento_que_virou_pedido(self):
        self.fake.t["orcamentos"][0]["pedido_id"] = PID
        r = self.c.post("/api/orcamento/salvar", json={"cliente": "X", "acrescimo": 10, "id": ORC_NOVO,
                        "itens": [{"tipo": "box", "largura": "1", "altura": "1.9", "qtd": 1, "cor": "incolor"}]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("virou pedido", r.get_json()["erro"])

    def test_dados_status_e_excluir(self):
        self.c.post(f"/orcamentos/{ORC_VELHO}/dados", data={"cliente_nome": "Carlos Silva", "observacoes": "pintura"})
        o = [x for x in self.fake.t["orcamentos"] if x["id"] == ORC_VELHO][0]
        self.assertEqual((o["cliente_nome"], o["observacoes"]), ("Carlos Silva", "pintura"))
        self.c.post(f"/orcamentos/{ORC_VELHO}/status", data={"status": "recusado"})
        self.assertEqual(o["status"], "recusado")
        self.assertIn("Recusado", self.c.get("/orcamentos").get_data(as_text=True))
        self.assertEqual(self.c.post(f"/orcamentos/{ORC_VELHO}/status", data={"status": "aprovado"}).status_code, 404)
        self.c.post(f"/orcamentos/{ORC_VELHO}/excluir")
        self.assertNotIn(ORC_VELHO, [x["id"] for x in self.fake.t["orcamentos"]])

    def test_nao_exclui_nem_altera_orcamento_de_pedido(self):
        self.fake.t["orcamentos"][0]["pedido_id"] = PID
        for rota, dados in (("excluir", {}), ("dados", {"cliente_nome": "Outro nome"}), ("status", {"status": "recusado"})):
            self.c.post(f"/orcamentos/{ORC_NOVO}/{rota}", data=dados)
        o = self.fake.t["orcamentos"][0]
        self.assertEqual((o["cliente_nome"], o["status"]), ("Carlos", "aberto"))
        self.assertEqual(len(self.fake.t["orcamentos"]), 2)


if __name__ == "__main__":
    unittest.main()
