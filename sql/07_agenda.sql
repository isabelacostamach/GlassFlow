alter table agendamentos add column if not exists cliente_nome text;
alter table agendamentos add column if not exists titulo text;

create index if not exists agendamentos_status_idx on agendamentos (status);

notify pgrst, 'reload schema';
