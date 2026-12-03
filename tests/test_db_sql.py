"""Confere o SQL que o db.py monta a partir dos filtros no estilo PostgREST (sem precisar de banco)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
pytest.importorskip("psycopg2")
import db


@pytest.fixture
def capturar(monkeypatch):
    chamadas = []

    def falso(sql, args=(), retorno="todas"):
        chamadas.append((" ".join(sql.split()), list(args)))
        return [] if retorno == "todas" else None
    monkeypatch.setattr(db, "_executar", falso)
    monkeypatch.setattr(db, "_fks", lambda t: {"tipos_servico": [("tipo_servico_id", "id")]} if t == "pedidos"
                        else {"pedidos": [("pedido_id", "id")]} if t == "itens_pedido" else {})
    return chamadas


def test_filtros_ordem_e_limite(capturar):
    db.select("v_pedidos_resumo", {"select": "id,numero", "status": "in.(a,b)", "saldo": "gt.0",
                                   "order": "data.asc,hora.asc.nullsfirst", "limit": "5"})
    sql, args = capturar[0]
    assert 'b."status" in (%s,%s)' in sql and 'b."saldo" > %s' in sql
    assert 'order by b."data" asc, b."hora" asc nulls first limit 5' in sql
    assert args == ["a", "b", "0"]


def test_or_e_and(capturar):
    db.select("t", {"or": "(nome.ilike.*ana*,numero.eq.5)", "and": "(d.gte.2026-01-01,d.lt.2026-02-01)"})
    sql, args = capturar[0]
    assert '(b."d" >= %s and b."d" < %s)' in sql and '(b."nome" ilike %s or b."numero" = %s)' in sql
    assert "%ana%" in args


def test_relacoes_embutidas(capturar):
    db.select("pedidos", {"select": "*,tipo:tipos_servico(nome),itens:itens_pedido(descricao)"})
    sql, _ = capturar[0]
    assert 'from "tipos_servico" t where t."id" = b."tipo_servico_id"' in sql
    assert "jsonb_agg" in sql and 't."pedido_id" = b."id"' in sql


def test_identificador_malicioso_e_recusado(capturar):
    with pytest.raises(RuntimeError):
        db.select("pedidos; drop table x", {})
    with pytest.raises(RuntimeError):
        db.select("pedidos", {"id; drop": "eq.1"})
    with pytest.raises(RuntimeError):
        db.update("pedidos", {}, {"a": 1})
    with pytest.raises(RuntimeError):
        db.delete("pedidos", {})


def test_insert_em_lote_usa_default_para_colunas_ausentes(capturar):
    db.insert("despesas", [{"a": 1, "b": 2}, {"a": 3}])
    sql, args = capturar[0]
    assert "values (%s,%s),(%s,default)" in sql and len(args) == 3
