import calendar
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

from calculadora import money, parse_num
import painel

from pagamento import CONDICOES, DIAS_PADRAO_RESTANTE, regras_padrao


def somar_meses(d, n):
    m = d.month - 1 + n
    ano, mes = d.year + m // 12, m % 12 + 1
    return date(ano, mes, min(d.day, calendar.monthrange(ano, mes)[1]))


def parse_data(txt):
    txt = (txt or "").strip()
    if not txt:
        return None
    try:
        return date.fromisoformat(txt)
    except ValueError:
        raise ValueError("Data inválida.")


def uuid_ou_none(v):
    try:
        return str(uuid.UUID(str(v)))
    except (ValueError, TypeError):
        return None


def gerar_parcelas(condicao, total, fechamento, previsao=None, entrada=None, n=1, primeiro_venc=None,
                   dias_restante=DIAS_PADRAO_RESTANTE, max_parcelas=12):
    total = money(Decimal(str(total)))
    entrada = money(Decimal(str(entrada or 0)))
    if total <= 0:
        raise ValueError("O valor total precisa ser maior que zero.")
    if condicao not in CONDICOES:
        raise ValueError("Escolha a condição de pagamento.")

    def parc(num, desc, valor, venc):
        return {"numero": num, "descricao": desc, "valor": str(money(valor)), "vencimento": venc.isoformat()}

    if condicao == "integral":
        return [parc(1, "Pagamento integral", total, fechamento)]

    if condicao == "entrada_restante_conclusao":
        if entrada <= 0:
            raise ValueError("Informe o valor da entrada.")
        if entrada >= total:
            raise ValueError("A entrada precisa ser menor que o total. Para pagar tudo de uma vez, use pagamento integral.")
        venc = previsao or fechamento + timedelta(days=dias_restante)
        return [parc(1, "Entrada", entrada, fechamento), parc(2, "Restante", total - entrada, venc)]

    if n < 2 or n > max_parcelas:
        raise ValueError(f"O número de parcelas deve ficar entre 2 e {max_parcelas}.")
    if entrada < 0 or entrada >= total:
        raise ValueError("A entrada precisa ser menor que o total.")
    restante = total - entrada
    base = money(restante / n)
    primeiro = primeiro_venc or somar_meses(fechamento, 1)
    out, num = [], 1
    if entrada > 0:
        out.append(parc(1, "Entrada", entrada, fechamento))
        num = 2
    acumulado = Decimal(0)
    for i in range(n):
        v = base if i < n - 1 else restante - acumulado
        acumulado += v
        out.append(parc(num + i, f"Parcela {i + 1}/{n}", v, somar_meses(primeiro, i)))
    return out


def validar_pedido(f, hoje=None, regras=None):
    hoje = hoje or painel.agora().date()
    regras = regras or regras_padrao()
    try:
        nome = " ".join((f.get("cliente_nome") or "").split())
        if len(nome) < 2:
            raise ValueError("Informe o nome do cliente.")
        bruto = parse_num(f.get("valor_bruto"))
        if bruto is None or bruto <= 0:
            raise ValueError("Informe o valor total do serviço.")
        desconto = parse_num(f.get("desconto")) or Decimal(0)
        if desconto < 0 or desconto >= bruto:
            raise ValueError("O desconto precisa ser menor que o valor total.")
        liquido = bruto - desconto
        fechamento = parse_data(f.get("data_fechamento")) or hoje
        previsao = parse_data(f.get("data_prevista"))
        primeiro = parse_data(f.get("primeiro_vencimento"))
        condicao = f.get("condicao_pagamento") or "integral"
        n = int(parse_num(f.get("n_parcelas")) or 1)
        if condicao in CONDICOES and condicao not in regras["condicoes_ativas"]:
            raise ValueError("Essa condição de pagamento está desativada. Escolha outra.")
        parcelas = gerar_parcelas(condicao, liquido, fechamento, previsao, parse_num(f.get("entrada")), n, primeiro,
                                  regras["dias_restante"], regras["max_parcelas"])

        entrada_recebida = None
        if f.get("recebido_agora") in ("1", "on", True):
            p1 = parcelas[0]
            entrada_recebida = {
                "parcela_numero": p1["numero"], "valor": p1["valor"],
                "forma_pagamento_id": uuid_ou_none(f.get("forma_pagamento_id")),
                "data": (parse_data(f.get("data_recebimento")) or fechamento).isoformat(),
            }
    except ValueError as e:
        return None, None, str(e)

    dados = {
        "pedido": {
            "cliente_nome": nome,
            "cliente_telefone": (f.get("cliente_telefone") or "").strip(),
            "tipo_servico_id": uuid_ou_none(f.get("tipo_servico_id")),
            "descricao": (f.get("descricao") or "").strip(),
            "endereco_servico": (f.get("endereco_servico") or "").strip(),
            "data_fechamento": fechamento.isoformat(),
            "valor_bruto": str(money(bruto)),
            "desconto": str(money(desconto)),
            "condicao_pagamento": condicao,
            "data_prevista": previsao.isoformat() if previsao else None,
            "observacoes": (f.get("observacoes") or "").strip(),
            "orcamento_id": uuid_ou_none(f.get("orcamento_id")),
        },
        "itens": [],
        "parcelas": parcelas,
        "entrada_recebida": entrada_recebida,
    }
    return dados, parcelas, None


def validar_edicao(f):
    try:
        nome = " ".join((f.get("cliente_nome") or "").split())
        if len(nome) < 2:
            raise ValueError("Informe o nome do cliente.")
        fechamento = parse_data(f.get("data_fechamento"))
        if not fechamento:
            raise ValueError("Informe a data do fechamento.")
        previsao = parse_data(f.get("data_prevista"))
    except ValueError as e:
        return None, str(e)
    return {
        "cliente_nome": nome,
        "cliente_telefone": (f.get("cliente_telefone") or "").strip(),
        "tipo_servico_id": uuid_ou_none(f.get("tipo_servico_id")),
        "descricao": (f.get("descricao") or "").strip(),
        "endereco_servico": (f.get("endereco_servico") or "").strip(),
        "data_fechamento": fechamento.isoformat(),
        "data_prevista": previsao.isoformat() if previsao else None,
        "observacoes": (f.get("observacoes") or "").strip(),
    }, None


def parcelas_travadas(parcelas):
    return [p for p in parcelas if not p.get("cancelada") and Decimal(str(p.get("valor_recebido") or 0)) > 0]


def validar_renegociacao(f, parcelas_atuais, recebido_total, hoje=None, regras=None):
    hoje = hoje or painel.agora().date()
    regras = regras or regras_padrao()
    try:
        bruto = parse_num(f.get("valor_bruto"))
        if bruto is None or bruto <= 0:
            raise ValueError("Informe o valor total do serviço.")
        desconto = parse_num(f.get("desconto")) or Decimal(0)
        if desconto < 0 or desconto >= bruto:
            raise ValueError("O desconto precisa ser menor que o valor total.")
        liquido = money(bruto - desconto)
        recebido_total = money(Decimal(str(recebido_total or 0)))
        if liquido < recebido_total:
            raise ValueError(f"O novo total ({_brl(liquido)}) não pode ficar abaixo do que já foi recebido "
                             f"({_brl(recebido_total)}). Estorne um recebimento ou aumente o valor.")
        travadas = parcelas_travadas(parcelas_atuais)
        soma_travada = money(sum((Decimal(str(p["valor"])) for p in travadas), Decimal(0)))
        saldo = liquido - soma_travada
        if saldo < 0:
            raise ValueError(f"As parcelas que já têm pagamento somam {_brl(soma_travada)}, mais que o novo total. "
                             "Estorne um recebimento ou aumente o valor.")
        previsao = parse_data(f.get("data_prevista"))
        condicao = f.get("condicao_pagamento") or "integral"
        if condicao in CONDICOES and condicao not in regras["condicoes_ativas"]:
            raise ValueError("Essa condição de pagamento está desativada. Escolha outra.")
        novas = []
        if saldo > 0:
            n = int(parse_num(f.get("n_parcelas")) or 1)
            novas = gerar_parcelas(condicao, saldo, hoje, previsao, parse_num(f.get("entrada")), n,
                                   parse_data(f.get("primeiro_vencimento")),
                                   regras["dias_restante"], regras["max_parcelas"])
            base = max([int(p["numero"]) for p in parcelas_atuais] or [0])
            for p in novas:
                p["numero"] += base
    except ValueError as e:
        return None, None, str(e)
    dados = {"valor_bruto": str(money(bruto)), "desconto": str(money(desconto)), "condicao_pagamento": condicao,
             "data_prevista": previsao.isoformat() if previsao else None, "parcelas": novas}
    return dados, novas, None


def itens_do_orcamento(orc):
    import pdf_orcamento
    itens = []
    for it in pdf_orcamento.itens_para_pdf(orc["itens"], orc["total"]):
        qtd = Decimal(str(it["qtd"] or 1))
        itens.append({"descricao": it["servico"], "quantidade": str(qtd),
                      "valor_unitario": str(money(Decimal(str(it["valor"])) / qtd))})
    return itens


def _brl(v):
    from app_formatos import brl
    return brl(v)


def _data(v):
    return f"{v[8:10]}/{v[5:7]}/{v[0:4]}" if v else "—"


def _instante(ev):
    return datetime.fromisoformat(ev["criado_em"].replace("Z", "+00:00"))


def formatar_historico(eventos):
    out = []
    criou = [_instante(e) for e in eventos if e["tabela"] == "pedidos" and e["acao"] == "INSERT"]
    criacao = criou[0] if criou else None
    for ev in eventos:
        antes, depois = ev.get("dados_antes") or {}, ev.get("dados_depois") or {}
        t, acao = ev["tabela"], ev["acao"]
        frases = []
        if t == "pedidos" and acao == "INSERT":
            frases.append("Pedido criado")
        elif t == "pedidos" and acao == "UPDATE":
            if antes.get("status_operacional") != depois.get("status_operacional"):
                a = painel.STATUS_OP.get(antes.get("status_operacional"), ("?",))[0]
                d = painel.STATUS_OP.get(depois.get("status_operacional"), ("?",))[0]
                frases.append(f"Status: {a} → {d}")
            for campo, rot in (("valor_bruto", "Valor"), ("desconto", "Desconto")):
                if antes.get(campo) != depois.get(campo):
                    frases.append(f"{rot}: {_brl(antes.get(campo))} → {_brl(depois.get(campo))}")
            if antes.get("data_prevista") != depois.get("data_prevista"):
                frases.append(f"Data prevista: {_data(antes.get('data_prevista'))} → {_data(depois.get('data_prevista'))}")
            for campo, rot in (("observacoes", "Observações"), ("endereco_servico", "Endereço"), ("descricao", "Descrição"),
                               ("cliente_nome", "Nome do cliente"), ("cliente_telefone", "Telefone"),
                               ("tipo_servico_id", "Tipo de serviço"), ("data_fechamento", "Data do fechamento"),
                               ("condicao_pagamento", "Condição de pagamento")):
                if antes.get(campo) != depois.get(campo):
                    frases.append(f"{rot} alterado(a)")
            if not antes.get("motivo_cancelamento") and depois.get("motivo_cancelamento"):
                frases.append(f"Motivo do cancelamento: {depois['motivo_cancelamento']}")
        elif t == "recebimentos" and acao == "INSERT":
            frases.append(f"Recebimento de {_brl(depois.get('valor'))} registrado")
        elif t == "recebimentos" and acao == "UPDATE" and not antes.get("estornado") and depois.get("estornado"):
            motivo = f" (motivo: {depois['motivo_estorno']})" if depois.get("motivo_estorno") else ""
            frases.append(f"Recebimento de {_brl(depois.get('valor'))} estornado{motivo}")
        elif t == "parcelas" and acao == "UPDATE" and not antes.get("cancelada") and depois.get("cancelada"):
            frases.append(f"Parcela {depois.get('numero')} ({_brl(depois.get('valor'))}) cancelada")
        elif t == "parcelas" and acao == "UPDATE" and antes.get("vencimento") != depois.get("vencimento"):
            frases.append(f"Vencimento da parcela {depois.get('numero')}: {_data(antes.get('vencimento'))} → {_data(depois.get('vencimento'))}")
        elif t == "parcelas" and acao == "INSERT" and criacao and abs((_instante(ev) - criacao).total_seconds()) > 60:
            frases.append(f"Parcela {depois.get('numero')} criada: {_brl(depois.get('valor'))}, vence em {_data(depois.get('vencimento'))}")
        if not frases:
            continue
        quando = datetime.fromisoformat(ev["criado_em"].replace("Z", "+00:00")).astimezone(painel.BR)
        for fr in frases:
            out.append({"quando": quando.strftime("%d/%m/%Y %H:%M"), "texto": fr})
    return out
