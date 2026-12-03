create table orcamentos (
  id uuid primary key default gen_random_uuid(),
  numero bigint generated always as identity unique,
  cliente_id uuid references clientes(id),
  cliente_nome text not null,
  itens jsonb not null,
  subtotal numeric(12,2) not null,
  acrescimo_pct numeric(5,2) not null,
  total numeric(12,2) not null,
  status text not null default 'aberto' check (status in ('aberto','aprovado','recusado')),
  observacoes text,
  pedido_id uuid references pedidos(id),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  updated_by uuid references profiles(id)
);

create trigger trg_orcamentos_update before update on orcamentos
  for each row execute function set_updated_at();

alter table orcamentos enable row level security;
create policy "autenticados_acesso_total" on orcamentos
  for all to authenticated using (true) with check (true);
