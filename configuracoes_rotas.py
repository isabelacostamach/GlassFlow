import re
from decimal import Decimal as D

from flask import abort, redirect, render_template, request, url_for

import configs
import db
import pdf_orcamento
import pagamento
import pedidos_logic as L
from calculadora import parse_num
from pedidos_rotas import mensagem_erro

LISTAS = {
    "tipos": ("tipos_servico", "Tipos de serviço"),
    "formas": ("formas_pagamento", "Formas de pagamento"),
    "categorias": ("categorias_despesa", "Categorias de despesa"),
}
ABAS = ("listas", "calculadora", "pagamentos", "empresa")
ID_OK = re.compile(r"^[a-z0-9_]{1,40}$")


def _num(valor, rotulo, obrigatorio=False, minimo=D(0), maximo=None):
    n = parse_num(valor)
    if n is None:
        if obrigatorio:
            raise ValueError(f"Informe {rotulo}.")
        return None
    if n < minimo or (maximo is not None and n > maximo):
        raise ValueError(f"Valor fora do permitido em {rotulo}.")
    return n


def _txt(n):
    return None if n is None else str(n)


def _duplicado(e):
    return "23505" in str(e) or "duplicate" in str(e)


def registrar(app):
    def volta(aba, msg, ok=False):
        return redirect(url_for("configuracoes", aba=aba, msg=msg, ok=1 if ok else 0))

    @app.route("/configuracoes")
    def configuracoes():
        aba = request.args.get("aba", "listas")
        aba = aba if aba in ABAS else "listas"
        ctx = {"aba": aba, "msg": request.args.get("msg"), "ok": request.args.get("ok") == "1",
               "listas": [], "tipos": [], "cores": [], "conf": {}, "emp": {}, "secoes": [], "erros": [],
               "regras": {}, "condicoes": pagamento.CONDICOES}

        def ler(fn, padrao):
            try:
                return fn()
            except Exception as e:
                ctx["erros"].append(str(e))
                return padrao

        if aba == "listas":
            for chave, (tabela, titulo) in LISTAS.items():
                itens = ler(lambda: db.select(tabela, {"select": "id,nome,ativo", "order": "nome.asc"}), [])
                ctx["listas"].append({"chave": chave, "titulo": titulo, "itens": itens})
        elif aba == "calculadora":
            ctx["tipos"] = ler(lambda: db.select("calc_tipos", {"select": "*", "order": "ordem.asc,nome.asc"}), [])
            ctx["cores"] = ler(lambda: db.select("calc_cores", {"select": "*", "order": "ordem.asc,nome.asc"}), [])
            conf = ler(lambda: db.select("calc_config", {"select": "*", "id": "eq.1"}), [])
            ctx["conf"] = conf[0] if conf else {}
        elif aba == "pagamentos":
            regras = configs._pag_do_banco()
            ctx["regras"] = regras
            if regras.get("erro"):
                ctx["erros"].append(regras["erro"])
        else:
            emp = configs._emp_do_banco()
            ctx["emp"] = emp
            ctx["secoes"] = emp["condicoes"]
            if emp.get("erro"):
                ctx["erros"].append(emp["erro"])
        return render_template("configuracoes.html", **ctx)

    @app.route("/configuracoes/<chave>/novo", methods=["POST"])
    def configuracao_nova(chave):
        if chave not in LISTAS:
            abort(404)
        nome = " ".join((request.form.get("nome") or "").split())
        if not 2 <= len(nome) <= 60:
            return volta("listas", "O nome deve ter de 2 a 60 letras.")
        try:
            db.insert(LISTAS[chave][0], {"nome": nome})
        except RuntimeError as e:
            return volta("listas", "Já existe um item com esse nome." if _duplicado(e) else mensagem_erro(e))
        return volta("listas", f"“{nome}” adicionado.", True)

    @app.route("/configuracoes/<chave>/<iid>/alternar", methods=["POST"])
    def configuracao_alternar(chave, iid):
        if chave not in LISTAS or not L.uuid_ou_none(iid):
            abort(404)
        tabela = LISTAS[chave][0]
        achou = db.select(tabela, {"select": "id,nome,ativo", "id": f"eq.{iid}"})
        if not achou:
            abort(404)
        item = achou[0]
        db.update(tabela, {"id": f"eq.{iid}"}, {"ativo": not item["ativo"]})
        return volta("listas", f"“{item['nome']}” {'desativado' if item['ativo'] else 'reativado'}.", True)

    @app.route("/configuracoes/<chave>/<iid>/renomear", methods=["POST"])
    def configuracao_renomear(chave, iid):
        if chave not in LISTAS or not L.uuid_ou_none(iid):
            abort(404)
        nome = " ".join((request.form.get("nome") or "").split())
        if not 2 <= len(nome) <= 60:
            return volta("listas", "O nome deve ter de 2 a 60 letras.")
        tabela = LISTAS[chave][0]
        achou = db.select(tabela, {"select": "id,nome", "id": f"eq.{iid}"})
        if not achou:
            abort(404)
        try:
            db.update(tabela, {"id": f"eq.{iid}"}, {"nome": nome})
        except RuntimeError as e:
            return volta("listas", "Já existe um item com esse nome." if _duplicado(e) else mensagem_erro(e))
        return volta("listas", f"“{achou[0]['nome']}” agora se chama “{nome}”. Registros antigos também passam a mostrar o novo nome.", True)

    def _dados_tipo(f):
        nome = " ".join((f.get("nome") or "").split())
        if not 2 <= len(nome) <= 60:
            raise ValueError("O nome do item deve ter de 2 a 60 letras.")
        return {
            "nome": nome,
            "preco_m2": str(_num(f.get("preco_m2"), "o preço por m²", True, D(0), D(100000))),
            "altura_padrao": _txt(_num(f.get("altura_padrao"), "a altura padrão", False, D("0.01"), D(10))),
            "altura_max": _txt(_num(f.get("altura_max"), "a altura máxima", False, D("0.01"), D(10))),
            "minimo_final": _txt(_num(f.get("minimo_final"), "o preço mínimo", False, D(0), D(1000000))),
            "permite_bisote": f.get("permite_bisote") == "1",
            "permite_cor": f.get("permite_cor") == "1",
        }

    @app.route("/configuracoes/calc/tipo/novo", methods=["POST"])
    def config_tipo_novo():
        try:
            dados = _dados_tipo(request.form)
            existentes = db.select("calc_tipos", {"select": "id"})
            db.insert("calc_tipos", {**dados, "id": configs.slug(dados["nome"]), "ordem": len(existentes) + 1})
        except ValueError as e:
            return volta("calculadora", str(e))
        except RuntimeError as e:
            return volta("calculadora", "Já existe um item com esse nome." if _duplicado(e) else mensagem_erro(e))
        configs.limpar()
        return volta("calculadora", f"“{dados['nome']}” adicionado à calculadora.", True)

    @app.route("/configuracoes/calc/tipo/<tid>/salvar", methods=["POST"])
    def config_tipo_salvar(tid):
        if not ID_OK.match(tid):
            abort(404)
        try:
            dados = _dados_tipo(request.form)
            dados["ativo"] = request.form.get("ativo") == "1"
            if not dados["ativo"]:
                outros = db.select("calc_tipos", {"select": "id", "ativo": "eq.true", "id": f"neq.{tid}"})
                if not outros:
                    raise ValueError("Mantenha pelo menos um item ativo na calculadora.")
            db.update("calc_tipos", {"id": f"eq.{tid}"}, dados)
        except ValueError as e:
            return volta("calculadora", str(e))
        except RuntimeError as e:
            return volta("calculadora", mensagem_erro(e))
        configs.limpar()
        return volta("calculadora", f"“{dados['nome']}” salvo.", True)

    @app.route("/configuracoes/calc/cor/nova", methods=["POST"])
    def config_cor_nova():
        try:
            nome = " ".join((request.form.get("nome") or "").split())
            if not 2 <= len(nome) <= 40:
                raise ValueError("O nome da cor deve ter de 2 a 40 letras.")
            pct = _num(request.form.get("adicional_pct"), "o acréscimo da cor", True, D(0), D(300))
            existentes = db.select("calc_cores", {"select": "id"})
            db.insert("calc_cores", {"id": configs.slug(nome), "nome": nome, "adicional_pct": str(pct), "ordem": len(existentes) + 1})
        except ValueError as e:
            return volta("calculadora", str(e))
        except RuntimeError as e:
            return volta("calculadora", "Já existe uma cor com esse nome." if _duplicado(e) else mensagem_erro(e))
        configs.limpar()
        return volta("calculadora", f"Cor “{nome}” adicionada.", True)

    @app.route("/configuracoes/calc/cor/<cid>/salvar", methods=["POST"])
    def config_cor_salvar(cid):
        if not ID_OK.match(cid) or cid == "incolor":
            abort(404)
        try:
            pct = _num(request.form.get("adicional_pct"), "o acréscimo da cor", True, D(0), D(300))
            dados = {"adicional_pct": str(pct), "ativo": request.form.get("ativo") == "1"}
            nome = " ".join((request.form.get("nome") or "").split())
            if "nome" in request.form:
                if not 2 <= len(nome) <= 40:
                    raise ValueError("O nome da cor deve ter de 2 a 40 letras.")
                dados["nome"] = nome
            db.update("calc_cores", {"id": f"eq.{cid}"}, dados)
        except ValueError as e:
            return volta("calculadora", str(e))
        except RuntimeError as e:
            return volta("calculadora", mensagem_erro(e))
        configs.limpar()
        return volta("calculadora", "Cor salva.", True)

    def _conf():
        return db.select("calc_config", {"select": "*", "id": "eq.1"})[0]

    def _salvar_acrescimos(lista, padrao):
        db.update("calc_config", {"id": "eq.1"}, {"acrescimos": [float(v) for v in sorted(lista)],
                                                  "acrescimo_padrao": str(padrao)})
        configs.limpar()

    @app.route("/configuracoes/calc/bisote", methods=["POST"])
    def config_bisote():
        try:
            bis = _num(request.form.get("bisote_pct"), "o acréscimo do bisotê", True, D(0), D(300))
            db.update("calc_config", {"id": "eq.1"}, {"bisote_pct": str(bis)})
        except ValueError as e:
            return volta("calculadora", str(e))
        except RuntimeError as e:
            return volta("calculadora", mensagem_erro(e))
        configs.limpar()
        return volta("calculadora", "Acréscimo do bisotê salvo.", True)

    @app.route("/configuracoes/calc/acrescimo/novo", methods=["POST"])
    def config_acrescimo_novo():
        try:
            pct = _num(request.form.get("pct"), "o acréscimo", True, D(0), D(100))
            c = _conf()
            lista = [D(str(x)) for x in c["acrescimos"]]
            if pct in lista:
                raise ValueError("Essa opção já existe.")
            if len(lista) >= 6:
                raise ValueError("Use no máximo 6 opções de acréscimo. Exclua alguma antes de adicionar.")
            _salvar_acrescimos(lista + [pct], D(str(c["acrescimo_padrao"])))
        except ValueError as e:
            return volta("calculadora", str(e))
        except RuntimeError as e:
            return volta("calculadora", mensagem_erro(e))
        return volta("calculadora", f"Opção de {pct:f}% adicionada.", True)

    @app.route("/configuracoes/calc/acrescimo/<valor>/excluir", methods=["POST"])
    def config_acrescimo_excluir(valor):
        if not re.fullmatch(r"\d{1,3}(\.\d{1,2})?", valor):
            abort(404)
        try:
            pct, c = D(valor), _conf()
            lista = [D(str(x)) for x in c["acrescimos"]]
            if pct not in lista:
                abort(404)
            if len(lista) <= 1:
                raise ValueError("Mantenha pelo menos uma opção de acréscimo.")
            if pct == D(str(c["acrescimo_padrao"])):
                raise ValueError("Esta é a opção padrão. Escolha outra como padrão antes de excluir.")
            _salvar_acrescimos([x for x in lista if x != pct], D(str(c["acrescimo_padrao"])))
        except ValueError as e:
            return volta("calculadora", str(e))
        except RuntimeError as e:
            return volta("calculadora", mensagem_erro(e))
        return volta("calculadora", f"Opção de {pct:f}% excluída.", True)

    @app.route("/configuracoes/calc/acrescimo/<valor>/padrao", methods=["POST"])
    def config_acrescimo_padrao(valor):
        if not re.fullmatch(r"\d{1,3}(\.\d{1,2})?", valor):
            abort(404)
        try:
            c = _conf()
            lista = [D(str(x)) for x in c["acrescimos"]]
            if D(valor) not in lista:
                abort(404)
            _salvar_acrescimos(lista, D(valor))
        except RuntimeError as e:
            return volta("calculadora", mensagem_erro(e))
        return volta("calculadora", f"{D(valor):f}% agora é a opção padrão.", True)

    @app.route("/configuracoes/<chave>/<iid>/excluir", methods=["POST"])
    def configuracao_excluir(chave, iid):
        if chave not in LISTAS or not L.uuid_ou_none(iid):
            abort(404)
        tabela = LISTAS[chave][0]
        achou = db.select(tabela, {"select": "id,nome", "id": f"eq.{iid}"})
        if not achou:
            abort(404)
        nome = achou[0]["nome"]
        try:
            db.delete(tabela, {"id": f"eq.{iid}"})
        except RuntimeError as e:
            if "23503" in str(e) or "foreign key" in str(e):
                db.update(tabela, {"id": f"eq.{iid}"}, {"ativo": False})
                return volta("listas", f"“{nome}” já foi usado em registros, então não pode ser apagado de vez. "
                                       "Ele foi desativado: não aparece mais nas opções, e o histórico continua certinho.", True)
            return volta("listas", mensagem_erro(e))
        return volta("listas", f"“{nome}” excluído.", True)

    @app.route("/configuracoes/calc/tipo/<tid>/excluir", methods=["POST"])
    def config_tipo_excluir(tid):
        if not ID_OK.match(tid):
            abort(404)
        achou = db.select("calc_tipos", {"select": "id,nome,ativo", "id": f"eq.{tid}"})
        if not achou:
            abort(404)
        try:
            if achou[0]["ativo"] and not db.select("calc_tipos", {"select": "id", "ativo": "eq.true", "id": f"neq.{tid}"}):
                return volta("calculadora", "Mantenha pelo menos um item na calculadora.")
            db.delete("calc_tipos", {"id": f"eq.{tid}"})
        except RuntimeError as e:
            return volta("calculadora", mensagem_erro(e))
        configs.limpar()
        return volta("calculadora", f"“{achou[0]['nome']}” excluído da calculadora. Orçamentos já feitos não mudam.", True)

    @app.route("/configuracoes/calc/cor/<cid>/excluir", methods=["POST"])
    def config_cor_excluir(cid):
        if not ID_OK.match(cid) or cid == "incolor":
            abort(404)
        try:
            db.delete("calc_cores", {"id": f"eq.{cid}"})
        except RuntimeError as e:
            return volta("calculadora", mensagem_erro(e))
        configs.limpar()
        return volta("calculadora", "Cor excluída.", True)

    @app.route("/configuracoes/empresa", methods=["POST"])
    def config_empresa():
        f = request.form
        try:
            nome = " ".join((f.get("nome") or "").split())
            if not 2 <= len(nome) <= 60:
                raise ValueError("O nome da empresa deve ter de 2 a 60 letras.")
            cnpj, tel = (f.get("cnpj") or "").strip()[:30], (f.get("telefone") or "").strip()[:30]
            dias = int(_num(f.get("validade_dias"), "a validade", True, D(1), D(365)))
            secoes = []
            for titulo, topicos in zip(f.getlist("sec_titulo"), f.getlist("sec_topicos")):
                titulo = " ".join(titulo.split()).upper()
                linhas = [ln.strip()[2:].strip() if ln.strip().startswith("- ") else ln.strip() for ln in topicos.splitlines() if ln.strip()]
                if not titulo and not linhas:
                    continue
                if not titulo or not linhas:
                    raise ValueError("Cada seção precisa de um título e de pelo menos um tópico.")
                secoes.append((titulo, linhas))
            if not secoes:
                raise ValueError("Mantenha pelo menos uma seção nas condições do PDF.")
            if not pdf_orcamento.cabe_condicoes(secoes):
                raise ValueError("O texto das condições está grande demais para caber na página 2 do PDF. Resuma um pouco.")
            db.update("empresa", {"id": "eq.1"}, {"nome": nome, "cnpj": cnpj or None, "telefone": tel or None,
                                                  "validade_dias": dias, "condicoes": configs.condicoes_para_texto(secoes)})
        except ValueError as e:
            return volta("empresa", str(e))
        except RuntimeError as e:
            return volta("empresa", mensagem_erro(e))
        configs.limpar()
        return volta("empresa", "Dados da empresa salvos. Os próximos PDFs já saem com eles.", True)

    @app.route("/configuracoes/pagamentos", methods=["POST"])
    def config_pagamentos():
        dados, erro = pagamento.validar_form(request.form)
        if erro:
            return volta("pagamentos", erro)
        try:
            db.update("pagamento_config", {"id": "eq.1"}, dados)
        except RuntimeError as e:
            return volta("pagamentos", mensagem_erro(e))
        configs.limpar()
        return volta("pagamentos", "Regras de pagamento salvas. Os próximos pedidos já usam elas.", True)
