alter table empresa add column if not exists validade_dias int not null default 15;
alter table empresa add column if not exists condicoes text;
update empresa set nome = 'VIDRAÇARIA HORIZONTE', cnpj = '12.345.678/0001-90', telefone = '(11) 91234-5678'
where id = 1 and nome = 'Minha Vidraçaria';

create table if not exists calc_tipos (
  id text primary key,
  nome text not null,
  preco_m2 numeric(10,2) not null check (preco_m2 >= 0),
  altura_padrao numeric(5,2),
  altura_max numeric(5,2),
  minimo_final numeric(10,2),
  permite_bisote boolean not null default false,
  permite_cor boolean not null default true,
  ordem int not null default 0,
  ativo boolean not null default true,
  created_at timestamptz not null default now()
);
insert into calc_tipos (id, nome, preco_m2, altura_padrao, altura_max, minimo_final, permite_bisote, permite_cor, ordem) values
  ('box',        'Box de banheiro',                            700,  1.90, 1.90, null, false, true,  1),
  ('engenharia', 'Engenharia (janela, porta, box até o teto)', 1040,  null, null, 700,  false, true,  2),
  ('sacada',     'Sacada',                                     2200, null, null, 4000, false, true,  3),
  ('espelho',    'Espelho',                                    700,  null, null, null, true,  false, 4)
on conflict (id) do nothing;

update calc_tipos set minimo_final = 700 where id = 'engenharia' and minimo_final is null;

create table if not exists calc_cores (
  id text primary key,
  nome text not null,
  adicional_pct numeric(5,2) not null default 0,
  ordem int not null default 0,
  ativo boolean not null default true
);
insert into calc_cores (id, nome, adicional_pct, ordem) values
  ('incolor', 'Incolor', 0, 1), ('fume', 'Fumê', 25, 2), ('verde', 'Verde', 25, 3)
on conflict (id) do nothing;

create table if not exists calc_config (
  id int primary key default 1 check (id = 1),
  bisote_pct numeric(5,2) not null default 25,
  acrescimos jsonb not null default '[10, 15]',
  acrescimo_padrao numeric(5,2) not null default 10
);
insert into calc_config (id) values (1) on conflict (id) do nothing;

grant usage on schema public to anon, authenticated, service_role;
grant all on all tables in schema public to anon, authenticated, service_role;
grant all on all sequences in schema public to anon, authenticated, service_role;
grant execute on all functions in schema public to anon, authenticated, service_role;
alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
alter default privileges in schema public grant all on sequences to anon, authenticated, service_role;
alter default privileges in schema public grant execute on functions to anon, authenticated, service_role;

do $$
declare t text;
begin
  for t in select tablename from pg_tables where schemaname = 'public' loop
    execute format('alter table public.%I enable row level security', t);
    execute format('drop policy if exists "acesso_total" on public.%I', t);
    execute format('create policy "acesso_total" on public.%I for all to anon, authenticated using (true) with check (true)', t);
  end loop;
end $$;
