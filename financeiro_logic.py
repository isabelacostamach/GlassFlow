from datetime import date
from decimal import Decimal

import painel
from calculadora import money, parse_num
from pedidos_logic import parse_data, somar_meses, uuid_ou_none


def periodo(mes, hoje):
    try:
        a, m = (int(x) for x in (mes or "").split("-"))
        ini = date(a, m, 1)
    except ValueError:
        ini = date(hoje.year, hoje.month, 1)
    fim, ant = somar_meses(ini, 1), somar_meses(ini, -1)
    return {
        "ini": ini, "fim": fim, "mes": ini.strftime("%Y-%m"),
        "ant": ant.strftime("%Y-%m"), "prox": fim.strftime("%Y-%m"),
        "rotulo": f"{painel.MESES_LONGO[ini.month - 1]} de {ini.year}",
        "atual": (ini.year, ini.month) == (hoje.year, hoje.month),
    }


def _comuns(f):
    descricao = " ".join((f.get("descricao") or "").split())
    if len(descricao) < 2:
        raise ValueError("Informe a descrição da despesa.")
    categoria = uuid_ou_none(f.get("categoria_id"))
    if not categoria:
        raise ValueError("Escolha a categoria.")
    valor = parse_num(f.get("valor"))
    if valor is None or valor <= 0:
        raise ValueError("Informe o valor da despesa.")
    return {
        "descricao": descricao, "categoria_id": categoria, "valor": str(money(valor)),
        "fornecedor": (f.get("fornecedor") or "").strip() or None,
        "observacoes": (f.get("observacoes") or "").strip() or None,
    }


def validar_despesa(f, hoje):
    try:
        base = _comuns(f)
        data = parse_data(f.get("data_despesa")) or hoje
        paga = f.get("situacao") == "paga"
        forma = uuid_ou_none(f.get("forma_pagamento_id"))
        pagamento = (parse_data(f.get("data_pagamento")) or data) if paga else None
        repetir = 1
        recorrente = f.get("recorrente") in ("1", "on", True)
        if recorrente:
            repetir = int(parse_num(f.get("repetir")) or 0)
            if repetir < 2 or repetir > 24:
                raise ValueError("Para despesa recorrente, informe de 2 a 24 meses.")
    except ValueError as e:
        return None, str(e)

    linhas = []
    for i in range(repetir):
        primeira = i == 0
        linhas.append({
            **base,
            "data_despesa": somar_meses(data, i).isoformat(),
            "data_pagamento": pagamento.isoformat() if (primeira and paga) else None,
            "forma_pagamento_id": forma if (primeira and paga) else None,
            "status": "paga" if (primeira and paga) else "pendente",
            "recorrente": recorrente,
            "recorrencia": "mensal" if recorrente else None,
        })
    return linhas, None


def validar_edicao_despesa(f, hoje):
    try:
        dados = _comuns(f)
        dados["data_despesa"] = (parse_data(f.get("data_despesa")) or hoje).isoformat()
        dados["forma_pagamento_id"] = uuid_ou_none(f.get("forma_pagamento_id"))
        return dados, None
    except ValueError as e:
        return None, str(e)


def validar_pagamento(f, hoje):
    try:
        data = parse_data(f.get("data_pagamento")) or hoje
    except ValueError as e:
        return None, str(e)
    return {"data_pagamento": data.isoformat(), "forma_pagamento_id": uuid_ou_none(f.get("forma_pagamento_id"))}, None


def totais_despesas(lista):
    pagas = sum(Decimal(str(d["valor"])) for d in lista if d["status"] == "paga")
    pendentes = sum(Decimal(str(d["valor"])) for d in lista if d["status"] == "pendente")
    return {"pagas": str(pagas), "pendentes": str(pendentes)}
