CONDICOES = {
    "integral": "Pagamento integral",
    "entrada_restante_conclusao": "Entrada + restante",
    "parcelado": "Parcelado",
}
DIAS_PADRAO_RESTANTE = 30

LIMITES = {"dias_restante": (0, 365), "max_parcelas": (2, 24), "entrada_sugerida_pct": (1, 99)}


def regras_padrao():
    return {"dias_restante": DIAS_PADRAO_RESTANTE, "max_parcelas": 12, "entrada_sugerida_pct": 50,
            "condicao_padrao": "entrada_restante_conclusao", "condicoes_ativas": list(CONDICOES),
            "rotulos": dict(CONDICOES)}


def normalizar(linha):
    r = regras_padrao()
    if not linha:
        return r
    for campo in ("dias_restante", "max_parcelas", "entrada_sugerida_pct"):
        try:
            v = int(float(linha.get(campo)))
        except (TypeError, ValueError):
            continue
        lo, hi = LIMITES[campo]
        if lo <= v <= hi:
            r[campo] = v
    rot = linha.get("rotulos") or {}
    r["rotulos"] = {k: (str(rot.get(k) or "").strip() or nome) for k, nome in CONDICOES.items()}
    ativas = [k for k in (linha.get("condicoes_ativas") or []) if k in CONDICOES]
    if ativas:
        r["condicoes_ativas"] = [k for k in CONDICOES if k in ativas]
    padrao = linha.get("condicao_padrao")
    r["condicao_padrao"] = padrao if padrao in r["condicoes_ativas"] else r["condicoes_ativas"][0]
    return r


def condicoes_ativas(regras):
    return {k: regras["rotulos"][k] for k in CONDICOES if k in regras["condicoes_ativas"]}


def validar_form(f):
    def inteiro(campo, rotulo):
        lo, hi = LIMITES[campo]
        try:
            v = int(float((f.get(campo) or "").strip().replace(",", ".")))
        except ValueError:
            raise ValueError(f"Informe {rotulo}.")
        if not lo <= v <= hi:
            raise ValueError(f"{rotulo[0].upper() + rotulo[1:]} deve ficar entre {lo} e {hi}.")
        return v
    try:
        ativas = [k for k in CONDICOES if f.get(f"ativa_{k}") == "1"]
        if not ativas:
            raise ValueError("Deixe pelo menos uma condição de pagamento ativa.")
        rotulos = {}
        for k in CONDICOES:
            nome = " ".join((f.get(f"rotulo_{k}") or "").split())
            if not 2 <= len(nome) <= 40:
                raise ValueError("O nome de cada condição deve ter de 2 a 40 letras.")
            rotulos[k] = nome
        if len({n.lower() for n in rotulos.values()}) < len(rotulos):
            raise ValueError("Cada condição precisa ter um nome diferente.")
        padrao = f.get("condicao_padrao")
        if padrao not in ativas:
            raise ValueError("A condição padrão precisa estar ativa.")
        dados = {"dias_restante": inteiro("dias_restante", "os dias para o restante"),
                 "max_parcelas": inteiro("max_parcelas", "o máximo de parcelas"),
                 "entrada_sugerida_pct": inteiro("entrada_sugerida_pct", "a entrada sugerida"),
                 "condicao_padrao": padrao, "condicoes_ativas": ativas, "rotulos": rotulos}
    except ValueError as e:
        return None, str(e)
    return dados, None
