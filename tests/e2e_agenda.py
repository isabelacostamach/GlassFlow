import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import db

CHAMADAS, LINHAS = [], [
    {"id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", "tipo": "instalacao", "data": "2026-11-30", "hora_inicio": "08:00:00",
     "hora_fim": None, "titulo": None, "cliente_nome": "Maria Souza", "endereco": "Rua A, 10", "observacoes": "Levar escada",
     "status": "agendado", "pedido_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb", "pedido": {"numero": 128}, "tecnico": None, "cliente": None},
    {"id": "cccccccc-cccc-cccc-cccc-cccccccccccc", "tipo": "medicao", "data": "2026-11-30", "hora_inicio": None,
     "hora_fim": None, "titulo": "Reunião com arquiteto", "cliente_nome": None, "endereco": None, "observacoes": None,
     "status": "cancelado", "pedido_id": None, "pedido": None, "tecnico": {"nome": "Carlos"}, "cliente": None},
]


def fake_select(tabela, params=None):
    CHAMADAS.append((tabela, dict(params or {})))
    if tabela == "agendamentos":
        return [dict(x) for x in LINHAS] if "select" in (params or {}) and "id" not in params else [dict(LINHAS[0], created_at="x")]
    if tabela == "v_pedidos_resumo":
        if (params or {}).get("select") != "id,numero,cliente_nome":
            return []
        return [{"id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb", "numero": 128, "cliente_nome": "Maria Souza"}]
    if tabela == "pedidos":
        if (params or {}).get("select") != "id,cliente_nome,endereco_servico":
            return []
        return [{"id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb", "cliente_nome": "Maria Souza", "endereco_servico": "Rua A, 10"}]
    return []


def fake_insert(t, linha): CHAMADAS.append(("INSERT " + t, linha)); return [linha]
def fake_update(t, f, d): CHAMADAS.append(("UPDATE " + t, f, d)); return [d]
def fake_delete(t, f): CHAMADAS.append(("DELETE " + t, f))


db.select, db.insert, db.update, db.delete = fake_select, fake_insert, fake_update, fake_delete
from app import app
app.config["LOGIN_OBRIGATORIO"] = False

c = app.test_client()


def get(url, code=200):
    r = c.get(url)
    assert r.status_code == code, (url, r.status_code, r.data[:300])
    return r.get_data(as_text=True)


h = get("/agenda")
assert "calendar.google.com/calendar/embed" in h and "agenda.demo%40example.com" in h and "mode=MONTH" in h
assert "mode=WEEK" in get("/agenda?modo=WEEK")

h = get("/agenda?aba=lista&mes=2026-11&tipo=instalacao")
tab, params = [x for x in CHAMADAS if x[0] == "agendamentos"][-1]
assert params["and"] == "(data.gte.2026-11-01,data.lt.2026-12-01)" and params["tipo"] == "eq.instalacao"
for texto in ("Maria Souza", "Reunião com arquiteto", "Rua A, 10", "Pedido #128", "08:00", "Dia todo", "Segunda-feira, 30",
              "calendar/render?action=TEMPLATE", "Cancelado", "Carlos", "novembro de 2026"):
    assert texto in h, texto
assert "mes=2026-12" in h and "mes=2026-10" in h

h = get("/agenda/novo?pedido=bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb")
assert 'value="Maria Souza"' in h and 'value="Rua A, 10"' in h and "selected" in h
get("/agenda/xyz/editar", 404)

r = c.post("/agenda/novo", data={"tipo": "instalacao", "data": "2026-12-03", "hora_inicio": "09:00",
                                  "pedido_id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb"})
assert r.status_code == 302 and "mes=2026-12" in r.headers["Location"] and "ok=1" in r.headers["Location"]
ins = [x for x in CHAMADAS if x[0] == "INSERT agendamentos"][-1][1]
assert ins["cliente_nome"] == "Maria Souza" and ins["endereco"] == "Rua A, 10" and ins["hora_inicio"] == "09:00"

r = c.post("/agenda/novo", data={"tipo": "instalacao", "data": "", "cliente_nome": "X"})
assert r.status_code == 200 and "Informe a data" in r.get_data(as_text=True)

AID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
assert "Editar compromisso" in get(f"/agenda/{AID}/editar")
assert c.post(f"/agenda/{AID}/editar", data={"tipo": "medicao", "data": "2026-12-04", "cliente_nome": "Maria", "status": "confirmado"}).status_code == 302
assert [x for x in CHAMADAS if x[0] == "UPDATE agendamentos"][-1][2]["status"] == "confirmado"
r = c.post(f"/agenda/{AID}/status", data={"status": "realizado"}); assert r.status_code == 302 and "ok=1" in r.headers["Location"]
r = c.post(f"/agenda/{AID}/status", data={"status": "bobagem"}); assert "ok=0" in r.headers["Location"]
assert c.post(f"/agenda/{AID}/excluir").status_code == 302 and any(x[0] == "DELETE agendamentos" for x in CHAMADAS)

h = get("/dashboard")
assert "Agenda" in h and "Maria Souza" in h and "Reunião com arquiteto" in h
print("e2e agenda: OK")
