import re
import time
import unicodedata
from decimal import Decimal as D
from types import SimpleNamespace

import db
import empresa
import pagamento
import precos as P

TTL = 30
_cache = {}


def limpar():
    _cache.clear()


def _cacheado(chave, fn):
    t, v = _cache.get(chave, (0, None))
    if v is not None and time.time() - t < TTL:
        return v
    v = fn()
    _cache[chave] = (time.time(), v)
    return v


def slug(nome):
    s = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:40] or "item"


def _calc_padrao(erro=None):
    return SimpleNamespace(TIPOS=P.TIPOS, CORES=P.CORES, ADICIONAL_BISOTE=P.ADICIONAL_BISOTE,
                           ACRESCIMOS=P.ACRESCIMOS, ACRESCIMO_PADRAO=P.ACRESCIMO_PADRAO, origem="padrão", erro=erro)


def _calc_do_banco():
    try:
        tipos = db.select("calc_tipos", {"select": "*", "ativo": "eq.true", "order": "ordem.asc,nome.asc"})
        cores = db.select("calc_cores", {"select": "*", "ativo": "eq.true", "order": "ordem.asc,nome.asc"})
        conf = db.select("calc_config", {"select": "*", "id": "eq.1"})
    except Exception as e:
        return _calc_padrao(str(e))
    if not tipos or not conf:
        return _calc_padrao("As tabelas da calculadora estão vazias. Rode python init_db.py.")
    num = lambda v: D(str(v))
    T = {}
    for t in tipos:
        d = {"nome": t["nome"], "preco_m2": num(t["preco_m2"]),
             "permite_bisote": bool(t["permite_bisote"]), "permite_cor": bool(t["permite_cor"])}
        for campo, chave in (("altura_padrao", "altura_padrao"), ("altura_max", "altura_max"), ("minimo_final", "minimo")):
            if t.get(campo) is not None:
                d[chave] = num(t[campo])
        T[t["id"]] = d
    C = {c["id"]: {"nome": c["nome"], "adicional": num(c["adicional_pct"]) / 100} for c in cores}
    C.setdefault("incolor", {"nome": "Incolor", "adicional": D(0)})
    c0 = conf[0]
    acr = [num(x) / 100 for x in c0["acrescimos"]] or [D("0.10")]
    padrao = num(c0["acrescimo_padrao"]) / 100
    return SimpleNamespace(TIPOS=T, CORES=C, ADICIONAL_BISOTE=num(c0["bisote_pct"]) / 100, ACRESCIMOS=acr,
                           ACRESCIMO_PADRAO=padrao if padrao in acr else acr[0], origem="banco", erro=None)


def carregar_calc():
    return _cacheado("calc", _calc_do_banco)


def condicoes_para_texto(secoes):
    return "\n\n".join(f"## {tit}\n" + "\n".join(f"- {b}" for b in bullets) for tit, bullets in secoes)


def texto_para_condicoes(texto):
    secoes = []
    for ln in (texto or "").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        if ln.startswith("##"):
            secoes.append((ln.lstrip("#").strip().upper(), []))
        elif not secoes:
            return None, "Comece o texto com um título, por exemplo: ## CONDIÇÕES DE PAGAMENTO"
        else:
            secoes[-1][1].append(ln[1:].strip() if ln.startswith("- ") else ln)
    if not secoes or any(not b for _, b in secoes):
        return None, "Cada título precisa de pelo menos um tópico (linhas começando com “- ”)."
    return secoes, None


def _emp_padrao(erro=None):
    return {"nome": empresa.NOME, "cnpj": empresa.CNPJ, "telefone": empresa.TELEFONE,
            "validade_dias": empresa.VALIDADE_DIAS, "condicoes": empresa.CONDICOES, "origem": "padrão", "erro": erro}


def _emp_do_banco():
    try:
        linhas = db.select("empresa", {"select": "*", "id": "eq.1"})
    except Exception as e:
        return _emp_padrao(str(e))
    if not linhas:
        return _emp_padrao()
    e = linhas[0]
    secoes, _ = texto_para_condicoes(e.get("condicoes") or "")
    return {"nome": e.get("nome") or empresa.NOME, "cnpj": e.get("cnpj") or empresa.CNPJ,
            "telefone": e.get("telefone") or empresa.TELEFONE, "validade_dias": e.get("validade_dias") or empresa.VALIDADE_DIAS,
            "condicoes": secoes or empresa.CONDICOES, "origem": "banco", "erro": None}


def carregar_empresa():
    return _cacheado("empresa", _emp_do_banco)


def _pag_do_banco():
    try:
        linhas = db.select("pagamento_config", {"select": "*", "id": "eq.1"})
    except Exception as e:
        return {**pagamento.regras_padrao(), "origem": "padrão", "erro": str(e)}
    return {**pagamento.normalizar(linhas[0] if linhas else None), "origem": "banco" if linhas else "padrão", "erro": None}


def carregar_pagamento():
    return _cacheado("pagamento", _pag_do_banco)
