from flask import render_template, request

import db
import financeiro_logic as F
import painel
import relatorios_logic as R

ABAS = ("resumo", "dinheiro", "receber", "servicos")


def registrar(app):
    @app.route("/relatorios")
    def relatorios():
        hoje = painel.agora().date()
        per = F.periodo(request.args.get("mes"), hoje)
        aba = request.args.get("aba", "resumo")
        aba = aba if aba in ABAS else "resumo"
        d, erro = {}, None
        try:
            d = db.rpc("relatorio_geral", {"p_ini": per["ini"].isoformat(), "p_fim": per["fim"].isoformat(), "p_meses": 12}) or {}
            if isinstance(d, list):
                d = d[0] if d else {}
        except Exception as e:
            erro = str(e)
        return render_template("relatorios.html", aba=aba, per=per, d=d, erro=erro,
                               insights=R.gerar_insights(d) if d else [],
                               mensal=R.barras_mensais(d.get("mensal") or []))
