from datetime import date, datetime, timedelta
from urllib.parse import urlencode

import painel
from pedidos_logic import parse_data, uuid_ou_none

TIPOS = painel.TIPOS_AGENDA
STATUS = {
    "agendado": ("Agendado", "c-mar"), "confirmado": ("Confirmado", "c-ok"), "realizado": ("Realizado", "c-mud"),
    "reagendado": ("Reagendado", "c-amb"), "cancelado": ("Cancelado", "c-mud"),
}
MODOS = {"MONTH": "Mês", "WEEK": "Semana", "AGENDA": "Lista"}
FUSO = "America/Sao_Paulo"


def parse_hora(txt):
    txt = (txt or "").strip()
    if not txt:
        return None
    try:
        return datetime.strptime(txt[:5], "%H:%M").strftime("%H:%M")
    except ValueError:
        raise ValueError("Hora inválida.")


def _texto(v):
    return " ".join((v or "").split()) or None


def validar_agendamento(f):
    try:
        tipo = f.get("tipo")
        if tipo not in TIPOS:
            raise ValueError("Escolha o tipo do compromisso.")
        data = parse_data(f.get("data"))
        if not data:
            raise ValueError("Informe a data.")
        ini, fim = parse_hora(f.get("hora_inicio")), parse_hora(f.get("hora_fim"))
        if fim and not ini:
            raise ValueError("Informe a hora de início.")
        if ini and fim and fim <= ini:
            raise ValueError("A hora de término precisa ser depois da hora de início.")
        cliente, titulo = _texto(f.get("cliente_nome")), _texto(f.get("titulo"))
        pedido = uuid_ou_none(f.get("pedido_id"))
        if not (cliente or pedido or titulo):
            raise ValueError("Informe o cliente, o pedido ou um título.")
        dados = {
            "tipo": tipo, "data": data.isoformat(), "hora_inicio": ini, "hora_fim": fim,
            "titulo": titulo, "cliente_nome": cliente, "pedido_id": pedido,
            "tecnico_id": uuid_ou_none(f.get("tecnico_id")),
            "endereco": _texto(f.get("endereco")),
            "observacoes": (f.get("observacoes") or "").strip() or None,
        }
        if f.get("status") in STATUS:
            dados["status"] = f["status"]
        return dados, None
    except ValueError as e:
        return None, str(e)


def nome_exibicao(a):
    return a.get("cliente_nome") or a.get("titulo") or ((a.get("cliente") or {}).get("nome")) or "—"


def agrupar_por_dia(linhas, hoje):
    grupos = {}
    for a in linhas:
        grupos.setdefault(a["data"], []).append(a)
    out = []
    for iso in sorted(grupos):
        d = date.fromisoformat(iso)
        out.append({"data": iso, "hoje": d == hoje, "itens": grupos[iso],
                    "rotulo": f"{painel.DIAS[d.weekday()].capitalize()}, {d.day}"})
    return out


def embed_url(calendar_id, modo="MONTH"):
    modo = modo if modo in MODOS else "MONTH"
    return "https://calendar.google.com/calendar/embed?" + urlencode({
        "src": calendar_id, "ctz": FUSO, "mode": modo, "hl": "pt_BR", "wkst": 1,
        "showTitle": 0, "showPrint": 0, "showTz": 0, "showCalendars": 0, "showTabs": 0})


def link_google(a, calendar_id, numero_pedido=None):
    d = date.fromisoformat(a["data"])
    ini, fim = (a.get("hora_inicio") or "")[:5], (a.get("hora_fim") or "")[:5]
    if ini:
        comeco = datetime.strptime(f"{a['data']} {ini}", "%Y-%m-%d %H:%M")
        termo = datetime.strptime(f"{a['data']} {fim}", "%Y-%m-%d %H:%M") if fim else comeco + timedelta(hours=1)
        datas = f"{comeco:%Y%m%dT%H%M%S}/{termo:%Y%m%dT%H%M%S}"
    else:
        datas = f"{d:%Y%m%d}/{d + timedelta(days=1):%Y%m%d}"
    detalhes = [x for x in (f"Pedido #{numero_pedido}" if numero_pedido else None, a.get("observacoes")) if x]
    return "https://calendar.google.com/calendar/render?" + urlencode({
        "action": "TEMPLATE", "text": f"{TIPOS.get(a['tipo'], a['tipo'])} - {nome_exibicao(a)}", "dates": datas,
        "ctz": FUSO, "details": "\n".join(detalhes), "location": a.get("endereco") or "", "src": calendar_id})
