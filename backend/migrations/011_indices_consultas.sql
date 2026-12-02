CREATE INDEX entradas_usuario_ordem_idx ON public.entradas (usuario_id, data DESC, id DESC);

CREATE INDEX gastos_vencimentos_ativos_idx ON public.tabela_gastos (vencimento, id_gastos)
    WHERE vencimento IS NOT NULL;
