-- Prepara um PostgreSQL comum (local ou Docker) para receber os scripts 01 a 09.
-- Os scripts foram escritos para o Supabase e esperam algumas peças que ele já traz:
-- os papéis anon/authenticated/service_role, o esquema auth (com auth.users e auth.uid())
-- Aqui criamos o mesmo mínimo, para os scripts rodarem sem nenhuma alteração.

do $$
declare r text;
begin
  foreach r in array array['anon', 'authenticated', 'service_role'] loop
    if not exists (select 1 from pg_roles where rolname = r) then
      execute format('create role %I nologin', r);
    end if;
  end loop;
end $$;

create schema if not exists auth;

create table if not exists auth.users (
  id uuid primary key default gen_random_uuid(),
  email text,
  raw_user_meta_data jsonb
);

-- Não há login por e-mail neste projeto: o app entra por código de acesso (script 09).
create or replace function auth.uid() returns uuid
language sql stable as $$ select null::uuid $$;
