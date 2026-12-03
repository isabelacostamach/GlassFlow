"""Acesso ao PostgreSQL local.

Expõe a mesma interface usada pelo resto do app (select, insert, update, delete, rpc),
com filtros no estilo PostgREST ("eq.5", "in.(a,b)", "ilike.*texto*", or/and, order, limit
e relações embutidas como "tipo:tipos_servico(nome)"). Tudo é montado com identificadores
validados e valores parametrizados.
"""
import json
import os
import re
import socket
import threading

import psycopg2
import psycopg2.extensions
import psycopg2.extras
import psycopg2.pool

DSN_PADRAO = "postgresql://glassflow:glassflow@localhost:5432/glassflow"

IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")
OPERADORES = {"eq": "=", "neq": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<=",
              "like": "like", "ilike": "ilike"}
RESERVADOS = {"select", "order", "limit", "or", "and"}

_pool = None
_trava = threading.Lock()
_cache_fk = {}
_cache_fn = {}


def dsn():
    return (os.environ.get("DATABASE_URL") or "").strip() or DSN_PADRAO


def _ident(nome):
    if not isinstance(nome, str) or not IDENT.match(nome):
        raise RuntimeError(f"Nome inválido: {nome!r}")
    return f'"{nome}"'


def _erro(e):
    msg = (getattr(e, "diag", None) and e.diag.message_primary) or str(e).split("\n")[0]
    return RuntimeError("Erro do banco: " + json.dumps({"message": msg}, ensure_ascii=False))


def servidor_responde():
    """True/False se algo atende na porta do DATABASE_URL; None quando não dá para saber (socket unix)."""
    info = psycopg2.extensions.parse_dsn(dsn())
    host = info.get("host") or "localhost"
    if host.startswith("/"):
        return None
    try:
        socket.create_connection((host, int(info.get("port") or 5432)), timeout=2).close()
        return True
    except OSError:
        return False


def explicar_falha():
    """Diz em português por que a conexão falhou (a mensagem original do PostgreSQL vem em outra codificação no Windows)."""
    info = psycopg2.extensions.parse_dsn(dsn())
    host, porta = info.get("host") or "localhost", info.get("port") or "5432"
    if "SUA_SENHA" in dsn():
        return "Troque SUA_SENHA, no DATABASE_URL do arquivo .env, pela senha do seu PostgreSQL."
    resp = servidor_responde()
    if resp is False:
        return (f"O PostgreSQL não está respondendo em {host}:{porta}. Confira se ele está instalado e se o "
                "serviço está rodando, e se a porta do DATABASE_URL (.env) é a mesma.")
    return (f"O PostgreSQL respondeu, mas recusou a conexão. Confira no DATABASE_URL (.env) o usuário "
            f"({info.get('user') or 'não informado'}), a senha e o nome do banco.")


def _sem_conexao(e):
    return RuntimeError("Não consegui conectar ao banco de dados. " + explicar_falha())


def _conexao():
    global _pool
    with _trava:
        if _pool is None:
            try:
                _pool = psycopg2.pool.ThreadedConnectionPool(1, 8, dsn(), options="-c timezone=UTC0 -c client_encoding=UTF8")
            except (psycopg2.OperationalError, UnicodeDecodeError) as e:
                raise _sem_conexao(e)
    try:
        con = _pool.getconn()
    except psycopg2.Error as e:
        raise _sem_conexao(e)
    con.autocommit = True
    return con


def _executar(sql, args=(), retorno="todas"):
    """Roda uma instrução. retorno: 'todas' (lista de linhas), 'nenhuma'."""
    con = _conexao()
    quebrou = False
    try:
        with con.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchall() if retorno == "todas" else None
    except psycopg2.OperationalError as e:
        quebrou = True
        raise _sem_conexao(e)
    except psycopg2.InterfaceError as e:
        quebrou = True
        raise _sem_conexao(e)
    except psycopg2.Error as e:
        raise _erro(e)
    finally:
        _pool.putconn(con, close=quebrou or con.closed)


def fechar_pool():
    global _pool
    with _trava:
        if _pool is not None:
            _pool.closeall()
            _pool = None
    _cache_fk.clear()
    _cache_fn.clear()


def _valor(v):
    return psycopg2.extras.Json(v) if isinstance(v, (list, dict)) else v



def _condicao(coluna, expr, alias=""):
    c = f"{alias}{_ident(coluna)}"
    op, _, val = str(expr).partition(".")
    if op == "in":
        itens = [x.strip().strip('"') for x in val.strip()[1:-1].split(",")] if val.strip() else []
        if not itens:
            return "false", []
        return f"{c} in ({','.join(['%s'] * len(itens))})", itens
    if op == "is":
        v = val.lower()
        if v in ("null", "true", "false"):
            return f"{c} is {v}", []
        raise RuntimeError(f"Filtro inválido: {expr!r}")
    if op in ("like", "ilike"):
        return f"{c} {op} %s", [val.replace("*", "%")]
    if op in OPERADORES:
        return f"{c} {OPERADORES[op]} %s", [val]
    raise RuntimeError(f"Operador inválido: {op!r}")


def _grupo(texto, alias, juntar):
    texto = texto.strip()
    if not (texto.startswith("(") and texto.endswith(")")):
        raise RuntimeError(f"Filtro inválido: {texto!r}")
    partes, args = [], []
    for item in texto[1:-1].split(","):
        col, op, val = item.split(".", 2)
        c, a = _condicao(col, f"{op}.{val}", alias)
        partes.append(c)
        args += a
    return "(" + f" {juntar} ".join(partes) + ")", args


def _where(params, alias=""):
    partes, args = [], []
    for k, v in (params or {}).items():
        if k in RESERVADOS:
            continue
        c, a = _condicao(k, v, alias)
        partes.append(c)
        args += a
    for chave, juntar in (("and", "and"), ("or", "or")):
        if (params or {}).get(chave):
            c, a = _grupo(params[chave], alias, juntar)
            partes.append(c)
            args += a
    return (" where " + " and ".join(partes)) if partes else "", args


def _ordem(params, alias=""):
    if not (params or {}).get("order"):
        return ""
    saida = []
    for o in params["order"].split(","):
        p = o.split(".")
        col, direcao, extra = p[0], (p[1] if len(p) > 1 else "asc"), (p[2] if len(p) > 2 else "")
        if direcao not in ("asc", "desc") or extra not in ("", "nullsfirst", "nullslast"):
            raise RuntimeError(f"Ordenação inválida: {o!r}")
        nulos = {"nullsfirst": " nulls first", "nullslast": " nulls last"}.get(extra, "")
        saida.append(f"{alias}{_ident(col)} {direcao}{nulos}")
    return " order by " + ", ".join(saida)


def _limite(params):
    if (params or {}).get("limit"):
        return f" limit {int(params['limit'])}"
    return ""



def _fks(tabela):
    """Chaves estrangeiras que saem de `tabela`: {tabela_destino: [(coluna_origem, coluna_destino)]}."""
    if tabela not in _cache_fk:
        linhas = _executar("""
            select cl.relname as destino, a.attname as origem, af.attname as ref
            from pg_constraint c
            join pg_class co on co.oid = c.conrelid
            join pg_namespace n on n.oid = co.relnamespace and n.nspname = 'public'
            join pg_class cl on cl.oid = c.confrelid
            join lateral unnest(c.conkey, c.confkey) as k(o, r) on true
            join pg_attribute a on a.attrelid = c.conrelid and a.attnum = k.o
            join pg_attribute af on af.attrelid = c.confrelid and af.attnum = k.r
            where c.contype = 'f' and co.relname = %s""", (tabela,))
        mapa = {}
        for destino, origem, ref in linhas:
            mapa.setdefault(destino, []).append((origem, ref))
        _cache_fk[tabela] = mapa
    return _cache_fk[tabela]


def _separar(sel):
    """Divide 'a,b,x:t(c,d)' respeitando parênteses."""
    itens, nivel, atual = [], 0, ""
    for ch in sel:
        if ch == "(":
            nivel += 1
        elif ch == ")":
            nivel -= 1
        if ch == "," and nivel == 0:
            itens.append(atual.strip())
            atual = ""
        else:
            atual += ch
    if atual.strip():
        itens.append(atual.strip())
    return itens


EMBUTIDO = re.compile(r"^([a-z_][a-z0-9_]*)(?::([a-z_][a-z0-9_]*))?\((.*)\)$")


def _colunas(tabela, sel):
    cols = []
    for item in _separar(sel or "*"):
        m = EMBUTIDO.match(item)
        if not m:
            cols.append("b.*" if item == "*" else f"b.{_ident(item)}")
            continue
        apelido, alvo, interno = m.group(1), m.group(2) or m.group(1), m.group(3)
        if m.group(2) is None:
            apelido = alvo
        saida = ",".join("t.*" if x == "*" else f"t.{_ident(x)}" for x in _separar(interno or "*"))
        da_origem = _fks(tabela).get(alvo)
        if da_origem:
            cond = " and ".join(f"t.{_ident(ref)} = b.{_ident(o)}" for o, ref in da_origem)
            sub = f"(select to_jsonb(x) from (select {saida} from {_ident(alvo)} t where {cond}) x)"
        else:
            volta = _fks(alvo).get(tabela)
            if not volta:
                raise RuntimeError(f"Não há relação entre {tabela} e {alvo}.")
            cond = " and ".join(f"t.{_ident(o)} = b.{_ident(ref)}" for o, ref in volta)
            sub = (f"(select coalesce(jsonb_agg(to_jsonb(x)), '[]'::jsonb) "
                   f"from (select {saida} from {_ident(alvo)} t where {cond}) x)")
        cols.append(f"{sub} as {_ident(apelido)}")
    return ", ".join(cols)



def select(tabela, params=None):
    params = params or {}
    where, args = _where(params, "b.")
    sql = (f"select to_jsonb(r) from (select {_colunas(tabela, params.get('select'))} "
           f"from {_ident(tabela)} b{where}{_ordem(params, 'b.')}{_limite(params)}) r")
    return [linha[0] for linha in _executar(sql, args)]


def insert(tabela, linha):
    linhas = linha if isinstance(linha, list) else [linha]
    if not linhas:
        return []
    cols = list(dict.fromkeys(c for r in linhas for c in r))
    valores, args = [], []
    for r in linhas:
        marcas = []
        for c in cols:
            if c in r:
                marcas.append("%s")
                args.append(_valor(r[c]))
            else:
                marcas.append("default")
        valores.append("(" + ",".join(marcas) + ")")
    sql = (f"insert into {_ident(tabela)} as t ({','.join(_ident(c) for c in cols)}) "
           f"values {','.join(valores)} returning to_jsonb(t)")
    return [x[0] for x in _executar(sql, args)]


def update(tabela, filtros, dados):
    if not filtros:
        raise RuntimeError("Atualização sem filtro não é permitida.")
    where, args = _where(filtros, "t.")
    sets = ",".join(f"{_ident(c)} = %s" for c in dados)
    sql = f"update {_ident(tabela)} as t set {sets}{where} returning to_jsonb(t)"
    return [x[0] for x in _executar(sql, [_valor(v) for v in dados.values()] + args)]


def delete(tabela, filtros):
    if not filtros:
        raise RuntimeError("Exclusão sem filtro não é permitida.")
    where, args = _where(filtros, "t.")
    _executar(f"delete from {_ident(tabela)} as t{where}", args, retorno="nenhuma")
    return None


def _assinatura(nome):
    if nome not in _cache_fn:
        linhas = _executar("""
            select coalesce(p.proargnames, '{}'::text[]),
                   array(select format_type(t, null)
                         from unnest(p.proargtypes::oid[]) with ordinality u(t, i) order by i),
                   p.proretset, p.prorettype::regtype::text
            from pg_proc p join pg_namespace n on n.oid = p.pronamespace
            where n.nspname = 'public' and p.proname = %s""", (nome,))
        if not linhas:
            raise RuntimeError(f"Função {nome} não encontrada no banco. Rode: python init_db.py")
        nomes, tipos, conjunto, retorno = linhas[0]
        _cache_fn[nome] = (list(nomes)[:len(tipos)], list(tipos), conjunto, retorno)
    return _cache_fn[nome]


def rpc(nome, args=None):
    args = args or {}
    nomes, tipos, conjunto, retorno = _assinatura(nome)
    chamada, valores = [], []
    for k, v in args.items():
        if k not in nomes:
            raise RuntimeError(f"Argumento {k} não existe na função {nome}.")
        chamada.append(f"{_ident(k)} => %s::{tipos[nomes.index(k)]}")
        valores.append(_valor(v))
    fn = f"{_ident(nome)}({','.join(chamada)})"
    if retorno == "void":
        _executar(f"select {fn}", valores, retorno="nenhuma")
        return None
    if conjunto:
        return [x[0] for x in _executar(f"select to_jsonb(f) from {fn} f", valores)]
    return _executar(f"select to_jsonb({fn})", valores)[0][0]
