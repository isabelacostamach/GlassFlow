import datetime
import decimal
import json
import os
import re
import sys
import tempfile
import uuid
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import psycopg2
import psycopg2.extras
import pgserver

OPS = {"eq": "=", "neq": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "ilike": "ilike"}
RESERVADOS = {"select", "order", "limit", "or", "and"}


def _conv(o):
    if isinstance(o, decimal.Decimal):
        return float(o)
    if isinstance(o, (datetime.date, datetime.datetime)):
        return o.isoformat()
    if isinstance(o, uuid.UUID):
        return str(o)
    raise TypeError(type(o))


def _j(v):
    return psycopg2.extras.Json(v) if isinstance(v, (list, dict)) else v


def montar():
    srv = pgserver.get_server(tempfile.mkdtemp())
    conn = psycopg2.connect(srv.get_uri())
    conn.autocommit = True
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("""create schema auth; create table auth.users (id uuid primary key default gen_random_uuid(), email text, raw_user_meta_data jsonb);
    create function auth.uid() returns uuid language sql as $$ select null::uuid $$; create role authenticated; create role anon; create role service_role;""")
    for f in ("01_schema_vidracaria.sql", "02_orcamentos.sql", "03_pedidos.sql", "04_financeiro.sql", "05_configuracoes_e_permissoes.sql", "06_relatorios.sql"):
        cur.execute(open(os.path.join(ROOT, "sql", f)).read())

    def q(sql, args=()):
        cur.execute(sql, args)
        return json.loads(json.dumps([dict(r) for r in cur.fetchall()], default=_conv))

    def cond(col, expr, alias):
        c = f"{alias}{col}" if re.fullmatch(r"[a-z_]+", col) else None
        if c is None:
            raise ValueError(col)
        op, _, val = expr.partition(".")
        if op == "in":
            itens = [x for x in val.strip("()").split(",")]
            return f"{c} in ({','.join(['%s'] * len(itens))})", itens
        if op == "ilike":
            return f"{c} ilike %s", [val.replace("*", "%")]
        return f"{c} {OPS[op]} %s", [val]

    def where(params, alias=""):
        partes, args = [], []
        for k, v in (params or {}).items():
            if k in RESERVADOS:
                continue
            c, a = cond(k, v, alias); partes.append(c); args += a
        if "and" in (params or {}):
            for item in params["and"].strip("()").split(","):
                col, op, val = item.split(".", 2)
                c, a = cond(col, f"{op}.{val}", alias); partes.append(c); args += a
        if "or" in (params or {}):
            ors = []
            for item in params["or"].strip("()").split(","):
                col, op, val = item.split(".", 2)
                c, a = cond(col, f"{op}.{val}", alias); ors.append(c); args += a
            partes.append("(" + " or ".join(ors) + ")")
        return (" where " + " and ".join(partes)) if partes else "", args

    def tail(params, alias=""):
        s = ""
        if params.get("order"):
            s += " order by " + ", ".join(
                f"{alias}{o.split('.')[0]} {o.split('.')[1]}" for o in params["order"].split(","))
        if params.get("limit"):
            s += f" limit {int(params['limit'])}"
        return s

    def select(t, p=None):
        p = p or {}
        sel = p.get("select", "*")
        if t == "pedidos" and "tipo:" in sel:
            rows = q("select p.*, ts.nome as tipo_nome from pedidos p left join tipos_servico ts on ts.id=p.tipo_servico_id where p.id=%s", (p["id"][3:],))
            for r in rows:
                n = r.pop("tipo_nome"); r["tipo"] = {"nome": n} if n else None
                r["itens"] = q("select descricao,quantidade,valor_unitario from itens_pedido where pedido_id=%s", (r["id"],))
            return rows
        if t == "recebimentos" and "forma:" in sel:
            w, a = where(p, "r.")
            return q("""select r.id,r.valor,r.data_recebimento,r.estornado,r.motivo_estorno,r.parcela_id,
                        case when f.nome is null then null else json_build_object('nome',f.nome) end as forma
                        from recebimentos r left join formas_pagamento f on f.id=r.forma_pagamento_id""" + w + tail(p, "r."), a)
        if t == "despesas" and "categoria:" in sel:
            w, a = where(p, "d.")
            return q("""select d.*, json_build_object('nome',c.nome) as categoria,
                        case when f.nome is null then null else json_build_object('nome',f.nome) end as forma
                        from despesas d left join categorias_despesa c on c.id=d.categoria_id
                        left join formas_pagamento f on f.id=d.forma_pagamento_id""" + w + tail(p, "d."), a)
        cols = sel if re.fullmatch(r"[a-z_,]+", sel) else "*"
        w, a = where(p)
        return q(f"select {cols} from {t}" + w + tail(p), a)

    def erro(e):
        raise RuntimeError(json.dumps({"message": str(e).split("\n")[0]}))

    def rpc(n, a=None):
        a = a or {}
        try:
            if n == "fechar_pedido":
                cur.execute("select fechar_pedido(%s::jsonb) as id", (json.dumps(a["p"]),)); return str(cur.fetchone()["id"])
            if n == "relatorio_geral":
                cur.execute("select relatorio_geral(%s, %s, %s) as r", (a["p_ini"], a["p_fim"], a.get("p_meses", 12)))
                return cur.fetchone()["r"]
            args = ",".join(f"{k} => %s" for k in a)
            return q(f"select * from {n}({args})", list(a.values()))
        except psycopg2.Error as e:
            erro(e)

    def insert(t, row):
        rows = row if isinstance(row, list) else [row]
        out = []
        try:
            for r in rows:
                cols = list(r)
                cur.execute(f"insert into {t} ({','.join(cols)}) values ({','.join(['%s'] * len(cols))}) returning id", [_j(r[c]) for c in cols])
                out.append(cur.fetchone())
        except psycopg2.Error as e:
            erro(e)
        return out

    def update(t, filtros, dados):
        w, a = where(filtros)
        try:
            cur.execute(f"update {t} set " + ",".join(f"{c}=%s" for c in dados) + w, [_j(v) for v in dados.values()] + a)
        except psycopg2.Error as e:
            erro(e)
        return []

    def delete(t, filtros):
        w, a = where(filtros)
        try:
            cur.execute(f"delete from {t}" + w, a)
        except psycopg2.Error as e:
            erro(e)

    import db
    db.select, db.rpc, db.insert, db.update, db.delete = select, rpc, insert, update, delete
    os.environ.setdefault("SESSION_SECRET", "segredo-de-teste")
    import app as A
    A.app.config["LOGIN_OBRIGATORIO"] = False
    forma = q("select id from formas_pagamento where nome='PIX'")[0]["id"]
    cat = q("select id from categorias_despesa where nome='Vidros'")[0]["id"]
    cat2 = q("select id from categorias_despesa where nome='Aluguel'")[0]["id"]
    return SimpleNamespace(A=A, c=A.app.test_client(), q=q, cur=cur, forma=forma, cat=cat, cat_aluguel=cat2)


def ok(cond, msg):
    print(("  OK  " if cond else "  FALHOU  ") + msg)
    if not cond:
        sys.exit(1)
