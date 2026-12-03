create or replace view v_contas_receber as
select
  pa.id, pa.pedido_id, pa.numero, pa.descricao, pa.valor, pa.vencimento,
  pa.valor_recebido, pa.saldo, pa.ultimo_recebimento, pa.situacao,
  pe.numero as pedido_numero,
  coalesce(pe.cliente_nome, c.nome) as cliente_nome,
  pe.status_operacional
from v_parcelas pa
join pedidos pe on pe.id = pa.pedido_id
left join clientes c on c.id = pe.cliente_id
where pe.status_operacional <> 'cancelado' and not pa.cancelada;

alter view v_contas_receber set (security_invoker = true);

create or replace function resumo_financeiro(p_ini date, p_fim date)
returns table (
  contratado numeric,
  recebido numeric,
  despesas_pagas numeric,
  saldo_periodo numeric,
  saldo_anterior numeric,
  a_receber numeric,
  vencido numeric,
  despesas_pendentes numeric
)
language sql stable as $$
  with r as (
    select coalesce(sum(valor), 0) as v from recebimentos
    where not estornado and data_recebimento >= p_ini and data_recebimento < p_fim
  ), d as (
    select coalesce(sum(valor), 0) as v from despesas
    where status = 'paga' and data_pagamento >= p_ini and data_pagamento < p_fim
  ), r0 as (
    select coalesce(sum(valor), 0) as v from recebimentos where not estornado and data_recebimento < p_ini
  ), d0 as (
    select coalesce(sum(valor), 0) as v from despesas where status = 'paga' and data_pagamento < p_ini
  )
  select
    coalesce((select sum(valor_total) from pedidos
              where status_operacional <> 'cancelado' and data_fechamento >= p_ini and data_fechamento < p_fim), 0),
    r.v,
    d.v,
    r.v - d.v,
    r0.v - d0.v,
    coalesce((select sum(saldo) from v_contas_receber where saldo > 0), 0),
    coalesce((select sum(saldo) from v_contas_receber where situacao = 'em_atraso'), 0),
    coalesce((select sum(valor) from despesas
              where status = 'pendente' and data_despesa >= p_ini and data_despesa < p_fim), 0)
  from r, d, r0, d0;
$$;

create or replace function fluxo_mensal(p_meses int default 6)
returns table (mes date, entradas numeric, saidas numeric)
language sql stable as $$
  select m::date,
    coalesce((select sum(valor) from recebimentos
              where not estornado and date_trunc('month', data_recebimento) = m), 0),
    coalesce((select sum(valor) from despesas
              where status = 'paga' and date_trunc('month', data_pagamento) = m), 0)
  from generate_series(
         date_trunc('month', current_date) - ((p_meses - 1) * interval '1 month'),
         date_trunc('month', current_date),
         interval '1 month') as m
  order by 1;
$$;
