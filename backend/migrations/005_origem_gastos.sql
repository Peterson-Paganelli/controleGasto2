alter table public.tabela_gastos
add column origem text not null default 'manual',
add constraint ck_tabela_gastos_origem
	check (origem in ('manual', 'importado'));


