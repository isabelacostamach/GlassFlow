import json
import re
import unicodedata
import uuid
from datetime import datetime

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from flask import Flask, Response, abort, g, jsonify, redirect, render_template, request, url_for

import app_formatos
import auth
import configs
import db
import painel
import pdf_orcamento
from calculadora import calcular_orcamento

app = Flask(__name__, static_folder="public", static_url_path="", template_folder="templates")

MENU = [
    ("dashboard", "Dashboard", "home"),
    ("orcamento_novo", "Orçamento", "calculator"),
    ("pedidos", "Pedidos", "clipboard"),
    ("agenda", "Agenda", "calendar"),
    ("financeiro", "Financeiro", "wallet"),
    ("relatorios", "Relatórios", "chart"),
]
MENU_GERAL = [("configuracoes", "Configurações", "settings")]

ICONES = {
    "home": '<path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><polyline points="9 22 9 12 15 12 15 22"/>',
    "clipboard": '<rect width="8" height="4" x="8" y="2" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="M12 11h4"/><path d="M12 16h4"/><path d="M8 11h.01"/><path d="M8 16h.01"/>',
    "calendar": '<path d="M8 2v4"/><path d="M16 2v4"/><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M3 10h18"/>',
    "wallet": '<path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1"/><path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"/>',
    "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    "chart": '<path d="M3 3v18h18"/><path d="M18 17V9"/><path d="M13 17V5"/><path d="M8 17v-3"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
    "plus": '<path d="M5 12h14"/><path d="M12 5v14"/>',
    "arrow": '<path d="M7 7h10v10"/><path d="M7 17 17 7"/>',
    "calculator": '<rect width="16" height="20" x="4" y="2" rx="2"/><line x1="8" x2="16" y1="6" y2="6"/><path d="M16 14v4"/><path d="M16 10h.01"/><path d="M12 10h.01"/><path d="M8 10h.01"/><path d="M12 14h.01"/><path d="M8 14h.01"/><path d="M12 18h.01"/><path d="M8 18h.01"/>',
    "grid": '<rect width="7" height="7" x="3" y="3" rx="1"/><rect width="7" height="7" x="14" y="3" rx="1"/><rect width="7" height="7" x="14" y="14" rx="1"/><rect width="7" height="7" x="3" y="14" rx="1"/>',
    "wrench": '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94z"/>',
    "clock": '<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>',
    "check": '<path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="m9 11 3 3L22 4"/>',
    "alert": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    "trend": '<polyline points="22 7 13.5 15.5 8.5 10.5 2 17"/><polyline points="16 7 22 7 22 13"/>',
    "receipt": '<path d="M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1Z"/><path d="M16 8h-6a2 2 0 1 0 0 4h4a2 2 0 1 1 0 4H8"/><path d="M12 17.5v-11"/>',
    "banknote": '<rect width="20" height="12" x="2" y="6" rx="2"/><circle cx="12" cy="12" r="2"/><path d="M6 12h.01M18 12h.01"/>',
    "hourglass": '<path d="M5 22h14"/><path d="M5 2h14"/><path d="M17 22v-4.172a2 2 0 0 0-.586-1.414L12 12l-4.414 4.414A2 2 0 0 0 7 17.828V22"/><path d="M7 2v4.172a2 2 0 0 0 .586 1.414L12 12l4.414-4.414A2 2 0 0 0 17 6.172V2"/>',
    "x": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    "logout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" x2="9" y1="12" y2="12"/>',
    "chevron": '<path d="m6 9 6 6 6-6"/>',
    "list": '<path d="M8 6h13"/><path d="M8 12h13"/><path d="M8 18h13"/><path d="M3 6h.01"/><path d="M3 12h.01"/><path d="M3 18h.01"/>',
    "search": '<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>',
    "phone": '<path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/>',
    "mail": '<rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>',
    "pin": '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
    "chat": '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/>',
    "edit": '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/>',
    "note": '<path d="M15 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/><path d="M9 13h6"/><path d="M9 17h4"/>',
}


@app.template_filter("brl")
def brl(v):
    return app_formatos.brl(v)


@app.template_filter("brl_curto")
def brl_curto(v):
    n = float(v or 0)
    if n >= 1_000_000:
        return f"R$ {n / 1_000_000:.1f} mi".replace(".", ",")
    if n >= 1000:
        t = f"{n / 1000:.1f}".replace(".", ",")
        return f"R$ {t.removesuffix(',0')} mil"
    return f"R$ {n:.0f}"


@app.template_filter("data_br")
def data_br(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[0:4]}" if iso else ""


@app.template_filter("dia")
def dia(iso):
    return iso[8:10]


@app.template_filter("mes_abrev")
def mes_abrev(iso):
    return painel.MESES[int(iso[5:7]) - 1].upper()


@app.template_filter("iniciais")
def iniciais(nome):
    partes = [p for p in (nome or "?").split() if p]
    return (partes[0][0] + (partes[-1][0] if len(partes) > 1 else "")).upper()


@app.context_processor
def globais():
    return {"MENU": MENU, "MENU_GERAL": MENU_GERAL, "ICONES": ICONES,
            "STATUS_OP": painel.STATUS_OP, "STATUS_FIN": painel.STATUS_FIN,
            "protegido": bool(g.get("usuario")), "usuario": g.get("usuario")}


auth.registrar(app)


@app.errorhandler(RuntimeError)
def erro_configuracao(e):
    return render_template("erro.html", msg=str(e)), 500


@app.route("/")
def home():
    return redirect(url_for("dashboard"))


@app.route("/dashboard")
def dashboard():
    demo = request.args.get("demo") == "1"
    agora = painel.agora()
    dados = painel.carregar(demo)
    return render_template("dashboard.html", d=dados, demo=demo,
                           saudacao=painel.saudacao(agora.hour),
                           data_hoje=painel.data_extenso(agora.date()),
                           mes_atual=painel.MESES_LONGO[agora.month - 1])


ENTRADA_CAMPOS = ("tipo", "nome_exibido", "largura", "altura", "qtd", "cor", "bisote")


def _uuid_ok(v):
    try:
        uuid.UUID(str(v))
        return True
    except ValueError:
        return False


def _orc_volta(msg=None, ok=False):
    args = {"msg": msg, "ok": 1 if ok else 0} if msg else {}
    return redirect(url_for("orcamentos", **args))


def _itens_com_entrada(calculados, brutos):
    saida = []
    for it in calculados:
        i = it.get("indice", -1)
        bruto = brutos[i] if isinstance(i, int) and 0 <= i < len(brutos) and isinstance(brutos[i], dict) else {}
        saida.append({**it, "entrada": {k: bruto[k] for k in ENTRADA_CAMPOS if k in bruto}})
    return saida


def _orcamento_editavel(oid):
    if not _uuid_ok(oid):
        return None, "Orçamento não encontrado."
    achou = db.select("orcamentos", {"select": "*", "id": f"eq.{oid}"})
    if not achou:
        return None, "Orçamento não encontrado."
    o = achou[0]
    if o.get("pedido_id"):
        return None, "Este orçamento já virou pedido. Para mudar valores, use “Refazer parcelas” no pedido."
    itens = o.get("itens") or []
    if not itens or not all(isinstance(it, dict) and it.get("entrada") for it in itens):
        return None, "Este orçamento foi salvo numa versão antiga e os itens não podem ser reabertos. Dá para corrigir só o nome e as observações, ou criar um novo."
    return o, None


@app.route("/orcamento")
def orcamento_novo():
    cfg = configs.carregar_calc()
    tipos = [{"id": k, "nome": v["nome"], "bisote": v.get("permite_bisote", False), "cor": v.get("permite_cor", True),
              "altura_padrao": str(v["altura_padrao"]).replace(".", ",") if "altura_padrao" in v else ""}
             for k, v in cfg.TIPOS.items()]
    cores = [{"id": k, "nome": v["nome"]} for k, v in cfg.CORES.items()]
    acrescimos = [int(a * 100) if (a * 100) == int(a * 100) else float(a * 100) for a in cfg.ACRESCIMOS]
    padrao = cfg.ACRESCIMO_PADRAO * 100
    edicao = None
    eid = request.args.get("editar")
    if eid:
        o, motivo = _orcamento_editavel(eid)
        if motivo:
            return _orc_volta(motivo)
        edicao = {"id": o["id"], "numero": o["numero"], "cliente": o["cliente_nome"], "obs": o.get("observacoes") or "",
                  "acrescimo": float(o["acrescimo_pct"]), "itens": [it["entrada"] for it in o["itens"]]}
    return render_template("orcamento_novo.html", tipos=tipos, cores=cores, acrescimos=acrescimos, edicao=edicao,
                           acr_padrao=int(padrao) if padrao == int(padrao) else float(padrao))


@app.route("/api/orcamento/calcular", methods=["POST"])
def api_calcular():
    dados = request.get_json(silent=True) or {}
    try:
        return jsonify(calcular_orcamento(dados.get("itens", []), dados.get("acrescimo", 10), configs.carregar_calc()))
    except ValueError as e:
        return jsonify({"erro": str(e)}), 400


@app.route("/api/orcamento/salvar", methods=["POST"])
def api_salvar():
    dados = request.get_json(silent=True) or {}
    cliente = (dados.get("cliente") or "").strip()
    if not cliente:
        return jsonify({"erro": "Informe o nome do cliente."}), 400
    itens = dados.get("itens", [])
    try:
        r = calcular_orcamento(itens, dados.get("acrescimo", 10), configs.carregar_calc())
    except ValueError as e:
        return jsonify({"erro": str(e)}), 400
    if r["tem_erros"] or not r["itens"]:
        return jsonify({"erro": "Corrija os itens com erro antes de salvar."}), 400
    payload = {
        "cliente_nome": cliente,
        "itens": _itens_com_entrada(r["itens"], itens),
        "subtotal": r["subtotal"],
        "acrescimo_pct": r["acrescimo_pct"],
        "total": r["total"],
        "observacoes": (dados.get("observacoes") or "").strip() or None,
    }
    try:
        if dados.get("id"):
            o, motivo = _orcamento_editavel(dados["id"])
            if motivo:
                return jsonify({"erro": motivo}), 400
            db.update("orcamentos", {"id": f"eq.{o['id']}"}, payload)
        else:
            db.insert("orcamentos", payload)
    except Exception as e:
        return jsonify({"erro": str(e)}), 500
    return jsonify({"ok": True})


@app.route("/orcamentos")
def orcamentos():
    lista, erro = [], None
    try:
        lista = db.select("orcamentos", {"select": "*", "order": "created_at.desc", "limit": "100"})
    except Exception as e:
        erro = str(e)
    return render_template("orcamentos.html", lista=lista, erro=erro, msg=request.args.get("msg"),
                           ok=request.args.get("ok") == "1")


@app.route("/orcamentos/<oid>/dados", methods=["POST"])
def orcamento_dados(oid):
    if not _uuid_ok(oid):
        abort(404)
    achou = db.select("orcamentos", {"select": "id,pedido_id", "id": f"eq.{oid}"})
    if not achou:
        abort(404)
    if achou[0].get("pedido_id"):
        return _orc_volta("Este orçamento já virou pedido e não pode ser alterado.")
    cliente = " ".join((request.form.get("cliente_nome") or "").split())
    if len(cliente) < 2:
        return _orc_volta("Informe o nome do cliente.")
    try:
        db.update("orcamentos", {"id": f"eq.{oid}"},
                  {"cliente_nome": cliente, "observacoes": (request.form.get("observacoes") or "").strip() or None})
    except RuntimeError as e:
        return _orc_volta(str(e))
    return _orc_volta("Orçamento atualizado.", True)


@app.route("/orcamentos/<oid>/status", methods=["POST"])
def orcamento_status(oid):
    novo = request.form.get("status")
    if not _uuid_ok(oid) or novo not in ("aberto", "recusado"):
        abort(404)
    achou = db.select("orcamentos", {"select": "id,pedido_id", "id": f"eq.{oid}"})
    if not achou:
        abort(404)
    if achou[0].get("pedido_id"):
        return _orc_volta("Este orçamento já virou pedido.")
    try:
        db.update("orcamentos", {"id": f"eq.{oid}"}, {"status": novo})
    except RuntimeError as e:
        return _orc_volta(str(e))
    return _orc_volta("Orçamento marcado como recusado." if novo == "recusado" else "Orçamento reaberto.", True)


@app.route("/orcamentos/<oid>/excluir", methods=["POST"])
def orcamento_excluir(oid):
    if not _uuid_ok(oid):
        abort(404)
    achou = db.select("orcamentos", {"select": "id,pedido_id,cliente_nome", "id": f"eq.{oid}"})
    if not achou:
        abort(404)
    if achou[0].get("pedido_id"):
        return _orc_volta("Este orçamento já virou pedido e não pode ser excluído. Para desistir, cancele o pedido.")
    try:
        db.delete("orcamentos", {"id": f"eq.{oid}"})
    except RuntimeError as e:
        if "23503" in str(e) or "foreign key" in str(e):
            return _orc_volta("Este orçamento está ligado a um pedido e não pode ser excluído.")
        return _orc_volta(str(e))
    return _orc_volta(f"Orçamento de {achou[0]['cliente_nome']} excluído.", True)


def _resposta_pdf(pdf, cliente):
    nome = unicodedata.normalize("NFKD", f"Orcamento - {cliente}").encode("ascii", "ignore").decode()
    nome = re.sub(r"[^A-Za-z0-9 _.-]", "", nome).strip() or "Orcamento"
    return Response(pdf, mimetype="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{nome}.pdf"'})


@app.route("/orcamento/pdf", methods=["POST"])
def orcamento_pdf():
    try:
        dados = json.loads(request.form.get("payload", "{}"))
    except ValueError:
        return "Dados inválidos.", 400
    cliente = (dados.get("cliente") or "").strip()
    if not cliente:
        return "Informe o nome do cliente.", 400
    try:
        r = calcular_orcamento(dados.get("itens", []), dados.get("acrescimo", 10), configs.carregar_calc())
        itens = pdf_orcamento.itens_para_pdf(r["itens"], r["total"])
        pdf = pdf_orcamento.gerar_pdf(cliente, itens, r["total"], painel.agora().strftime("%d/%m/%Y"), configs.carregar_empresa())
    except ValueError as e:
        return str(e), 400
    return _resposta_pdf(pdf, cliente)


@app.route("/orcamentos/<oid>/pdf")
def orcamento_salvo_pdf(oid):
    try:
        uuid.UUID(oid)
    except ValueError:
        abort(404)
    achou = db.select("orcamentos", {"select": "*", "id": f"eq.{oid}"})
    if not achou:
        abort(404)
    o = achou[0]
    criado = datetime.fromisoformat(o["created_at"].replace("Z", "+00:00")).astimezone(painel.BR)
    try:
        pdf = pdf_orcamento.gerar_pdf(o["cliente_nome"], pdf_orcamento.itens_para_pdf(o["itens"], o["total"]),
                                      o["total"], criado.strftime("%d/%m/%Y"), configs.carregar_empresa())
    except ValueError as e:
        return str(e), 400
    return _resposta_pdf(pdf, o["cliente_nome"])


EM_BREVE = {}


def _em_breve(chave):
    def view():
        t, d = EM_BREVE[chave]
        return render_template("embreve.html", titulo=t, descricao=d)
    view.__name__ = chave
    return view


import pedidos_rotas
pedidos_rotas.registrar(app)
import financeiro_rotas
financeiro_rotas.registrar(app)
import configuracoes_rotas
configuracoes_rotas.registrar(app)
import relatorios_rotas
relatorios_rotas.registrar(app)
import agenda_rotas
agenda_rotas.registrar(app)

for _k in EM_BREVE:
    app.add_url_rule(f"/{_k}", _k, _em_breve(_k))

if __name__ == "__main__":
    import init_db
    _codigo = init_db.inicializar()
    if _codigo:
        init_db.mostrar_codigo(_codigo)
    app.run(debug=True)
