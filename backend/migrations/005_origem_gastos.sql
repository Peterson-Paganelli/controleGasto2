alter table public.tabela_gastos
add column origem text not null default 'manual',
add constraint ck_tabela_gastos_origem
	check (origem in ('manual', 'importado'));


--Testes

BEGIN;

CALL public.p_criacaodeconta(
    'Usuário de teste',
    '12345678909',
    '11900000000',
    'sprint3-teste@example.com',
    'SenhaTemporaria123'
);

INSERT INTO public.tabela_gastos
    (id_dadospessoal, valor, data_tabela, descricao)
SELECT id_dadopessoal, 50.00, DATE '2026-11-12', 'Gasto manual de teste'
FROM public.dados_pessoal
WHERE email = 'sprint3-teste@example.com';

SELECT g.id_gastos, g.id_dadospessoal, g.data_tabela, g.valor, g.origem
FROM public.tabela_gastos AS g
JOIN public.dados_pessoal AS u
    ON u.id_dadopessoal = g.id_dadospessoal
WHERE u.email = 'sprint3-teste@example.com'
  AND g.data_tabela = DATE '2026-11-12'
  AND g.valor = 50.00
  AND g.origem = 'manual'
  AND g.recorrencia_id IS NULL;

ROLLBACK;