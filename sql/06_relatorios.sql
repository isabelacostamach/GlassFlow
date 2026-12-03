create or replace function relatorio_geral(p_ini date, p_fim date, p_meses int default 12)
returns jsonb
language sql stable as $$
select jsonb_build_object(

  'contratado', coalesce((select sum(valor_total) from pedidos
      where status_operacional <> 'cancelado' and data_fechamento >= p_ini and data_fechamento < p_fim), 0),
  'descontos', coalesce((select sum(desconto) from pedidos
      where status_operacional <> 'cancelado' and data_fechamento >= p_ini and data_fechamento < p_fim), 0),
  'pedidos', (select count(*) from pedidos
      where status_operacional <> 'cancelado' and data_fechamento >= p_ini and data_fechamento < p_fim),
  'recebido', coalesce((select sum(valor) from recebimentos
      where not estornado and data_recebimento >= p_ini and data_recebimento < p_fim), 0),
  'despesas_pagas', coalesce((select sum(valor) from despesas
      where status = 'paga' and data_pagamento >= p_ini and data_pagamento < p_fim), 0),
  'estornos', jsonb_build_object(
      'qtd', (select count(*) from recebimentos where estornado and estornado_em >= p_ini and estornado_em < p_fim),
      'valor', coalesce((select sum(valor) from recebimentos where estornado and estornado_em >= p_ini and estornado_em < p_fim), 0)),

  'vencido', jsonb_build_object(
      'valor', coalesce((select sum(saldo) from v_contas_receber where situacao = 'em_atraso'), 0),
      'clientes', (select count(distinct cliente_nome) from v_contas_receber where situacao = 'em_atraso'),
      'maior', (select jsonb_build_object('cliente', cliente_nome, 'valor', v)
                from (select cliente_nome, sum(saldo) v from v_contas_receber where situacao = 'em_atraso'
                      group by cliente_nome order by v desc limit 1) x)),
  'devedores', coalesce((select jsonb_agg(jsonb_build_object('cliente', cliente_nome, 'valor', v, 'parcelas', n, 'dias', d) order by v desc)
      from (select cliente_nome, sum(saldo) v, count(*) n, max(current_date - vencimento) d
            from v_contas_receber where situacao = 'em_atraso'
            group by cliente_nome order by v desc limit 10) x), '[]'::jsonb),
  'aging', coalesce((select jsonb_agg(jsonb_build_object('faixa', (array['A vencer','1 a 30 dias','31 a 60 dias','61 a 90 dias','Mais de 90 dias'])[ordem],
                                                        'qtd', n, 'valor', v) order by ordem)
      from (select ordem, count(*) n, sum(saldo) v
            from (select saldo, case when vencimento >= current_date then 1
                                     when current_date - vencimento <= 30 then 2
                                     when current_date - vencimento <= 60 then 3
                                     when current_date - vencimento <= 90 then 4 else 5 end as ordem
                  from v_contas_receber where saldo > 0) t
            group by ordem) g), '[]'::jsonb),
  'concluidos_pendentes', (select jsonb_build_object('qtd', count(*), 'valor', coalesce(sum(saldo_pendente), 0),
        'lista', coalesce(jsonb_agg(jsonb_build_object('id', id, 'numero', numero, 'cliente', cliente_nome, 'saldo', saldo_pendente) order by saldo_pendente desc), '[]'::jsonb))
      from v_pedidos_resumo where status_operacional = 'concluido' and saldo_pendente > 0.005),
  'sem_recebimento', (select jsonb_build_object('qtd', count(*), 'valor', coalesce(sum(valor_total), 0),
        'lista', coalesce(jsonb_agg(jsonb_build_object('numero', numero, 'cliente', cliente_nome, 'valor', valor_total, 'status', status_operacional) order by valor_total desc), '[]'::jsonb))
      from v_pedidos_resumo
      where status_operacional in ('aguardando_material', 'aguardando_agendamento', 'agendado', 'em_andamento') and valor_recebido = 0),
  'prazo_medio_dias', (select round(avg(u.ultima - u.data_fechamento)::numeric, 0)
      from (select pe.data_fechamento,
                   (select max(r.data_recebimento) from recebimentos r where r.pedido_id = pe.id and not r.estornado) as ultima
            from v_pedidos_resumo vr join pedidos pe on pe.id = vr.id
            where vr.status_financeiro = 'pago') u
      where u.ultima is not null),

  'despesas_categoria', coalesce((select jsonb_agg(jsonb_build_object('categoria', c.nome, 'total', t.v, 'anterior', t.a) order by t.v desc)
      from (select categoria_id,
                   sum(valor) filter (where data_pagamento >= p_ini and data_pagamento < p_fim) as v,
                   coalesce(sum(valor) filter (where data_pagamento >= p_ini - (p_fim - p_ini) and data_pagamento < p_ini), 0) as a
            from despesas
            where status = 'paga' and data_pagamento >= p_ini - (p_fim - p_ini) and data_pagamento < p_fim
            group by categoria_id) t
      join categorias_despesa c on c.id = t.categoria_id
      where t.v is not null), '[]'::jsonb),
  'despesas_vencidas', (select jsonb_build_object('qtd', count(*), 'valor', coalesce(sum(valor), 0))
      from despesas where status = 'pendente' and data_despesa < current_date),
  'projecao', jsonb_build_object(
      'a_receber_30d', coalesce((select sum(saldo) from v_contas_receber
          where saldo > 0 and vencimento >= current_date and vencimento <= current_date + 30), 0),
      'a_pagar_30d', coalesce((select sum(valor) from despesas where status = 'pendente' and data_despesa <= current_date + 30), 0),
      'saldo_caixa', coalesce((select sum(valor) from recebimentos where not estornado), 0)
                   - coalesce((select sum(valor) from despesas where status = 'paga'), 0)),

  'servicos', coalesce((select jsonb_agg(jsonb_build_object('tipo', coalesce(tipo_servico, 'Sem tipo'), 'pedidos', n, 'contratado', v, 'ticket', v / n) order by v desc)
      from (select tipo_servico, count(*) n, sum(valor_total) v from v_pedidos_resumo
            where status_operacional <> 'cancelado' and data_fechamento >= p_ini and data_fechamento < p_fim
            group by tipo_servico) t), '[]'::jsonb),
  'clientes', coalesce((select jsonb_agg(jsonb_build_object('cliente', cliente_nome, 'pedidos', n, 'contratado', v, 'recebido', r, 'saldo', s) order by v desc)
      from (select cliente_nome, count(*) n, sum(valor_total) v, sum(valor_recebido) r, sum(saldo_pendente) s
            from v_pedidos_resumo
            where status_operacional <> 'cancelado' and data_fechamento >= p_ini and data_fechamento < p_fim
            group by cliente_nome order by v desc limit 10) t), '[]'::jsonb),
  'status', coalesce((select jsonb_object_agg(status_operacional, n)
      from (select status_operacional, count(*) n from pedidos group by status_operacional) t), '{}'::jsonb),
  'servicos_atrasados', (select count(*) from pedidos
      where status_operacional not in ('concluido', 'cancelado') and data_prevista < current_date),

  'mensal', (select jsonb_agg(jsonb_build_object(
        'mes', m::date,
        'contratado', coalesce((select sum(valor_total) from pedidos where status_operacional <> 'cancelado' and date_trunc('month', data_fechamento) = m), 0),
        'descontos', coalesce((select sum(desconto) from pedidos where status_operacional <> 'cancelado' and date_trunc('month', data_fechamento) = m), 0),
        'recebido', coalesce((select sum(valor) from recebimentos where not estornado and date_trunc('month', data_recebimento) = m), 0),
        'despesas', coalesce((select sum(valor) from despesas where status = 'paga' and date_trunc('month', data_pagamento) = m), 0)) order by m)
      from generate_series(date_trunc('month', p_fim - 1) - ((p_meses - 1) * interval '1 month'),
                           date_trunc('month', p_fim - 1), interval '1 month') m)
);
$$;
