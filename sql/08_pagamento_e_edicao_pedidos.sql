create table if not exists pagamento_config (
  id int primary key default 1 check (id = 1),
  dias_restante int not null default 30 check (dias_restante between 0 and 365),
  max_parcelas int not null default 12 check (max_parcelas between 2 and 24),
  entrada_sugerida_pct int not null default 50 check (entrada_sugerida_pct between 1 and 99),
  condicao_padrao text not null default 'entrada_restante_conclusao',
  condicoes_ativas jsonb not null default '["integral","entrada_restante_conclusao","parcelado"]',
  rotulos jsonb not null default '{"integral":"Pagamento integral","entrada_restante_conclusao":"Entrada + restante","parcelado":"Parcelado"}'
);
insert into pagamento_config (id) values (1) on conflict (id) do nothing;

grant all on pagamento_config to anon, authenticated, service_role;
alter table pagamento_config enable row level security;
drop policy if exists "acesso_total" on pagamento_config;
create policy "acesso_total" on pagamento_config for all to anon, authenticated using (true) with check (true);

alter table pedidos add column if not exists motivo_cancelamento text;
alter table pedidos add column if not exists cancelado_em timestamptz;

create or replace function renegociar_pedido(p jsonb) returns void
language plpgsql as $$
declare
  v_id uuid := (p->>'pedido_id')::uuid;
  v_status status_operacional;
  v_total numeric(12,2);
  v_soma numeric(12,2);
  v_recebido numeric(12,2);
  pa jsonb;
begin
  select status_operacional into v_status from pedidos where id = v_id for update;
  if not found then
    raise exception 'Pedido não encontrado.';
  end if;
  if v_status = 'cancelado' then
    raise exception 'Este pedido está cancelado. Reative o pedido antes de refazer as parcelas.';
  end if;

  update pedidos set
    valor_bruto = (p->'dados'->>'valor_bruto')::numeric,
    desconto = coalesce(nullif(p->'dados'->>'desconto', '')::numeric, 0),
    condicao_pagamento = (p->'dados'->>'condicao_pagamento')::condicao_pagamento,
    data_prevista = nullif(p->'dados'->>'data_prevista', '')::date
  where id = v_id
  returning valor_total into v_total;

  select coalesce(sum(valor), 0) into v_recebido from recebimentos where pedido_id = v_id and not estornado;
  if v_total < v_recebido then
    raise exception 'O novo total não pode ficar abaixo do que já foi recebido.';
  end if;

  update parcelas set cancelada = true
  where pedido_id = v_id and not cancelada
    and not exists (select 1 from recebimentos r where r.parcela_id = parcelas.id and not r.estornado);

  for pa in select value from jsonb_array_elements(coalesce(p->'dados'->'parcelas', '[]'::jsonb)) loop
    insert into parcelas (pedido_id, numero, descricao, valor, vencimento)
    values (v_id, (pa->>'numero')::int, coalesce(pa->>'descricao', 'Parcela'), (pa->>'valor')::numeric, (pa->>'vencimento')::date);
  end loop;

  select coalesce(sum(valor), 0) into v_soma from parcelas where pedido_id = v_id and not cancelada;
  if v_soma <> v_total then
    raise exception 'As parcelas (R$ %) não fecham com o total do pedido (R$ %). Nada foi alterado.', v_soma, v_total;
  end if;
end $$;

create or replace function cancelar_pedido(p_id uuid, p_motivo text) returns void
language plpgsql as $$
declare
  v_status status_operacional;
begin
  select status_operacional into v_status from pedidos where id = p_id for update;
  if not found then
    raise exception 'Pedido não encontrado.';
  end if;
  if v_status = 'cancelado' then
    raise exception 'Este pedido já está cancelado.';
  end if;
  if nullif(trim(p_motivo), '') is null then
    raise exception 'Informe o motivo do cancelamento.';
  end if;
  if exists (select 1 from recebimentos where pedido_id = p_id and not estornado) then
    raise exception 'Este pedido tem recebimentos. Estorne todos na aba Financeiro antes de cancelar.';
  end if;

  update parcelas set cancelada = true where pedido_id = p_id and not cancelada;
  update agendamentos set status = 'cancelado'
  where pedido_id = p_id and status in ('agendado', 'confirmado', 'reagendado');
  update pedidos set status_operacional = 'cancelado', motivo_cancelamento = trim(p_motivo), cancelado_em = now()
  where id = p_id;
end $$;

create or replace function reativar_pedido(p_id uuid) returns void
language plpgsql as $$
declare
  v_status status_operacional;
begin
  select status_operacional into v_status from pedidos where id = p_id for update;
  if not found then
    raise exception 'Pedido não encontrado.';
  end if;
  if v_status <> 'cancelado' then
    raise exception 'Este pedido não está cancelado.';
  end if;
  update pedidos set status_operacional = 'fechado', motivo_cancelamento = null, cancelado_em = null where id = p_id;
end $$;

grant execute on all functions in schema public to anon, authenticated, service_role;
