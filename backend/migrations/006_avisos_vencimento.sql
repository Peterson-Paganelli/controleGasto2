
alter table public.tabela_gastos
    add constraint uq_tabela_gastos_id_usuario
        unique (id_gastos, id_dadospessoal);

create table public.avisos_vencimento (
    id serial primary key,
    usuario_id integer not null,
    gasto_id integer not null,
    vencimento date not null,
    programado_para timestamptz not null,
    processado_em timestamptz,
    constraint fk_avisos_vencimento_gasto_usuario
        foreign key (gasto_id, usuario_id)
        references public.tabela_gastos (id_gastos, id_dadospessoal)
        on delete cascade,
    constraint uq_avisos_vencimento_agendamento
        unique (gasto_id, usuario_id, vencimento, programado_para)
);

create index avisos_vencimento_pendentes_idx
    on public.avisos_vencimento (programado_para, id)
    where processado_em is null;

