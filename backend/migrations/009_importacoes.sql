ALTER TABLE public.tabela_gastos ADD COLUMN importacao_chave bytea;

CREATE UNIQUE INDEX gastos_importacao_idx
    ON public.tabela_gastos (id_dadospessoal, importacao_chave)
    WHERE importacao_chave IS NOT NULL;

CREATE INDEX gastos_manual_data_valor_idx
    ON public.tabela_gastos (id_dadospessoal, data_tabela, valor)
    WHERE origem = 'manual';

CREATE INDEX gastos_usuario_ordem_idx
    ON public.tabela_gastos (id_dadospessoal, data_tabela DESC, id_gastos DESC);
