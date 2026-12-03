import os

from flask import abort, redirect, render_template, request, url_for

import agenda_logic as A
import db
import financeiro_logic as F
import painel
import pedidos_logic as L
from pedidos_rotas import mensagem_erro

ABAS = ("calendario", "lista")
CAMPOS = ("tipo,data,hora_inicio,hora_fim,titulo,cliente_nome,endereco,observacoes,status,pedido_id,"
          "id,pedido:pedidos(numero),tecnico:tecnicos(nome),cliente:clientes(nome)")


def calendario_id():
    return (os.environ.get("GOOGLE_CALENDAR_ID") or "agenda.demo@example.com").strip()


def _ler(tabela, campos="id,nome", extra=None):
    try:
        return db.select(tabela, {"select": campos, **(extra or {})})
    except Exception:
        return []


def _voltar(mes=None, msg=None, ok=False):
    args = {"aba": "lista"}
    if mes:
        args["mes"] = mes
    if msg:
        args.update(msg=msg, ok=1 if ok else 0)
    return redirect(url_for("agenda", **args))


def registrar(app):
    @app.route("/agenda")
    def agenda():
        hoje = painel.agora().date()
        aba = request.args.get("aba", "calendario")
        aba = aba if aba in ABAS else "calendario"
        per = F.periodo(request.args.get("mes"), hoje)
        tipo = request.args.get("tipo", "")
        modo = request.args.get("modo", "")
        cal = calendario_id()
        ctx = {"aba": aba, "per": per, "tipo": tipo, "modo": modo, "grupos": [], "total": 0, "erro": None,
               "msg": request.args.get("msg"), "ok": request.args.get("ok") == "1",
               "embed": A.embed_url(cal, modo or "MONTH"), "cal_id": cal, "MODOS": A.MODOS,
               "TIPOS": A.TIPOS, "SIT": A.STATUS, "hoje": hoje.isoformat()}
        if aba == "lista":
            params = {"select": CAMPOS, "order": "data.asc,hora_inicio.asc.nullsfirst",
                      "and": f"(data.gte.{per['ini'].isoformat()},data.lt.{per['fim'].isoformat()})"}
            if tipo in A.TIPOS:
                params["tipo"] = f"eq.{tipo}"
            try:
                linhas = db.select("agendamentos", params)
                for a in linhas:
                    a["nome"] = A.nome_exibicao(a)
                    a["numero"] = (a.get("pedido") or {}).get("numero")
                    a["google"] = A.link_google(a, cal, a["numero"])
                ctx["grupos"], ctx["total"] = A.agrupar_por_dia(linhas, hoje), len(linhas)
            except Exception as e:
                ctx["erro"] = str(e)
        return render_template("agenda.html", **ctx)

    def _form(atual=None):
        editando = atual is not None
        erro = None
        if request.method == "POST":
            valores = request.form.to_dict()
            dados, erro = A.validar_agendamento(valores)
            if not erro:
                try:
                    _completar_com_pedido(dados)
                    if editando:
                        db.update("agendamentos", {"id": f"eq.{atual['id']}"}, dados)
                        msg = "Compromisso atualizado."
                    else:
                        db.insert("agendamentos", dados)
                        msg = "Compromisso agendado."
                    return _voltar(dados["data"][:7], msg, True)
                except RuntimeError as e:
                    erro = mensagem_erro(e)
        else:
            valores = dict(atual or {})
            if not editando:
                valores.update(data=request.args.get("data") or painel.agora().date().isoformat(), tipo="visita_tecnica")
                pid = L.uuid_ou_none(request.args.get("pedido"))
                if pid:
                    valores["pedido_id"] = pid
                    p = _pedido(pid)
                    if p:
                        valores.update(cliente_nome=p.get("cliente_nome"), endereco=p.get("endereco_servico"))
            for k in ("hora_inicio", "hora_fim"):
                valores[k] = (valores.get(k) or "")[:5]
        pedidos = _ler("v_pedidos_resumo", "id,numero,cliente_nome", {"order": "numero.desc", "limit": "200"})
        tecnicos = _ler("tecnicos", extra={"ativo": "eq.true", "order": "nome.asc"})
        return render_template("agenda_form.html", v=valores, erro=erro, editando=editando, pedidos=pedidos,
                               tecnicos=tecnicos, TIPOS=A.TIPOS, SIT=A.STATUS)

    def _pedido(pid):
        achou = _ler("pedidos", "id,cliente_nome,endereco_servico", {"id": f"eq.{pid}"})
        return achou[0] if achou else None

    def _completar_com_pedido(dados):
        if dados.get("pedido_id") and not (dados.get("cliente_nome") and dados.get("endereco")):
            p = _pedido(dados["pedido_id"])
            if p:
                dados["cliente_nome"] = dados.get("cliente_nome") or p.get("cliente_nome")
                dados["endereco"] = dados.get("endereco") or p.get("endereco_servico")

    def _buscar(aid):
        if not L.uuid_ou_none(aid):
            abort(404)
        achou = db.select("agendamentos", {"select": "*", "id": f"eq.{aid}"})
        if not achou:
            abort(404)
        return achou[0]

    @app.route("/agenda/novo", methods=["GET", "POST"])
    def agenda_novo():
        return _form()

    @app.route("/agenda/<aid>/editar", methods=["GET", "POST"])
    def agenda_editar(aid):
        return _form(_buscar(aid))

    @app.route("/agenda/<aid>/status", methods=["POST"])
    def agenda_status(aid):
        a = _buscar(aid)
        novo = request.form.get("status")
        if novo not in A.STATUS:
            return _voltar(a["data"][:7], "Status inválido.")
        try:
            db.update("agendamentos", {"id": f"eq.{aid}"}, {"status": novo})
        except RuntimeError as e:
            return _voltar(a["data"][:7], mensagem_erro(e))
        return _voltar(a["data"][:7], "Status atualizado.", True)

    @app.route("/agenda/<aid>/excluir", methods=["POST"])
    def agenda_excluir(aid):
        a = _buscar(aid)
        try:
            db.delete("agendamentos", {"id": f"eq.{aid}"})
        except RuntimeError as e:
            return _voltar(a["data"][:7], mensagem_erro(e))
        return _voltar(a["data"][:7], "Compromisso excluído.", True)
