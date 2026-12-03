from datetime import datetime, timedelta, timezone

import db

BR = timezone(timedelta(hours=-3))
MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
MESES_LONGO = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
               "setembro", "outubro", "novembro", "dezembro"]
DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]

STATUS_OP = {
    "fechado": ("Fechado", "c-amb"), "aguardando_medicao": ("Aguard. medição", "c-amb"),
    "aguardando_material": ("Aguard. material", "c-amb"), "aguardando_agendamento": ("Aguard. agenda", "c-amb"),
    "agendado": ("Agendado", "c-mar"), "em_andamento": ("Em andamento", "c-mar"),
    "concluido": ("Concluído", "c-ok"), "cancelado": ("Cancelado", "c-mud"),
}
STATUS_FIN = {
    "nao_iniciado": ("Não iniciado", "c-mud"), "parcialmente_pago": ("Parcial", "c-amb"),
    "pago": ("Pago", "c-ok"), "em_atraso": ("Em atraso", "c-per"), "cancelado": ("Cancelado", "c-mud"),
}
AGUARDANDO = {"fechado", "aguardando_medicao", "aguardando_material", "aguardando_agendamento", "agendado"}
TIPOS_AGENDA = {"medicao": "Medição", "instalacao": "Instalação", "manutencao": "Manutenção",
                "entrega": "Entrega", "visita_tecnica": "Visita técnica"}


def agora():
    return datetime.now(BR)


def saudacao(h):
    return "Bom dia" if h < 12 else "Boa tarde" if h < 18 else "Boa noite"


def data_extenso(d):
    return f"{DIAS[d.weekday()]}, {d.day} de {MESES_LONGO[d.month - 1]}"


def serie_mensal(pedidos, hoje):
    chaves, a, m = [], hoje.year, hoje.month
    for _ in range(6):
        chaves.append((a, m))
        m -= 1
        if m == 0:
            m, a = 12, a - 1
    chaves.reverse()
    soma = {k: 0.0 for k in chaves}
    for p in pedidos:
        if p.get("status_operacional") == "cancelado" or not p.get("data_fechamento"):
            continue
        d = p["data_fechamento"]
        k = (int(d[:4]), int(d[5:7]))
        if k in soma:
            soma[k] += float(p.get("valor_total") or 0)
    mx = max(soma.values())
    barras = [{"mes": MESES[m - 1], "valor": soma[(a, m)],
               "pct": max(9, round(soma[(a, m)] / mx * 100)) if mx else 9,
               "atual": (a, m) == chaves[-1]} for a, m in chaves]
    atual, ant = soma[chaves[-1]], soma[chaves[-2]]
    delta = round((atual - ant) / ant * 100) if ant > 0 else None
    return barras, delta, mx > 0


def gauge(concluido, andamento, aguardando):
    total = concluido + andamento + aguardando
    segs, inicio = [], 0.0
    for nome, n, cor in (("Concluídos", concluido, "#101B3B"), ("Em andamento", andamento, "#E9A22B"),
                         ("Aguardando", aguardando, "url(#hach)")):
        comp = (n / total * 100) if total else 0
        segs.append({"nome": nome, "n": n, "cor": cor, "ini": round(inicio, 2),
                     "comp": round(max(comp - 1.6, 0), 2) if comp else 0})
        inicio += comp
    return {"total": total, "segs": segs}


def _tentar(erros, fn, padrao):
    try:
        return fn()
    except Exception as e:
        erros.append(str(e))
        return padrao


def exemplo():
    hoje = agora().date()
    pedidos = []
    valores = [21800, 34500, 28900, 41200, 37600, 48650]
    a, m = hoje.year, hoje.month
    for v in reversed(valores):
        pedidos.append({"status_operacional": "concluido", "data_fechamento": f"{a}-{m:02d}-10", "valor_total": v})
        m -= 1
        if m == 0:
            m, a = 12, a - 1
    barras, delta, _ = serie_mensal(pedidos, hoje)
    d = lambda n: (hoje + timedelta(days=n)).isoformat()
    return {
        "ind": {"faturamento_contratado": 48650, "total_recebido": 31200, "total_a_receber": 17450,
                "despesas_pagas": 9820, "saldo_caixa": 21380, "pedidos_em_andamento": 4,
                "pedidos_aguardando_execucao": 6, "servicos_concluidos": 9, "pedidos_pagamento_atrasado": 2},
        "barras": barras, "delta": delta, "tem_serie": True, "gauge": gauge(9, 4, 6), "tem_pedidos": True,
        "proximos": [
            {"data": d(1), "hora": "08:00", "tipo": "Instalação", "cliente": "Maria Souza", "pedido": 128},
            {"data": d(2), "hora": "14:30", "tipo": "Medição", "cliente": "Condomínio Aurora", "pedido": 131},
            {"data": d(4), "hora": "09:00", "tipo": "Entrega", "cliente": "João Pereira", "pedido": 125}],
        "ultimos": [
            {"numero": 133, "cliente": "Ana Lima", "servico": "Box de banheiro", "valor": 2450, "st_op": "fechado", "st_fin": "parcialmente_pago"},
            {"numero": 132, "cliente": "Carlos Mendes", "servico": "Sacada", "valor": 8900, "st_op": "aguardando_material", "st_fin": "parcialmente_pago"},
            {"numero": 131, "cliente": "Condomínio Aurora", "servico": "Guarda-corpo", "valor": 15600, "st_op": "aguardando_medicao", "st_fin": "nao_iniciado"},
            {"numero": 130, "cliente": "Paula Rocha", "servico": "Espelhos", "valor": 1380, "st_op": "concluido", "st_fin": "pago"},
            {"numero": 128, "cliente": "Maria Souza", "servico": "Portas e janelas", "valor": 4200, "st_op": "agendado", "st_fin": "parcialmente_pago"}],
        "atrasados": [
            {"numero": 119, "cliente": "Roberto Alves", "saldo": 1850},
            {"numero": 124, "cliente": "Fernanda Costa", "saldo": 920}],
        "erros": [],
    }


def carregar(demo=False):
    if demo:
        return exemplo()
    erros, hoje = [], agora().date()
    linhas = _tentar(erros, lambda: db.rpc("indicadores_mes"), [])
    ind = linhas[0] if linhas else None

    pedidos = _tentar(erros, lambda: db.select("pedidos", {
        "select": "status_operacional,data_fechamento,valor_total", "limit": "5000"}), [])
    barras, delta, tem_serie = serie_mensal(pedidos, hoje)
    ativos = [p for p in pedidos if p["status_operacional"] != "cancelado"]
    conc = sum(p["status_operacional"] == "concluido" for p in ativos)
    andam = sum(p["status_operacional"] == "em_andamento" for p in ativos)
    aguard = sum(p["status_operacional"] in AGUARDANDO for p in ativos)

    ultimos_raw = _tentar(erros, lambda: db.select("v_pedidos_resumo", {
        "select": "numero,cliente_nome,tipo_servico,valor_total,status_operacional,status_financeiro",
        "order": "created_at.desc", "limit": "5"}), [])
    ultimos = [{"numero": u["numero"], "cliente": u["cliente_nome"], "servico": u.get("tipo_servico") or "—",
                "valor": u["valor_total"], "st_op": u["status_operacional"], "st_fin": u["status_financeiro"]}
               for u in ultimos_raw]

    atr_raw = _tentar(erros, lambda: db.select("v_pedidos_resumo", {
        "select": "numero,cliente_nome,saldo_pendente", "status_financeiro": "eq.em_atraso",
        "order": "saldo_pendente.desc", "limit": "4"}), [])
    atrasados = [{"numero": a["numero"], "cliente": a["cliente_nome"], "saldo": a["saldo_pendente"]} for a in atr_raw]

    prox_raw = _tentar(erros, lambda: db.select("agendamentos", {
        "select": "tipo,data,hora_inicio,cliente_nome,titulo,cliente:clientes(nome),pedido:pedidos(numero)",
        "data": f"gte.{hoje.isoformat()}", "status": "in.(agendado,confirmado)",
        "order": "data.asc,hora_inicio.asc", "limit": "5"}), [])
    proximos = [{"data": p["data"], "hora": (p.get("hora_inicio") or "")[:5],
                 "tipo": TIPOS_AGENDA.get(p["tipo"], p["tipo"]),
                 "cliente": p.get("cliente_nome") or (p.get("cliente") or {}).get("nome") or p.get("titulo") or "—",
                 "pedido": (p.get("pedido") or {}).get("numero")} for p in prox_raw]

    return {"ind": ind, "barras": barras, "delta": delta, "tem_serie": tem_serie,
            "gauge": gauge(conc, andam, aguard), "tem_pedidos": bool(ativos),
            "proximos": proximos, "ultimos": ultimos, "atrasados": atrasados, "erros": erros}
