from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

import precos as P

CENT = Decimal("0.01")


def money(v: Decimal) -> Decimal:
    return v.quantize(CENT, rounding=ROUND_HALF_UP)


def parse_num(valor):
    if valor is None:
        return None
    if isinstance(valor, (int, float, Decimal)):
        return Decimal(str(valor))
    s = str(valor).strip().replace(" ", "")
    if not s:
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return Decimal(s)
    except InvalidOperation:
        raise ValueError(f"Número inválido: {valor!r}")


def _pct(frac: Decimal) -> str:
    v = (frac * 100).normalize()
    return f"{v:f}".replace(".", ",")


def fmt(n: Decimal, casas=2) -> str:
    return f"{n:.{casas}f}".replace(".", ",")


def calcular_item(item: dict, cfg=P) -> dict:
    tipo_id = item.get("tipo")
    if tipo_id not in cfg.TIPOS:
        raise ValueError("Escolha o tipo do item.")
    t = cfg.TIPOS[tipo_id]

    largura = parse_num(item.get("largura"))
    altura = parse_num(item.get("altura"))
    if altura is None and "altura_padrao" in t:
        altura = t["altura_padrao"]
    if largura is None or largura <= 0:
        raise ValueError("Informe a largura (em metros).")
    if altura is None or altura <= 0:
        raise ValueError("Informe a altura (em metros).")

    qtd = parse_num(item.get("qtd")) or Decimal(1)
    if qtd < 1 or qtd != qtd.to_integral_value():
        raise ValueError("A quantidade deve ser um número inteiro maior que zero.")
    qtd = int(qtd)

    cor_id = item.get("cor") or "incolor"
    if cor_id not in cfg.CORES:
        raise ValueError("Cor do vidro inválida.")
    if not t.get("permite_cor", True):
        cor_id = "incolor"
    bisote = bool(item.get("bisote")) and t.get("permite_bisote", False)

    avisos = []
    area_un = largura * altura
    if "altura_max" in t and altura > t["altura_max"]:
        avisos.append(f"Altura acima de {fmt(t['altura_max'])} m: para box até o teto use 'Engenharia'.")

    adicional = cfg.CORES[cor_id]["adicional"] + (cfg.ADICIONAL_BISOTE if bisote else Decimal(0))
    valor_un = money(area_un * t["preco_m2"] * (1 + adicional))
    valor = valor_un * qtd

    desc = f"{t['nome']} {fmt(largura)} × {fmt(altura)} m ({fmt(area_un)} m²)"
    extras = []
    if cor_id != "incolor":
        extras.append(f"{cfg.CORES[cor_id]['nome']} +{_pct(cfg.CORES[cor_id]['adicional'])}%")
    if bisote:
        extras.append(f"Bisotê +{_pct(cfg.ADICIONAL_BISOTE)}%")
    if extras:
        desc += " — " + ", ".join(extras)
    if qtd > 1:
        desc += f" × {qtd}"

    nomes_extras = ([cfg.CORES[cor_id]["nome"]] if cor_id != "incolor" else []) + (["Bisotê"] if bisote else [])
    return {
        "descricao": desc,
        "titulo": t["nome"],
        "nome_exibido": str(item.get("nome_exibido") or "").strip(),
        "medidas": f"{fmt(largura)} × {fmt(altura)} m",
        "extras": nomes_extras,
        "area_total": str(money(area_un * qtd)),
        "valor_unitario": str(valor_un),
        "valor": str(valor),
        "qtd": qtd,
        "avisos": avisos,
        "_minimo": t.get("minimo"),
    }


def calcular_orcamento(itens: list, acrescimo=10, cfg=P) -> dict:
    pct = parse_num(acrescimo) / 100
    if pct not in cfg.ACRESCIMOS:
        opcoes = " ou ".join(f"{_pct(a)}%" for a in cfg.ACRESCIMOS)
        raise ValueError(f"Acréscimo deve ser {opcoes}.")

    resultados, erros, validos = [], [], []
    subtotal = Decimal(0)
    ajuste = Decimal(0)
    for i, item in enumerate(itens):
        try:
            r = calcular_item(item, cfg)
            subtotal += Decimal(r["valor"])
            minimo = r.pop("_minimo")
            if minimo:
                un = Decimal(r["valor_unitario"])
                un_final = un + money(un * pct)
                falta = minimo - un_final
                if falta > 0:
                    ajuste += falta * r["qtd"]
            resultados.append({"indice": i, **r})
            validos.append((resultados[-1], minimo))
        except ValueError as e:
            resultados.append({"indice": i, "erro": str(e)})
            erros.append(str(e))

    subtotal = money(subtotal)
    acrescimo_valor = money(subtotal * pct)
    ajuste = money(ajuste)
    total = subtotal + acrescimo_valor + ajuste

    finais = []
    for res, minimo in validos:
        un = Decimal(res["valor_unitario"])
        un_final = un + money(un * pct)
        if minimo and un_final < minimo:
            un_final = minimo
        finais.append(un_final * res["qtd"])
    if finais:
        dif = total - sum(finais)
        if dif:
            k = max(range(len(finais)), key=lambda n: (not bool(validos[n][1]), finais[n]))
            finais[k] += dif
        for (res, _), v in zip(validos, finais):
            res["valor_cliente"] = str(money(v))

    return {
        "itens": resultados,
        "subtotal": str(subtotal),
        "acrescimo_pct": _pct(pct).replace(",", "."),
        "acrescimo_valor": str(acrescimo_valor),
        "ajuste_minimo": str(ajuste),
        "total": str(total),
        "tem_erros": bool(erros),
    }
