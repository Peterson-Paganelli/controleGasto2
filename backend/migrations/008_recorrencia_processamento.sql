ALTER TABLE public.recorrencias
    ADD COLUMN descricao text NOT NULL DEFAULT 'Despesa recorrente'
        CHECK (btrim(descricao) <> ''),
    ADD CONSTRAINT uq_recorrencia_usuario UNIQUE (id_recorrencias, usuario_id);

ALTER TABLE public.tabela_gastos
    DROP CONSTRAINT fk_gastos_recorrencia,
    ADD CONSTRAINT fk_gastos_recorrencia
        FOREIGN KEY (recorrencia_id, id_dadospessoal)
        REFERENCES public.recorrencias (id_recorrencias, usuario_id),
    DROP CONSTRAINT ck_tabela_gastos_origem,
    ADD CONSTRAINT ck_tabela_gastos_origem
        CHECK (origem IN ('manual', 'importado', 'recorrente'));

UPDATE public.tabela_gastos SET origem = 'recorrente' WHERE recorrencia_id IS NOT NULL;

CREATE TABLE public.recorrencia_ciclos (
    recorrencia_id integer NOT NULL REFERENCES public.recorrencias (id_recorrencias) ON DELETE CASCADE,
    mes_referencia date NOT NULL CHECK (EXTRACT(DAY FROM mes_referencia) = 1),
    PRIMARY KEY (recorrencia_id, mes_referencia)
);

INSERT INTO public.recorrencia_ciclos (recorrencia_id, mes_referencia)
SELECT recorrencia_id, mes_referencia
FROM public.tabela_gastos
WHERE recorrencia_id IS NOT NULL;

CREATE INDEX recorrencias_usuario_idx ON public.recorrencias (usuario_id, id_recorrencias);
