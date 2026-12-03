create table if not exists codigos_acesso (
  id uuid primary key default gen_random_uuid(),
  nome text not null,
  codigo_hash text not null,
  ativo boolean not null default true,
  ultimo_uso timestamptz,
  created_at timestamptz not null default now()
);

create table if not exists tentativas_login (
  id bigint generated always as identity primary key,
  ip_hash text not null,
  criado_em timestamptz not null default now()
);
create index if not exists tentativas_login_ip_idx on tentativas_login (ip_hash, criado_em);

create or replace function hash_codigo_acesso(p_codigo text, p_salt text) returns text
language plpgsql immutable as $$
declare
  v bytea := convert_to(p_salt || ':' || p_codigo, 'UTF8');
  v_salt bytea := convert_to(p_salt, 'UTF8');
begin
  for i in 1..20000 loop
    v := sha256(v || v_salt);
  end loop;
  return p_salt || '$' || encode(v, 'hex');
end $$;

create or replace function criar_codigo_acesso(p_nome text default 'Equipe', p_codigo text default null) returns text
language plpgsql set search_path = public as $$
declare v_codigo text := p_codigo;
begin
  if coalesce(btrim(p_nome), '') = '' then
    raise exception 'Informe um nome para o código (ex.: Equipe).';
  end if;
  if v_codigo is not null then
    if v_codigo !~ '^[0-9]{8}$' then
      raise exception 'O código precisa ter exatamente 8 números.';
    end if;
    if exists (select 1 from codigos_acesso c where c.ativo and c.codigo_hash = hash_codigo_acesso(v_codigo, split_part(c.codigo_hash, '$', 1))) then
      raise exception 'Este código já está em uso.';
    end if;
  else
    loop
      v_codigo := lpad((('x' || substr(replace(gen_random_uuid()::text, '-', ''), 1, 8))::bit(32)::bigint % 100000000)::text, 8, '0');
      exit when not exists (select 1 from codigos_acesso c where c.ativo and c.codigo_hash = hash_codigo_acesso(v_codigo, split_part(c.codigo_hash, '$', 1)));
    end loop;
  end if;
  insert into codigos_acesso (nome, codigo_hash) values (btrim(p_nome), hash_codigo_acesso(v_codigo, replace(gen_random_uuid()::text, '-', '')));
  return v_codigo;
end $$;

create or replace function verificar_codigo_acesso(p_codigo text, p_ip text) returns jsonb
language plpgsql security definer set search_path = public as $$
declare
  v_ip text := encode(sha256(convert_to(coalesce(p_ip, '?'), 'UTF8')), 'hex');
  v_linha codigos_acesso%rowtype;
begin
  delete from tentativas_login where criado_em < now() - interval '1 day';

  if (select count(*) from tentativas_login t where t.ip_hash = v_ip and t.criado_em > now() - interval '15 minutes') >= 5
     or (select count(*) from tentativas_login t where t.criado_em > now() - interval '1 hour') >= 300 then
    return jsonb_build_object('status', 'bloqueado');
  end if;

  if coalesce(p_codigo, '') ~ '^[0-9]{6,12}$' then
    select * into v_linha from codigos_acesso c where c.ativo and c.codigo_hash = hash_codigo_acesso(p_codigo, split_part(c.codigo_hash, '$', 1)) limit 1;
    if found then
      update codigos_acesso set ultimo_uso = now() where id = v_linha.id;
      delete from tentativas_login t where t.ip_hash = v_ip;
      return jsonb_build_object('status', 'ok', 'id', v_linha.id, 'nome', v_linha.nome);
    end if;
  end if;

  insert into tentativas_login (ip_hash) values (v_ip);
  return jsonb_build_object('status', 'invalido');
end $$;

do $$
declare t text; p text;
begin
  for t in select tablename from pg_tables where schemaname = 'public' loop
    execute format('alter table public.%I enable row level security', t);
    for p in select policyname from pg_policies where schemaname = 'public' and tablename = t loop
      execute format('drop policy if exists %I on public.%I', p, t);
    end loop;
  end loop;
end $$;

revoke all on all tables    in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;
revoke execute on all functions in schema public from public, anon, authenticated;

alter default privileges in schema public revoke all on tables    from anon, authenticated;
alter default privileges in schema public revoke all on sequences from anon, authenticated;
alter default privileges in schema public revoke execute on functions from public, anon, authenticated;

grant usage on schema public to service_role;
grant all on all tables    in schema public to service_role;
grant all on all sequences in schema public to service_role;
grant execute on all functions in schema public to service_role;
alter default privileges in schema public grant all on tables    to service_role;
alter default privileges in schema public grant all on sequences to service_role;
alter default privileges in schema public grant execute on functions to service_role;
