from app_formatos import brl

ORDEM = {"alerta": 0, "aviso": 1, "info": 2, "ok": 3}
STATUS_PRODUCAO = ("aguardando_material", "aguardando_agendamento", "agendado", "em_andamento")


def _f(v):
    return float(v or 0)


def _pct(v):
    return f"{v:.0f}".replace(".", ",") + "%"


def gerar_insights(d):
    out = []

    def add(nivel, titulo, texto, link=None, link_texto=None):
        out.append({"nivel": nivel, "titulo": titulo, "texto": texto, "link": link, "link_texto": link_texto})

    venc = d.get("vencido") or {}
    if _f(venc.get("valor")) > 0:
        maior = venc.get("maior") or {}
        n = int(venc.get("clientes") or 0)
        add("alerta", f"{brl(venc['valor'])} em atraso",
            f"{n} cliente{'s' if n != 1 else ''} com parcelas vencidas. O maior valor é de {maior.get('cliente', '—')} ({brl(maior.get('valor'))}).",
            "/financeiro?aba=receber&sit=em_atraso", "Ver contas em atraso")

    cp = d.get("concluidos_pendentes") or {}
    if int(cp.get("qtd") or 0) > 0:
        q = int(cp["qtd"])
        add("alerta", f"{q} serviço{'s' if q != 1 else ''} entregue{'s' if q != 1 else ''} sem pagamento total",
            f"Faltam {brl(cp['valor'])} de trabalhos que já foram concluídos. Cobre antes de fechar novos serviços com esses clientes.",
            "/pedidos?op=concluido", "Ver pedidos concluídos")

    sr = d.get("sem_recebimento") or {}
    if int(sr.get("qtd") or 0) > 0:
        q = int(sr["qtd"])
        add("aviso", f"{q} pedido{'s' if q != 1 else ''} em produção sem nenhum recebimento",
            f"São {brl(sr['valor'])} contratados sem entrada. Sem sinal, a vidraçaria compra material e produz com dinheiro próprio, financiando o cliente.",
            "/pedidos", "Ver pedidos")

    rec, desp = _f(d.get("recebido")), _f(d.get("despesas_pagas"))
    if desp > rec and desp > 0:
        add("alerta", "Saiu mais dinheiro do que entrou",
            f"Neste período entraram {brl(rec)} e saíram {brl(desp)}: diferença de {brl(desp - rec)} a mais de saídas.",
            "/financeiro?aba=fluxo", "Ver fluxo de caixa")
    elif rec > 0 and desp / rec >= 0.8:
        add("aviso", f"As despesas consumiram {_pct(desp / rec * 100)} do que entrou",
            f"Entraram {brl(rec)} e saíram {brl(desp)}. Sobra pouco para o lucro e para imprevistos.")
    elif rec > 0:
        add("ok", f"Despesas em {_pct(desp / rec * 100)} do que entrou",
            f"Entraram {brl(rec)} e saíram {brl(desp)}: sobraram {brl(rec - desp)} no período.")

    cats = d.get("despesas_categoria") or []
    total_desp = sum(_f(c["total"]) for c in cats)
    crescendo = [c for c in cats if _f(c["anterior"]) > 0 and _f(c["total"]) >= 200 and _f(c["total"]) / _f(c["anterior"]) - 1 >= 0.3]
    for c in sorted(crescendo, key=lambda c: _f(c["total"]) - _f(c["anterior"]), reverse=True)[:2]:
        sub = (_f(c["total"]) / _f(c["anterior"]) - 1) * 100
        add("aviso", f"{c['categoria']} subiu {_pct(sub)}",
            f"Passou de {brl(c['anterior'])} para {brl(c['total'])} em relação ao período anterior.", "/financeiro?aba=despesas", "Ver despesas")
    outros = next((c for c in cats if c["categoria"].lower().startswith("outros")), None)
    if outros and total_desp > 0 and _f(outros["total"]) / total_desp >= 0.2:
        add("aviso", f"{_pct(_f(outros['total']) / total_desp * 100)} das despesas estão em “{outros['categoria']}”",
            "Quando muito dinheiro cai numa categoria genérica, fica difícil descobrir para onde ele está indo. Vale classificar melhor.",
            "/financeiro?aba=despesas", "Ver despesas")
    if cats and total_desp > 0:
        top = cats[0]
        add("info", f"Maior despesa: {top['categoria']}", f"{brl(top['total'])}, ou {_pct(_f(top['total']) / total_desp * 100)} de tudo que foi pago no período.")

    dv = d.get("despesas_vencidas") or {}
    if int(dv.get("qtd") or 0) > 0:
        q = int(dv["qtd"])
        add("aviso", f"{q} despesa{'s' if q != 1 else ''} a pagar com data vencida", f"Somam {brl(dv['valor'])}.", "/financeiro?aba=despesas&st=pendente", "Ver despesas a pagar")

    contr, desc = _f(d.get("contratado")), _f(d.get("descontos"))
    if contr > 0 and desc / (contr + desc) >= 0.05:
        add("aviso", f"Descontos de {brl(desc)} no período",
            f"Equivalem a {_pct(desc / (contr + desc) * 100)} do valor cheio dos serviços fechados. Confira se estão compensando.")
    est = d.get("estornos") or {}
    if int(est.get("qtd") or 0) > 0:
        add("aviso", f"{int(est['qtd'])} recebimento{'s' if int(est['qtd']) != 1 else ''} estornado{'s' if int(est['qtd']) != 1 else ''}", f"Total de {brl(est['valor'])} devolvido ou desfeito no período.")
    if int(d.get("servicos_atrasados") or 0) > 0:
        q = int(d["servicos_atrasados"])
        add("aviso", f"{q} serviço{'s' if q != 1 else ''} {'passaram' if q != 1 else 'passou'} da data prevista", "Atrasos assustam o cliente e atrasam o recebimento do saldo.", "/pedidos", "Ver pedidos")

    prazo = d.get("prazo_medio_dias")
    if prazo is not None and _f(prazo) > 30:
        add("aviso", f"Leva-se {_f(prazo):.0f} dias, em média, para receber um serviço por completo",
            "Quanto mais longo o prazo, mais capital de giro a vidraçaria precisa ter.")

    cli = d.get("clientes") or []
    tot_cli = sum(_f(c["contratado"]) for c in cli)
    if cli and tot_cli > 0 and sum(int(c["pedidos"]) for c in cli) >= 3 and _f(cli[0]["contratado"]) / tot_cli >= 0.4:
        add("aviso", f"{_pct(_f(cli[0]['contratado']) / tot_cli * 100)} do faturamento vem de um só cliente",
            f"{cli[0]['cliente']} responde por {brl(cli[0]['contratado'])}. Depender de poucos clientes aumenta o risco.")

    pj = d.get("projecao") or {}
    saldo, entra, sai = _f(pj.get("saldo_caixa")), _f(pj.get("a_receber_30d")), _f(pj.get("a_pagar_30d"))
    previsto = saldo + entra - sai
    txt = f"Caixa hoje: {brl(saldo)}. Previsto entrar: {brl(entra)}. Previsto sair: {brl(sai)}. Resultado: {brl(previsto)}."
    if previsto < 0:
        add("alerta", "O caixa pode ficar negativo nos próximos 30 dias", txt + " Cobre os atrasados e evite novas despesas até regularizar.", "/financeiro?aba=receber", "Ver contas a receber")
    elif entra or sai:
        add("info", f"Previsão de caixa para 30 dias: {brl(previsto)}", txt)

    if not any(i["nivel"] in ("alerta", "aviso") for i in out):
        add("ok", "Nada fora do normal", "Nenhum ponto de atenção neste período. Continue acompanhando os recebimentos.")
    return sorted(out, key=lambda i: ORDEM[i["nivel"]])


def barras_mensais(mensal):
    maior = max([_f(m["recebido"]) for m in mensal] + [_f(m["despesas"]) for m in mensal] + [0])
    out = []
    for m in mensal:
        r, dsp = _f(m["recebido"]), _f(m["despesas"])
        out.append({**m, "resultado": r - dsp, "pr": max(3, round(r / maior * 100)) if maior else 3,
                    "pd": max(3, round(dsp / maior * 100)) if maior else 3})
    return out
