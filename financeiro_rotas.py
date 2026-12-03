import re

from flask import abort, redirect, render_template, request, url_for

import db
import financeiro_logic as F
import painel
import pedidos_logic as L
from pedidos_rotas import mensagem_erro

ABAS = ("visao", "receber", "despesas", "fluxo")
SIT_PARCELA = {
    "paga": ("Paga", "c-ok"), "em_atraso": ("Em atraso", "c-per"), "parcialmente_paga": ("Parcial", "c-amb"),
    "a_vencer": ("A vencer", "c-mud"),
}
SIT_DESPESA = {"paga": ("Paga", "c-ok"), "pendente": ("A pagar", "c-amb"), "cancelada": ("Cancelada", "c-mud")}


def _ler(tabela):
    try:
        return db.select(tabela, {"select": "id,nome", "ativo": "eq.true", "order": "nome.asc"})
    except Exception:
        return []


def _voltar(aba, mes=None, msg=None, ok=False, **extra):
    args = {"aba": aba, **extra}
    if mes:
        args["mes"] = mes
    if msg:
        args.update(msg=msg, ok=1 if ok else 0)
    return redirect(url_for("financeiro", **args))


def _barras(serie):
    maior = max([float(s["entradas"]) for s in serie] + [float(s["saidas"]) for s in serie] + [0])
    out = []
    for s in serie:
        e, d = float(s["entradas"]), float(s["saidas"])
        out.append({"mes": painel.MESES[int(s["mes"][5:7]) - 1], "entradas": e, "saidas": d,
                    "pe": max(4, round(e / maior * 100)) if maior else 4,
                    "ps": max(4, round(d / maior * 100)) if maior else 4,
                    "atual": s is serie[-1]})
    return out


def registrar(app):
    @app.route("/financeiro")
    def financeiro():
        hoje = painel.agora().date()
        per = F.periodo(request.args.get("mes"), hoje)
        aba = request.args.get("aba", "visao")
        aba = aba if aba in ABAS else "visao"
        erros = []

        def tentar(fn, padrao):
            try:
                return fn()
            except Exception as e:
                erros.append(str(e))
                return padrao

        ctx = {"aba": aba, "per": per, "hoje": hoje.isoformat(), "msg": request.args.get("msg"),
               "ok": request.args.get("ok") == "1", "SIT": SIT_PARCELA, "SIT_D": SIT_DESPESA,
               "res": None, "barras": [], "proximos": [], "lista": [], "totais": {}, "formas": [], "cats": [],
               "sit": request.args.get("sit", ""), "q": (request.args.get("q") or "").strip(),
               "st": request.args.get("st", ""), "cat": request.args.get("cat", "")}

        def resumo():
            r = db.rpc("resumo_financeiro", {"p_ini": per["ini"].isoformat(), "p_fim": per["fim"].isoformat()})
            return r[0] if r else None

        if aba == "visao":
            ctx["res"] = tentar(resumo, None)
            ctx["barras"] = _barras(tentar(lambda: db.rpc("fluxo_mensal", {"p_meses": 6}), []))
            ctx["proximos"] = tentar(lambda: db.select("v_contas_receber", {
                "select": "id,pedido_id,pedido_numero,cliente_nome,descricao,vencimento,saldo,situacao",
                "saldo": "gt.0", "order": "vencimento.asc", "limit": "6"}), [])

        elif aba == "receber":
            params = {"select": "id,pedido_id,pedido_numero,cliente_nome,descricao,valor,vencimento,valor_recebido,saldo,situacao",
                      "order": "vencimento.asc", "limit": "300"}
            sit = ctx["sit"]
            if sit == "em_atraso":
                params["situacao"] = "eq.em_atraso"
            elif sit == "a_vencer":
                params["situacao"] = "in.(a_vencer,parcialmente_paga)"
            elif sit == "pagas":
                params.update(situacao="eq.paga", order="vencimento.desc")
            else:
                params["saldo"] = "gt.0"
            limpo = re.sub(r"[,()*%\\#]", "", ctx["q"])
            if limpo:
                params["cliente_nome"] = f"ilike.*{limpo}*"
            lista = tentar(lambda: db.select("v_contas_receber", params), [])
            ctx["lista"] = lista
            ctx["totais"] = {"saldo": sum(float(x["saldo"]) for x in lista),
                             "vencido": sum(float(x["saldo"]) for x in lista if x["situacao"] == "em_atraso")}
            ctx["formas"] = _ler("formas_pagamento")

        elif aba == "despesas":
            params = {"select": "*,categoria:categorias_despesa(nome),forma:formas_pagamento(nome)",
                      "and": f"(data_despesa.gte.{per['ini']},data_despesa.lt.{per['fim']})",
                      "order": "data_despesa.desc,created_at.desc", "limit": "300"}
            if ctx["st"] in SIT_DESPESA:
                params["status"] = f"eq.{ctx['st']}"
            lista = tentar(lambda: db.select("despesas", params), [])
            ctx["lista"] = lista
            ctx["totais"] = F.totais_despesas(lista)
            ctx["formas"] = _ler("formas_pagamento")

        else:
            params = {"select": "*", "and": f"(data.gte.{per['ini']},data.lt.{per['fim']})",
                      "order": "data.asc,tipo.asc,id.asc", "limit": "1000"}
            if ctx["cat"]:
                params["categoria"] = f"eq.{ctx['cat']}"
            ctx["lista"] = tentar(lambda: db.select("v_fluxo_caixa", params), [])
            ctx["res"] = tentar(resumo, None)
            ctx["cats"] = ["Recebimentos"] + [c["nome"] for c in _ler("categorias_despesa")]

        ctx["erros"] = erros
        return render_template("financeiro.html", **ctx)

    def _form(despesa=None):
        hoje = painel.agora().date()
        cats, formas = _ler("categorias_despesa"), _ler("formas_pagamento")
        erro, v = None, {}
        if despesa:
            v = dict(despesa)
        else:
            v = {"data_despesa": hoje.isoformat(), "situacao": "paga"}
        if request.method == "POST":
            f = request.form.to_dict()
            if despesa:
                dados, erro = F.validar_edicao_despesa(f, hoje)
                if not erro:
                    try:
                        db.update("despesas", {"id": f"eq.{despesa['id']}"}, dados)
                        return _voltar("despesas", dados["data_despesa"][:7], "Despesa atualizada.", True)
                    except RuntimeError as e:
                        erro = mensagem_erro(e)
            else:
                linhas, erro = F.validar_despesa(f, hoje)
                if not erro:
                    try:
                        db.insert("despesas", linhas)
                        n = len(linhas)
                        return _voltar("despesas", linhas[0]["data_despesa"][:7],
                                       "Despesa registrada." if n == 1 else f"Despesa registrada e prevista para os próximos {n - 1} meses.", True)
                    except RuntimeError as e:
                        erro = mensagem_erro(e)
            v = {**v, **f}
        return render_template("despesa_form.html", v=v, erro=erro, cats=cats, formas=formas, editando=bool(despesa))

    @app.route("/despesas/nova", methods=["GET", "POST"])
    def despesa_nova():
        return _form()

    def _buscar(did):
        if not L.uuid_ou_none(did):
            abort(404)
        achou = db.select("despesas", {"select": "*", "id": f"eq.{did}"})
        if not achou:
            abort(404)
        return achou[0]

    @app.route("/despesas/<did>/editar", methods=["GET", "POST"])
    def despesa_editar(did):
        d = _buscar(did)
        if d["status"] == "cancelada":
            return _voltar("despesas", d["data_despesa"][:7], "Despesa cancelada não pode ser editada.")
        return _form(d)

    @app.route("/despesas/<did>/pagar", methods=["POST"])
    def despesa_pagar(did):
        d = _buscar(did)
        dados, erro = F.validar_pagamento(request.form, painel.agora().date())
        if erro:
            return _voltar("despesas", d["data_despesa"][:7], erro)
        try:
            db.update("despesas", {"id": f"eq.{did}", "status": "eq.pendente"}, {**dados, "status": "paga"})
        except RuntimeError as e:
            return _voltar("despesas", d["data_despesa"][:7], mensagem_erro(e))
        return _voltar("despesas", d["data_despesa"][:7], "Despesa marcada como paga.", True)

    @app.route("/despesas/<did>/cancelar", methods=["POST"])
    def despesa_cancelar(did):
        d = _buscar(did)
        try:
            db.update("despesas", {"id": f"eq.{did}", "status": "neq.cancelada"},
                      {"status": "cancelada", "motivo_cancelamento": (request.form.get("motivo") or "").strip() or None})
        except RuntimeError as e:
            return _voltar("despesas", d["data_despesa"][:7], mensagem_erro(e))
        return _voltar("despesas", d["data_despesa"][:7], "Despesa cancelada.", True)
