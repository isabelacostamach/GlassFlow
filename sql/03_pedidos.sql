alter table orcamentos add column if not exists updated_by uuid references profiles(id);

alter table pedidos alter column cliente_id drop not null;
alter table pedidos add column if not exists cliente_nome text;
alter table pedidos add column if not exists cliente_telefone text;
alter table pedidos add column if not exists orcamento_id uuid references orcamentos(id);
alter table pedidos add constraint pedido_tem_cliente
  check (cliente_id is not null or nullif(trim(cliente_nome), '') is not null);

create or replace view v_pedidos_resumo as
select
  pe.id, pe.numero, pe.cliente_id, coalesce(pe.cliente_nome, c.nome) as cliente_nome,
  pe.tipo_servico_id, ts.nome as tipo_servico,
  pe.data_fechamento, pe.data_prevista,
  pe.valor_total,
  coalesce(rec.total,0)                              as valor_recebido,
  pe.valor_total - coalesce(rec.total,0)             as saldo_pendente,
  pe.status_operacional,
  case
    when pe.status_operacional = 'cancelado' then 'cancelado'
    when pe.valor_total > 0 and coalesce(rec.total,0) >= pe.valor_total then 'pago'
    when coalesce(atr.qtd,0) > 0 then 'em_atraso'
    when coalesce(rec.total,0) > 0 then 'parcialmente_pago'
    else 'nao_iniciado'
  end as status_financeiro,
  pe.created_at
from pedidos pe
left join clientes c on c.id = pe.cliente_id
left join tipos_servico ts on ts.id = pe.tipo_servico_id
left join lateral (
  select sum(valor) as total from recebimentos
  where pedido_id = pe.id and not estornado
) rec on true
left join lateral (
  select count(*) as qtd from v_parcelas
  where pedido_id = pe.id and situacao = 'em_atraso'
) atr on true;

create or replace view v_fluxo_caixa as
with mov as (
  select r.id, 'entrada'::text as tipo, r.data_recebimento as data,
         'Recebimento - Pedido #' || pe.numero || ' (' || coalesce(pe.cliente_nome, c.nome, '—') || ')' as descricao,
         'Recebimentos'::text as categoria,
         fp.nome as forma_pagamento, r.valor as valor
  from recebimentos r
  join pedidos pe on pe.id = r.pedido_id
  left join clientes c on c.id = pe.cliente_id
  left join formas_pagamento fp on fp.id = r.forma_pagamento_id
  where not r.estornado
  union all
  select d.id, 'saida', d.data_pagamento, d.descricao, cd.nome,
         fp.nome, d.valor
  from despesas d
  join categorias_despesa cd on cd.id = d.categoria_id
  left join formas_pagamento fp on fp.id = d.forma_pagamento_id
  where d.status = 'paga'
)
select *,
  sum(case when tipo = 'entrada' then valor else -valor end)
    over (order by data, tipo, id) as saldo_acumulado
from mov;

alter view v_pedidos_resumo set (security_invoker = true);
alter view v_fluxo_caixa set (security_invoker = true);

create or replace function fechar_pedido(p jsonb) returns uuid
language plpgsql as $$
declare
  v_id uuid;
  v_ped jsonb := p->'pedido';
  v_rec jsonb := p->'entrada_recebida';
  v_parc uuid;
  it jsonb;
  pa jsonb;
begin
  insert into pedidos (
    cliente_nome, cliente_telefone, tipo_servico_id, descricao, endereco_servico,
    data_fechamento, valor_bruto, desconto, condicao_pagamento, data_prevista,
    observacoes, orcamento_id)
  values (
    nullif(trim(v_ped->>'cliente_nome'), ''),
    nullif(v_ped->>'cliente_telefone', ''),
    nullif(v_ped->>'tipo_servico_id', '')::uuid,
    nullif(v_ped->>'descricao', ''),
    nullif(v_ped->>'endereco_servico', ''),
    coalesce(nullif(v_ped->>'data_fechamento', '')::date, current_date),
    (v_ped->>'valor_bruto')::numeric,
    coalesce(nullif(v_ped->>'desconto', '')::numeric, 0),
    coalesce(nullif(v_ped->>'condicao_pagamento', '')::condicao_pagamento, 'integral'),
    nullif(v_ped->>'data_prevista', '')::date,
    nullif(v_ped->>'observacoes', ''),
    nullif(v_ped->>'orcamento_id', '')::uuid)
  returning id into v_id;

  for it in select value from jsonb_array_elements(coalesce(p->'itens', '[]'::jsonb)) loop
    insert into itens_pedido (pedido_id, descricao, quantidade, valor_unitario)
    values (v_id, it->>'descricao', coalesce((it->>'quantidade')::numeric, 1), coalesce((it->>'valor_unitario')::numeric, 0));
  end loop;

  for pa in select value from jsonb_array_elements(coalesce(p->'parcelas', '[]'::jsonb)) loop
    insert into parcelas (pedido_id, numero, descricao, valor, vencimento)
    values (v_id, (pa->>'numero')::int, coalesce(pa->>'descricao', 'Parcela'), (pa->>'valor')::numeric, (pa->>'vencimento')::date)
    returning id into v_parc;

    if v_rec is not null and v_rec <> 'null'::jsonb
       and (v_rec->>'parcela_numero')::int = (pa->>'numero')::int then
      insert into recebimentos (pedido_id, parcela_id, valor, data_recebimento, forma_pagamento_id)
      values (v_id, v_parc, (v_rec->>'valor')::numeric,
              coalesce(nullif(v_rec->>'data', '')::date, current_date),
              nullif(v_rec->>'forma_pagamento_id', '')::uuid);
    end if;
  end loop;

  if nullif(v_ped->>'orcamento_id', '') is not null then
    update orcamentos set status = 'aprovado', pedido_id = v_id
    where id = (v_ped->>'orcamento_id')::uuid;
  end if;

  return v_id;
end $$;
