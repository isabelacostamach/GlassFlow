"""Cria e prepara o banco de dados local.

    python init_db.py                 cria as tabelas (se ainda não existirem) e o código de acesso
    python init_db.py --novo-codigo   gera mais um código de acesso
    python init_db.py --resetar       APAGA tudo e recria do zero

Usa o DATABASE_URL do .env (padrão: o PostgreSQL do docker-compose.yml, opcional).
Sem PostgreSQL instalado, rode `python run_local.py`, que já faz tudo isso.
"""
import argparse
import sys
import time
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import psycopg2
import psycopg2.extensions
import psycopg2.sql

import db

SQL_DIR = Path(__file__).resolve().parent / "sql"


def criar_banco_se_preciso():
    """Se o banco do DATABASE_URL ainda não existe, cria (precisa só de acesso ao banco 'postgres')."""
    nome = psycopg2.extensions.parse_dsn(db.dsn()).get("dbname")
    if not nome:
        return
    try:
        con = psycopg2.connect(psycopg2.extensions.make_dsn(db.dsn(), dbname="postgres"),
                               options="-c client_encoding=UTF8")
    except (psycopg2.OperationalError, UnicodeDecodeError):
        return
    try:
        con.autocommit = True
        with con.cursor() as cur:
            cur.execute("select 1 from pg_database where datname = %s", (nome,))
            if cur.fetchone() is None:
                ident = psycopg2.sql.Identifier(nome)
                try:
                    cur.execute(psycopg2.sql.SQL("create database {} encoding 'UTF8' template template0").format(ident))
                except psycopg2.Error:
                    cur.execute(psycopg2.sql.SQL("create database {}").format(ident))
                print(f"Banco '{nome}' criado.")
    finally:
        con.close()


def conectar(tentativas=10):
    for i in range(tentativas):
        try:
            con = psycopg2.connect(db.dsn(), options="-c client_encoding=UTF8")
            con.autocommit = True
            return con
        except (psycopg2.OperationalError, UnicodeDecodeError):
            if i == 0:
                criar_banco_se_preciso()
            if db.servidor_responde() is not False and i > 0:
                break
            if i == 0 and db.servidor_responde() is False:
                print("Aguardando o PostgreSQL ficar pronto...", file=sys.stderr)
            time.sleep(1)
    raise SystemExit("Não consegui conectar ao PostgreSQL.\n" + db.explicar_falha())


def criado(cur):
    cur.execute("select to_regclass('public.empresa') is not null")
    return cur.fetchone()[0]


def resetar(cur):
    cur.execute("drop schema if exists public cascade; drop schema if exists auth cascade; "
                "create schema public;")


def aplicar_scripts(cur):
    for arq in sorted(SQL_DIR.glob("[0-9][0-9]_*.sql")):
        print(f"  rodando {arq.name}")
        cur.execute(arq.read_text(encoding="utf-8"))


def novo_codigo(cur, nome="Demo"):
    cur.execute("select criar_codigo_acesso(%s)", (nome,))
    return cur.fetchone()[0]


def inicializar(silencioso=False):
    """Cria o banco se ainda não existir. Devolve o código de acesso criado, ou None."""
    con = conectar()
    try:
        cur = con.cursor()
        if criado(cur):
            return None
        if not silencioso:
            print("Criando as tabelas do GlassFlow...")
        aplicar_scripts(cur)
        codigo = novo_codigo(cur)
        db.fechar_pool()
        return codigo
    finally:
        con.close()


def mostrar_codigo(codigo):
    print(f"\nCódigo de acesso: {codigo}")
    print("Ele aparece só desta vez. Para gerar outro: python init_db.py --novo-codigo\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--novo-codigo", action="store_true", help="gera mais um código de acesso")
    ap.add_argument("--resetar", action="store_true", help="apaga todos os dados e recria o banco")
    a = ap.parse_args()

    con = conectar()
    cur = con.cursor()
    if a.resetar:
        if input("Isso apaga TODOS os dados do banco. Digite 'sim' para continuar: ").strip().lower() != "sim":
            raise SystemExit("Cancelado.")
        resetar(cur)
        db.fechar_pool()
    if a.novo_codigo and criado(cur):
        mostrar_codigo(novo_codigo(cur, "Demo"))
        return
    if criado(cur):
        print("O banco já está criado. Use --novo-codigo para gerar um código de acesso.")
        return
    print("Criando as tabelas do GlassFlow...")
    aplicar_scripts(cur)
    mostrar_codigo(novo_codigo(cur))
    print("Pronto. Agora rode: python app.py")


if __name__ == "__main__":
    main()
