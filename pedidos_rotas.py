import re
from datetime import datetime, timezone
from decimal import Decimal

from flask import abort, jsonify, redirect, render_template, request, url_for

import configs
import db
import pagamento
import painel
import pedidos_logic as L
from calculadora import money, parse_num

SIT_PARCELA = {
    "paga": ("Paga", "c-ok"), "em_atraso": ("Em atraso", "c-per"), "parcialmente_paga": ("Parcial", "c-amb"),
    "a_vencer": ("A vencer", "c-mud"), "cancelada": ("Cancelada", "c-mud"),
}


def mensagem_erro(e):
    m = re.search(r'"message":\s*"(.*?)"', str(e))
    if m:
        return m.group(1).replace('\\"', '"')
    texto = str(e)
    return "Não foi possível concluir a operação." if texto.startswith("Erro do banco") else texto


def _voltar(pid, aba, msg=None, ok=False):
    args = {"pid": pid, "aba": aba}
    if msg:
        args.update(msg=msg, ok=1 if ok else 0)
    return redirect(url_for("pedido_detalhe", **args))


def _listas():
    def ler(tabela):
        try:
            return db.select(tabela, {"select": "id,nome", "ativo": "eq.true", "order": "nome.asc"})
        except Exception:
            return []
    return ler("tipos_servico"), ler("formas_pagamento")


def registrar(app):
    @app.route("/pedidos")
    def pedidos():
        q = (request.args.get("q") or "").strip()
        op, fin = request.args.get("op", ""), request.args.get("fin", "")
        params = {"select": "id,numero,cliente_nome,tipo_servico,data_fechamento,valor_total,valor_recebido,"
                            "saldo_pendente,status_operacional,status_financeiro",
                  "order": "numero.desc", "limit": "200"}
        if op in painel.STATUS_OP:
            params["status_operacional"] = f"eq.{op}"
        if fin in painel.STATUS_FIN:
            params["status_financeiro"] = f"eq.{fin}"
        limpo = re.sub(r"[,()*%\\#]", "", q)
        if limpo:
            partes = [f"cliente_nome.ilike.*{limpo}*"]
            if limpo.isdigit() and len(limpo) < 9:
                partes.append(f"numero.eq.{limpo}")
            params["or"] = f"({','.join(partes)})"
        lista, erro = [], None
        try:
            lista = db.select("v_pedidos_resumo", params)
        except Exception as e:
            erro = str(e)
        return render_template("pedidos.html", lista=lista, erro=erro, q=q, op=op, fin=fin)

    @app.route("/pedidos/novo", methods=["GET", "POST"])
    def pedido_novo():
        orc = None
        oid = L.uuid_ou_none(request.values.get("orcamento") or request.values.get("orcamento_id"))
        if oid:
            achou = db.select("orcamentos", {"select": "*", "id": f"eq.{oid}"})
            orc = achou[0] if achou else None
            if orc and orc.get("pedido_id"):
                return redirect(url_for("pedido_detalhe", pid=orc["pedido_id"]))
        tipos, formas = _listas()
        regras = configs.carregar_pagamento()
        erro = None
        if request.method == "POST":
            valores = request.form.to_dict()
            dados, _, erro = L.validar_pedido(valores, regras=regras)
            if not erro:
                if orc:
                    dados["itens"] = L.itens_do_orcamento(orc)
                    dados["pedido"]["orcamento_id"] = orc["id"]
                try:
                    pid = db.rpc("fechar_pedido", {"p": dados})
                    return redirect(url_for("pedido_detalhe", pid=pid))
                except RuntimeError as e:
                    erro = mensagem_erro(e)
        else:
            valores = {"condicao_pagamento": regras["condicao_padrao"],
                       "data_fechamento": painel.agora().date().isoformat()}
            if orc:
                import pdf_orcamento
                servicos = [i["servico"] for i in pdf_orcamento.itens_para_pdf(orc["itens"], orc["total"])]
                valores.update(cliente_nome=orc["cliente_nome"], descricao="; ".join(servicos),
                               valor_bruto=f"{Decimal(str(orc['total'])):.2f}".replace(".", ","))
        return render_template("pedido_form.html", v=valores, erro=erro, orc=orc, tipos=tipos, formas=formas,
                               condicoes=pagamento.condicoes_ativas(regras), regras=regras)

    @app.route("/api/pedidos/previa", methods=["POST"])
    def pedido_previa():
        f = request.get_json(silent=True) or {}
        dados, parcelas, erro = L.validar_pedido({**f, "cliente_nome": "x"}, regras=configs.carregar_pagamento())
        if erro:
            return jsonify({"erro": erro})
        p = dados["pedido"]
        liquido = money(Decimal(p["valor_bruto"]) - Decimal(p["desconto"]))
        return jsonify({"parcelas": parcelas, "total": str(liquido)})

    @app.route("/pedidos/<pid>")
    def pedido_detalhe(pid):
        if not L.uuid_ou_none(pid):
            abort(404)
        achou = db.select("pedidos", {
            "select": "*,tipo:tipos_servico(nome),itens:itens_pedido(descricao,quantidade,valor_unitario)",
            "id": f"eq.{pid}"})
        if not achou:
            abort(404)
        resumo = db.select("v_pedidos_resumo", {"select": "*", "id": f"eq.{pid}"})[0]

        def tentar(fn):
            try:
                return fn()
            except Exception:
                return []
        parcelas = tentar(lambda: db.select("v_parcelas", {"pedido_id": f"eq.{pid}", "order": "numero.asc"}))
        receb = tentar(lambda: db.select("recebimentos", {
            "select": "id,valor,data_recebimento,estornado,motivo_estorno,parcela_id,forma:formas_pagamento(nome)",
            "pedido_id": f"eq.{pid}", "order": "data_recebimento.desc,created_at.desc"}))
        eventos = tentar(lambda: db.select("historico", {
            "select": "tabela,acao,dados_antes,dados_depois,criado_em", "pedido_id": f"eq.{pid}",
            "order": "criado_em.desc", "limit": "150"}))
        _, formas = _listas()
        aba = request.args.get("aba", "resumo")
        return render_template(
            "pedido_detalhe.html", p=achou[0], r=resumo, parcelas=parcelas, receb=receb, formas=formas,
            historico=L.formatar_historico(eventos), aba=aba if aba in ("resumo", "financeiro", "execucao", "historico") else "resumo",
            msg=request.args.get("msg"), ok=request.args.get("ok") == "1", SIT=SIT_PARCELA,
            condicoes=configs.carregar_pagamento()["rotulos"], hoje=painel.agora().date().isoformat())

    @app.route("/pedidos/<pid>/receber", methods=["POST"])
    def pedido_receber(pid):
        if not L.uuid_ou_none(pid):
            abort(404)
        do_financeiro = request.form.get("voltar") == "financeiro"

        def destino(msg, ok=False):
            if do_financeiro:
                return redirect(url_for("financeiro", aba="receber", sit=request.form.get("sit", ""),
                                        msg=msg, ok=1 if ok else 0))
            return _voltar(pid, "financeiro", msg, ok)
        try:
            valor = parse_num(request.form.get("valor"))
            if not valor or valor <= 0:
                raise ValueError("Informe o valor recebido.")
            data = L.parse_data(request.form.get("data")) or painel.agora().date()
            db.insert("recebimentos", {
                "pedido_id": pid, "parcela_id": L.uuid_ou_none(request.form.get("parcela_id")),
                "valor": str(money(valor)), "data_recebimento": data.isoformat(),
                "forma_pagamento_id": L.uuid_ou_none(request.form.get("forma_pagamento_id"))})
        except ValueError as e:
            return destino(str(e))
        except RuntimeError as e:
            return destino(mensagem_erro(e))
        return destino("Recebimento registrado.", True)

    @app.route("/pedidos/<pid>/estornar", methods=["POST"])
    def pedido_estornar(pid):
        rid = L.uuid_ou_none(request.form.get("recebimento_id"))
        if not L.uuid_ou_none(pid) or not rid:
            abort(404)
        try:
            db.update("recebimentos", {"id": f"eq.{rid}", "pedido_id": f"eq.{pid}", "estornado": "eq.false"},
                      {"estornado": True, "estornado_em": datetime.now(timezone.utc).isoformat(),
                       "motivo_estorno": (request.form.get("motivo") or "").strip() or None})
        except RuntimeError as e:
            return _voltar(pid, "financeiro", mensagem_erro(e))
        return _voltar(pid, "financeiro", "Recebimento estornado.", ok=True)

    @app.route("/pedidos/<pid>/vencimento", methods=["POST"])
    def pedido_vencimento(pid):
        parc = L.uuid_ou_none(request.form.get("parcela_id"))
        if not L.uuid_ou_none(pid) or not parc:
            abort(404)
        try:
            venc = L.parse_data(request.form.get("vencimento"))
            if not venc:
                raise ValueError("Informe a nova data de vencimento.")
            db.update("parcelas", {"id": f"eq.{parc}", "pedido_id": f"eq.{pid}"}, {"vencimento": venc.isoformat()})
        except ValueError as e:
            return _voltar(pid, "financeiro", str(e))
        except RuntimeError as e:
            return _voltar(pid, "financeiro", mensagem_erro(e))
        return _voltar(pid, "financeiro", "Vencimento atualizado.", ok=True)

    @app.route("/pedidos/<pid>/status", methods=["POST"])
    def pedido_status(pid):
        if not L.uuid_ou_none(pid):
            abort(404)
        novo = request.form.get("status_operacional")
        if novo not in painel.STATUS_OP:
            return _voltar(pid, "execucao", "Status inválido.")
        if novo == "cancelado":
            return _voltar(pid, "execucao", "Para cancelar use o botão “Cancelar pedido”, abaixo.")
        atual = db.select("pedidos", {"select": "status_operacional", "id": f"eq.{pid}"})
        if atual and atual[0]["status_operacional"] == "cancelado":
            return _voltar(pid, "execucao", "Pedido cancelado. Reative o pedido para mudar o andamento.")
        try:
            prev = L.parse_data(request.form.get("data_prevista"))
            db.update("pedidos", {"id": f"eq.{pid}"},
                      {"status_operacional": novo, "data_prevista": prev.isoformat() if prev else None})
        except ValueError as e:
            return _voltar(pid, "execucao", str(e))
        except RuntimeError as e:
            return _voltar(pid, "execucao", mensagem_erro(e))
        return _voltar(pid, "execucao", "Execução atualizada.", ok=True)

    def _pedido_ou_404(pid):
        if not L.uuid_ou_none(pid):
            abort(404)
        achou = db.select("pedidos", {"select": "*", "id": f"eq.{pid}"})
        if not achou:
            abort(404)
        return achou[0]

    @app.route("/pedidos/<pid>/editar", methods=["GET", "POST"])
    def pedido_editar(pid):
        p = _pedido_ou_404(pid)
        if p["status_operacional"] == "cancelado":
            return _voltar(pid, "resumo", "Pedido cancelado não pode ser editado. Reative o pedido primeiro.")
        tipos, _ = _listas()
        erro = None
        if request.method == "POST":
            valores = request.form.to_dict()
            dados, erro = L.validar_edicao(valores)
            if not erro:
                for k in ("cliente_telefone", "descricao", "endereco_servico", "observacoes"):
                    dados[k] = dados[k] or None
                try:
                    db.update("pedidos", {"id": f"eq.{pid}"}, dados)
                    return _voltar(pid, "resumo", "Pedido atualizado.", ok=True)
                except RuntimeError as e:
                    erro = mensagem_erro(e)
        else:
            valores = {k: ("" if p.get(k) is None else str(p[k])) for k in (
                "cliente_nome", "cliente_telefone", "tipo_servico_id", "descricao", "endereco_servico",
                "data_fechamento", "data_prevista", "observacoes")}
        return render_template("pedido_editar.html", p=p, v=valores, erro=erro, tipos=tipos)

    @app.route("/pedidos/<pid>/renegociar", methods=["GET", "POST"])
    def pedido_renegociar(pid):
        p = _pedido_ou_404(pid)
        if p["status_operacional"] == "cancelado":
            return _voltar(pid, "financeiro", "Pedido cancelado. Reative o pedido antes de refazer as parcelas.")
        regras = configs.carregar_pagamento()
        try:
            parcelas = db.select("v_parcelas", {"pedido_id": f"eq.{pid}", "order": "numero.asc"})
            resumo = db.select("v_pedidos_resumo", {"select": "*", "id": f"eq.{pid}"})[0]
        except RuntimeError as e:
            return _voltar(pid, "financeiro", mensagem_erro(e))
        erro, previa = None, None
        if request.method == "POST":
            valores = request.form.to_dict()
            dados, novas, erro = L.validar_renegociacao(valores, parcelas, resumo["valor_recebido"], regras=regras)
            if not erro:
                if request.form.get("confirmar") == "1":
                    try:
                        db.rpc("renegociar_pedido", {"pedido_id": pid, "dados": dados})
                        return _voltar(pid, "financeiro", "Parcelas refeitas.", ok=True)
                    except RuntimeError as e:
                        erro = mensagem_erro(e)
                else:
                    previa = {"novas": novas, "total": str(money(Decimal(dados["valor_bruto"]) - Decimal(dados["desconto"])))}
        else:
            brl_txt = lambda v: f"{Decimal(str(v)):.2f}".replace(".", ",")
            valores = {"valor_bruto": brl_txt(p["valor_bruto"]), "desconto": brl_txt(p["desconto"]) if Decimal(str(p["desconto"])) else "",
                       "condicao_pagamento": regras["condicao_padrao"], "data_prevista": p.get("data_prevista") or ""}
        ativas = [x for x in parcelas if not x["cancelada"]]
        return render_template("pedido_renegociar.html", p=p, r=resumo, v=valores, erro=erro, previa=previa,
                               travadas=L.parcelas_travadas(parcelas), ativas=ativas, regras=regras,
                               condicoes=pagamento.condicoes_ativas(regras), SIT=SIT_PARCELA)

    @app.route("/pedidos/<pid>/cancelar", methods=["POST"])
    def pedido_cancelar(pid):
        if not L.uuid_ou_none(pid):
            abort(404)
        motivo = " ".join((request.form.get("motivo") or "").split())
        if len(motivo) < 3:
            return _voltar(pid, "execucao", "Informe o motivo do cancelamento.")
        try:
            db.rpc("cancelar_pedido", {"p_id": pid, "p_motivo": motivo})
        except RuntimeError as e:
            return _voltar(pid, "execucao", mensagem_erro(e))
        return _voltar(pid, "execucao", "Pedido cancelado. As parcelas em aberto e as visitas pendentes também foram canceladas.", ok=True)

    @app.route("/pedidos/<pid>/reativar", methods=["POST"])
    def pedido_reativar(pid):
        if not L.uuid_ou_none(pid):
            abort(404)
        try:
            db.rpc("reativar_pedido", {"p_id": pid})
        except RuntimeError as e:
            return _voltar(pid, "execucao", mensagem_erro(e))
        return _voltar(pid, "financeiro", "Pedido reativado. Agora refaça as parcelas em “Refazer parcelas”.", ok=True)
