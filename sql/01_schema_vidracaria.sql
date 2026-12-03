
create type status_operacional as enum (
  'fechado','aguardando_medicao','aguardando_material',
  'aguardando_agendamento','agendado','em_andamento','concluido','cancelado'
);

create type condicao_pagamento as enum (
  'integral','entrada_restante_conclusao','parcelado','outra'
);

create type tipo_agendamento as enum (
  'medicao','instalacao','manutencao','entrega','visita_tecnica'
);

create type status_agendamento as enum (
  'agendado','confirmado','realizado','reagendado','cancelado'
);

create type status_despesa as enum ('pendente','paga','cancelada');

create or replace function set_updated_at() returns trigger
language plpgsql as $$
begin
  new.updated_at = now();
  new.updated_by = auth.uid();
  return new;
end $$;

create or replace function set_created_by() returns trigger
language plpgsql as $$
begin
  if new.created_by is null then new.created_by = auth.uid(); end if;
  new.updated_by = auth.uid();
  return new;
end $$;

create or replace function bloquear_delete() returns trigger
language plpgsql as $$
begin
  raise exception 'Exclusão definitiva não permitida em %. Use cancelamento/estorno.', tg_table_name;
end $$;

create table profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  nome text not null,
  ativo boolean not null default true,
  created_at timestamptz not null default now()
);

create or replace function handle_new_user() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  insert into profiles (id, nome)
  values (new.id, coalesce(new.raw_user_meta_data->>'nome', split_part(new.email,'@',1)));
  return new;
end $$;

create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function handle_new_user();

create table empresa (
  id int primary key default 1 check (id = 1),
  nome text not null default 'Minha Vidraçaria',
  cnpj text,
  telefone text,
  email text,
  endereco text,
  updated_at timestamptz not null default now()
);
insert into empresa default values;

create table tecnicos (
  id uuid primary key default gen_random_uuid(),
  nome text not null,
  telefone text,
  ativo boolean not null default true,
  created_at timestamptz not null default now()
);

create table tipos_servico (
  id uuid primary key default gen_random_uuid(),
  nome text not null unique,
  ativo boolean not null default true
);
insert into tipos_servico (nome) values
  ('Box de banheiro'),('Espelhos'),('Envidraçamento de sacadas'),
  ('Manutenções'),('Guarda-corpo'),('Portas e janelas'),('Outros serviços');

create table formas_pagamento (
  id uuid primary key default gen_random_uuid(),
  nome text not null unique,
  ativo boolean not null default true
);
insert into formas_pagamento (nome) values
  ('PIX'),('Dinheiro'),('Cartão de crédito'),('Cartão de débito'),
  ('Transferência'),('Boleto'),('Cheque');

create table categorias_despesa (
  id uuid primary key default gen_random_uuid(),
  nome text not null unique,
  ativo boolean not null default true
);
insert into categorias_despesa (nome) values
  ('Vidros'),('Ferragens e acessórios'),('Perfis de alumínio'),('Combustível'),
  ('Manutenção de veículos'),('Funcionários'),('Fornecedores'),('Aluguel'),
  ('Contas fixas'),('Outros gastos');

create table clientes (
  id uuid primary key default gen_random_uuid(),
  nome text not null,
  telefone text,
  whatsapp text,
  email text,
  endereco text,
  observacoes text,
  ativo boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  created_by uuid references profiles(id),
  updated_by uuid references profiles(id)
);

create unique index clientes_telefone_unico
  on clientes ((regexp_replace(telefone,'\D','','g')))
  where telefone is not null and telefone <> '';
create unique index clientes_email_unico
  on clientes (lower(email)) where email is not null and email <> '';
create index clientes_nome_idx on clientes (lower(nome));

create table pedidos (
  id uuid primary key default gen_random_uuid(),
  numero bigint generated always as identity unique,
  cliente_id uuid not null references clientes(id),
  tipo_servico_id uuid references tipos_servico(id),
  descricao text,
  endereco_servico text,
  data_fechamento date not null default current_date,
  responsavel_atendimento_id uuid references profiles(id),
  responsavel_execucao_id uuid references tecnicos(id),
  valor_bruto numeric(12,2) not null default 0 check (valor_bruto >= 0),
  desconto numeric(12,2) not null default 0 check (desconto >= 0),
  valor_total numeric(12,2) generated always as (valor_bruto - desconto) stored,
  condicao_pagamento condicao_pagamento not null default 'integral',
  data_prevista date,
  status_operacional status_operacional not null default 'fechado',
  observacoes text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  created_by uuid references profiles(id),
  updated_by uuid references profiles(id),
  constraint desconto_valido check (desconto <= valor_bruto)
);
create index pedidos_cliente_idx on pedidos (cliente_id);
create index pedidos_status_idx on pedidos (status_operacional);
create index pedidos_data_idx on pedidos (data_fechamento);

create table itens_pedido (
  id uuid primary key default gen_random_uuid(),
  pedido_id uuid not null references pedidos(id) on delete cascade,
  descricao text not null,
  tipo_servico_id uuid references tipos_servico(id),
  quantidade numeric(10,2) not null default 1 check (quantidade > 0),
  valor_unitario numeric(12,2) not null default 0 check (valor_unitario >= 0),
  created_at timestamptz not null default now()
);

create table parcelas (
  id uuid primary key default gen_random_uuid(),
  pedido_id uuid not null references pedidos(id),
  numero int not null default 1,
  descricao text not null default 'Parcela',
  valor numeric(12,2) not null check (valor > 0),
  vencimento date not null,
  cancelada boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  created_by uuid references profiles(id),
  updated_by uuid references profiles(id)
);
create index parcelas_pedido_idx on parcelas (pedido_id);
create index parcelas_venc_idx on parcelas (vencimento);

create table recebimentos (
  id uuid primary key default gen_random_uuid(),
  pedido_id uuid not null references pedidos(id),
  parcela_id uuid references parcelas(id),
  valor numeric(12,2) not null check (valor > 0),
  data_recebimento date not null default current_date,
  forma_pagamento_id uuid references formas_pagamento(id),
  observacoes text,
  estornado boolean not null default false,
  estornado_em timestamptz,
  motivo_estorno text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  created_by uuid references profiles(id),
  updated_by uuid references profiles(id)
);
create index recebimentos_pedido_idx on recebimentos (pedido_id);
create index recebimentos_data_idx on recebimentos (data_recebimento);

create or replace function validar_recebimento() returns trigger
language plpgsql as $$
declare
  v_total numeric(12,2);
  v_ja_recebido numeric(12,2);
  v_parc numeric(12,2);
  v_parc_recebido numeric(12,2);
begin
  if new.estornado then return new; end if;

  select valor_total into v_total from pedidos where id = new.pedido_id;
  select coalesce(sum(valor),0) into v_ja_recebido
    from recebimentos
    where pedido_id = new.pedido_id and not estornado
      and (tg_op = 'INSERT' or id <> new.id);

  if v_ja_recebido + new.valor > v_total then
    raise exception 'Recebimento de R$ % excede o saldo do pedido (saldo: R$ %).',
      new.valor, v_total - v_ja_recebido;
  end if;

  if new.parcela_id is not null then
    select valor into v_parc from parcelas where id = new.parcela_id;
    select coalesce(sum(valor),0) into v_parc_recebido
      from recebimentos
      where parcela_id = new.parcela_id and not estornado
        and (tg_op = 'INSERT' or id <> new.id);
    if v_parc_recebido + new.valor > v_parc then
      raise exception 'Recebimento excede o valor da parcela (saldo da parcela: R$ %).',
        v_parc - v_parc_recebido;
    end if;
  end if;
  return new;
end $$;

create trigger trg_validar_recebimento
  before insert or update on recebimentos
  for each row execute function validar_recebimento();

create table despesas (
  id uuid primary key default gen_random_uuid(),
  descricao text not null,
  categoria_id uuid not null references categorias_despesa(id),
  valor numeric(12,2) not null check (valor > 0),
  data_despesa date not null default current_date,
  data_pagamento date,
  forma_pagamento_id uuid references formas_pagamento(id),
  fornecedor text,
  comprovante_url text,
  observacoes text,
  recorrente boolean not null default false,
  recorrencia text check (recorrencia in ('semanal','mensal','anual')),
  status status_despesa not null default 'pendente',
  motivo_cancelamento text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  created_by uuid references profiles(id),
  updated_by uuid references profiles(id),
  constraint paga_tem_data check (status <> 'paga' or data_pagamento is not null)
);
create index despesas_data_idx on despesas (data_pagamento);

create table agendamentos (
  id uuid primary key default gen_random_uuid(),
  pedido_id uuid references pedidos(id),
  cliente_id uuid references clientes(id),
  tipo tipo_agendamento not null,
  data date not null,
  hora_inicio time,
  hora_fim time,
  endereco text,
  tecnico_id uuid references tecnicos(id),
  observacoes text,
  status status_agendamento not null default 'agendado',
  reagendado_de uuid references agendamentos(id),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  created_by uuid references profiles(id),
  updated_by uuid references profiles(id)
);
create index agendamentos_data_idx on agendamentos (data);
create index agendamentos_pedido_idx on agendamentos (pedido_id);

create table historico (
  id bigint generated always as identity primary key,
  tabela text not null,
  registro_id uuid not null,
  pedido_id uuid,
  acao text not null,
  usuario_id uuid,
  dados_antes jsonb,
  dados_depois jsonb,
  criado_em timestamptz not null default now()
);
create index historico_pedido_idx on historico (pedido_id, criado_em desc);
create index historico_registro_idx on historico (tabela, registro_id);

create or replace function registrar_historico() returns trigger
language plpgsql security definer set search_path = public as $$
declare
  v_row jsonb;
  v_pedido uuid;
begin
  v_row := to_jsonb(coalesce(new, old));
  if tg_table_name = 'pedidos' then
    v_pedido := (v_row->>'id')::uuid;
  else
    v_pedido := nullif(v_row->>'pedido_id','')::uuid;
  end if;

  insert into historico (tabela, registro_id, pedido_id, acao, usuario_id, dados_antes, dados_depois)
  values (
    tg_table_name, (v_row->>'id')::uuid, v_pedido, tg_op, auth.uid(),
    case when tg_op in ('UPDATE','DELETE') then to_jsonb(old) end,
    case when tg_op in ('INSERT','UPDATE') then to_jsonb(new) end
  );
  return coalesce(new, old);
end $$;

create trigger trg_historico_imutavel
  before update or delete on historico
  for each row execute function bloquear_delete();

do $$
declare t text;
begin
  foreach t in array array[
    'clientes','pedidos','parcelas','recebimentos','despesas','agendamentos'
  ] loop
    execute format('create trigger trg_%1$s_insert before insert on %1$s
                    for each row execute function set_created_by()', t);
    execute format('create trigger trg_%1$s_update before update on %1$s
                    for each row execute function set_updated_at()', t);
    execute format('create trigger trg_%1$s_hist after insert or update or delete on %1$s
                    for each row execute function registrar_historico()', t);
  end loop;

  foreach t in array array['pedidos','parcelas','recebimentos','despesas'] loop
    execute format('create trigger trg_%1$s_nodelete before delete on %1$s
                    for each row execute function bloquear_delete()', t);
  end loop;
end $$;

create or replace view v_parcelas as
select
  p.id, p.pedido_id, p.numero, p.descricao, p.valor, p.vencimento, p.cancelada,
  coalesce(r.recebido,0)                       as valor_recebido,
  p.valor - coalesce(r.recebido,0)             as saldo,
  r.ultimo_recebimento,
  case
    when p.cancelada then 'cancelada'
    when coalesce(r.recebido,0) >= p.valor then 'paga'
    when p.vencimento < current_date then 'em_atraso'
    when coalesce(r.recebido,0) > 0 then 'parcialmente_paga'
    else 'a_vencer'
  end as situacao
from parcelas p
left join lateral (
  select sum(valor) as recebido, max(data_recebimento) as ultimo_recebimento
  from recebimentos where parcela_id = p.id and not estornado
) r on true;

create or replace view v_pedidos_resumo as
select
  pe.id, pe.numero, pe.cliente_id, c.nome as cliente_nome,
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
join clientes c on c.id = pe.cliente_id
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
         'Recebimento - Pedido #' || pe.numero || ' (' || c.nome || ')' as descricao,
         'Recebimentos'::text as categoria,
         fp.nome as forma_pagamento, r.valor as valor
  from recebimentos r
  join pedidos pe on pe.id = r.pedido_id
  join clientes c on c.id = pe.cliente_id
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

create or replace function indicadores_mes(p_mes date default date_trunc('month', current_date)::date)
returns table (
  faturamento_contratado numeric,
  total_recebido numeric,
  total_a_receber numeric,
  despesas_pagas numeric,
  saldo_caixa numeric,
  pedidos_em_andamento bigint,
  pedidos_aguardando_execucao bigint,
  servicos_concluidos bigint,
  pedidos_pagamento_atrasado bigint
)
language sql stable as $$
  with periodo as (
    select date_trunc('month', p_mes)::date as ini,
           (date_trunc('month', p_mes) + interval '1 month')::date as fim
  )
  select
    coalesce((select sum(valor_total) from pedidos, periodo
              where status_operacional <> 'cancelado'
                and data_fechamento >= ini and data_fechamento < fim),0),
    coalesce((select sum(valor) from recebimentos, periodo
              where not estornado and data_recebimento >= ini and data_recebimento < fim),0),
    coalesce((select sum(saldo_pendente) from v_pedidos_resumo
              where status_operacional <> 'cancelado'),0),
    coalesce((select sum(valor) from despesas, periodo
              where status = 'paga' and data_pagamento >= ini and data_pagamento < fim),0),
    coalesce((select sum(valor) from recebimentos, periodo
              where not estornado and data_recebimento >= ini and data_recebimento < fim),0)
    - coalesce((select sum(valor) from despesas, periodo
              where status = 'paga' and data_pagamento >= ini and data_pagamento < fim),0),
    (select count(*) from pedidos where status_operacional = 'em_andamento'),
    (select count(*) from pedidos where status_operacional in
       ('fechado','aguardando_medicao','aguardando_material','aguardando_agendamento','agendado')),
    (select count(*) from pedidos, periodo where status_operacional = 'concluido'
       and updated_at >= ini and updated_at < fim),
    (select count(*) from v_pedidos_resumo where status_financeiro = 'em_atraso');
$$;

do $$
declare t text;
begin
  foreach t in array array[
    'profiles','empresa','tecnicos','tipos_servico','formas_pagamento',
    'categorias_despesa','clientes','pedidos','itens_pedido','parcelas',
    'recebimentos','despesas','agendamentos','historico'
  ] loop
    execute format('alter table %I enable row level security', t);
    execute format('create policy "autenticados_acesso_total" on %I
                    for all to authenticated using (true) with check (true)', t);
  end loop;
end $$;

alter view v_parcelas set (security_invoker = true);
alter view v_pedidos_resumo set (security_invoker = true);
alter view v_fluxo_caixa set (security_invoker = true);
