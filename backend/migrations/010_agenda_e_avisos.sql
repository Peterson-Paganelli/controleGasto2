CREATE FUNCTION public.vencimento_recorrencia(mes date, primeiro_vencimento date)
RETURNS date
LANGUAGE sql IMMUTABLE STRICT
RETURN LEAST(
    mes + (EXTRACT(DAY FROM primeiro_vencimento)::integer - 1),
    (mes + interval '1 month')::date - 1
);

CREATE INDEX gastos_usuario_vencimento_idx
    ON public.tabela_gastos (id_dadospessoal, vencimento, id_gastos)
    WHERE vencimento IS NOT NULL;

WITH duplicados AS (
    SELECT id, row_number() OVER (
        PARTITION BY gasto_id, usuario_id, vencimento
        ORDER BY (processado_em IS NOT NULL) DESC, id DESC
    ) AS posicao
    FROM public.avisos_vencimento
)
DELETE FROM public.avisos_vencimento a
USING duplicados d WHERE a.id = d.id AND d.posicao > 1;

ALTER TABLE public.avisos_vencimento
    DROP CONSTRAINT uq_avisos_vencimento_agendamento,
    ADD CONSTRAINT uq_avisos_vencimento_gasto_data UNIQUE (gasto_id, usuario_id, vencimento);

CREATE INDEX avisos_usuario_vencimento_idx
    ON public.avisos_vencimento (usuario_id, vencimento, id)
    WHERE processado_em IS NOT NULL;
