import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["SESSION_SECRET"] = "segredo-de-teste"

import app as app_mod
import auth
import db

UID = "11111111-1111-1111-1111-111111111111"


class LoginTest(unittest.TestCase):
    def setUp(self):
        self.app = app_mod.app
        self.app.config["LOGIN_OBRIGATORIO"] = True
        self.codigos = [{"nome": "Dono", "ativo": True}]
        self.resposta_rpc = {"status": "ok", "id": UID, "nome": "Dono"}
        self.rpcs = []
        self.orig = (db.select, db.rpc)
        db.select = lambda t, p=None: list(self.codigos) if t == "codigos_acesso" else []

        def rpc(nome, args=None):
            self.rpcs.append((nome, args))
            return self.resposta_rpc
        db.rpc = rpc
        self.c = self.app.test_client()

    def tearDown(self):
        db.select, db.rpc = self.orig
        self.app.config["LOGIN_OBRIGATORIO"] = False

    def entrar(self, manter=True, codigo="12345678", **extra):
        dados = {"codigo": codigo, **extra}
        if manter:
            dados["manter"] = "1"
        return self.c.post("/login", data=dados)

    def test_pagina_sem_login_vai_para_login(self):
        r = self.c.get("/pedidos?status=abertos")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login?next=/pedidos?status%3Dabertos", r.headers["Location"])

    def test_raiz_vai_para_login_sem_next(self):
        self.assertEqual(self.c.get("/").headers["Location"], "/login")

    def test_api_sem_login_devolve_401(self):
        r = self.c.post("/api/orcamento/salvar", json={})
        self.assertEqual(r.status_code, 401)
        self.assertIn("erro", r.get_json())

    def test_login_e_arquivos_estaticos_sao_livres(self):
        self.assertEqual(self.c.get("/login").status_code, 200)
        self.assertEqual(self.c.get("/login.css").status_code, 200)
        self.assertEqual(self.c.get("/logo.png").status_code, 200)

    def test_cookie_adulterado_nao_entra(self):
        self.c.set_cookie(auth.COOKIE, "lixo.lixo.lixo")
        self.assertEqual(self.c.get("/pedidos").status_code, 302)

    def test_cookie_de_outra_chave_nao_entra(self):
        self.entrar()
        with mock.patch.dict(os.environ, {"SESSION_SECRET": "outra-chave"}):
            self.assertEqual(self.c.get("/pedidos").status_code, 302)

    def test_codigo_correto_grava_cookie_de_1_ano(self):
        r = self.entrar()
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.headers["Location"], "/dashboard")
        cookie = r.headers["Set-Cookie"]
        self.assertIn(auth.COOKIE + "=", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)
        self.assertIn(f"Max-Age={365 * 86400}", cookie)
        self.assertEqual(self.rpcs[0][0], "verificar_codigo_acesso")
        self.assertEqual(self.rpcs[0][1]["p_codigo"], "12345678")

    def test_codigo_com_espacos_e_tracos_e_aceito(self):
        self.entrar(codigo=" 1234-5678 ")
        self.assertEqual(self.rpcs[0][1]["p_codigo"], "12345678")

    def test_ip_vai_para_o_bloqueio_de_tentativas(self):
        self.c.post("/login", data={"codigo": "12345678"}, headers={"X-Forwarded-For": "200.1.2.3, 10.0.0.1"})
        self.assertEqual(self.rpcs[0][1]["p_ip"], "200.1.2.3")

    def test_sem_manter_conectado_cookie_dura_so_a_sessao(self):
        r = self.entrar(manter=False)
        self.assertNotIn("Max-Age", r.headers["Set-Cookie"])
        self.assertNotIn("Expires", r.headers["Set-Cookie"])

    def test_cookie_secure_atras_do_proxy_https(self):
        r = self.c.post("/login", data={"codigo": "12345678"}, headers={"X-Forwarded-Proto": "https"})
        self.assertIn("Secure", r.headers["Set-Cookie"])

    def test_depois_de_entrar_as_paginas_abrem_e_login_volta_ao_painel(self):
        self.entrar()
        self.assertNotEqual(self.c.get("/pedidos").status_code, 302)
        self.assertEqual(self.c.get("/login").headers["Location"], "/dashboard")

    def test_volta_para_a_pagina_que_a_pessoa_queria(self):
        r = self.entrar(next="/financeiro?mes=2026-11")
        self.assertEqual(r.headers["Location"], "/financeiro?mes=2026-11")

    def test_next_externo_e_ignorado(self):
        for ruim in ("https://evil.com", "//evil.com", "/\\evil.com", "javascript:alert(1)", "/login"):
            r = self.entrar(next=ruim)
            self.assertEqual(r.headers["Location"], "/dashboard", ruim)

    def test_codigo_errado(self):
        self.resposta_rpc = {"status": "invalido"}
        r = self.entrar()
        self.assertEqual(r.status_code, 200)
        self.assertIn("Código incorreto.", r.get_data(as_text=True))
        self.assertNotIn("Set-Cookie", r.headers)

    def test_codigo_incompleto_nem_consulta_o_banco(self):
        r = self.entrar(codigo="123")
        self.assertIn("Digite o código de acesso completo.", r.get_data(as_text=True))
        self.assertEqual(self.rpcs, [])

    def test_bloqueado_por_muitas_tentativas(self):
        self.resposta_rpc = {"status": "bloqueado"}
        r = self.entrar()
        self.assertIn("Aguarde 15 minutos", r.get_data(as_text=True))
        self.assertNotIn("Set-Cookie", r.headers)

    def test_resposta_estranha_do_banco_nunca_entra(self):
        for resp in ({}, None, {"status": "ok"}, {"status": "talvez"}):
            self.resposta_rpc = resp
            self.assertNotIn("Set-Cookie", self.entrar().headers, resp)

    def test_banco_fora_do_ar_mostra_mensagem(self):
        def cai(*a, **k): raise RuntimeError("Não consegui conectar ao banco.")
        db.rpc = cai
        self.assertIn("Não consegui conectar", self.entrar().get_data(as_text=True))

    def test_tela_tem_8_caixinhas_e_nenhum_campo_de_email_ou_senha(self):
        html = self.c.get("/login").get_data(as_text=True)
        self.assertEqual(html.count('class="dig'), 8)
        self.assertNotIn('type="email"', html)

    def _envelhecer(self, segundos):
        with self.app.test_request_context():
            antigo = auth._serializer().dumps({"u": UID, "n": "Dono", "p": 1, "v": int(time.time()) - segundos})
        self.c.set_cookie(auth.COOKIE, antigo)

    def test_sessao_recente_nao_consulta_o_banco(self):
        self._envelhecer(60)
        db.select = mock.Mock(side_effect=AssertionError("não devia consultar"))
        self.assertNotEqual(self.c.get("/pedidos").status_code, 302)

    def test_sessao_antiga_e_conferida_e_renovada(self):
        self._envelhecer(2 * 86400)
        r = self.c.get("/pedidos")
        self.assertNotEqual(r.status_code, 302)
        self.assertIn(f"Max-Age={365 * 86400}", r.headers["Set-Cookie"])

    def test_usuario_desativado_e_desconectado(self):
        self._envelhecer(2 * 86400)
        self.codigos = [{"nome": "Dono", "ativo": False}]
        self.assertEqual(self.c.get("/pedidos").status_code, 302)

    def test_usuario_apagado_e_desconectado(self):
        self._envelhecer(2 * 86400)
        self.codigos = []
        self.assertEqual(self.c.get("/pedidos").status_code, 302)

    def test_banco_fora_do_ar_nao_derruba_quem_ja_estava_dentro(self):
        self._envelhecer(2 * 86400)
        def cai(*a, **k): raise RuntimeError("sem conexão")
        db.select = cai
        self.assertNotEqual(self.c.get("/pedidos").status_code, 302)

    def test_sair_apaga_o_cookie(self):
        self.entrar()
        r = self.c.post("/sair")
        self.assertEqual(r.headers["Location"], "/login")
        self.assertIn(auth.COOKIE + "=;", r.headers["Set-Cookie"])
        self.assertEqual(self.c.get("/pedidos").status_code, 302)


if __name__ == "__main__":
    unittest.main()
