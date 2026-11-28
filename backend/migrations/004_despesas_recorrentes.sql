create table recorrencias(
	id_recorrencias serial primary key not null,
	valor numeric(14, 2) not null check(0 < valor),
	categoria varchar(100) NOT NULL CHECK (btrim(categoria) <> ''),
	primeiro_vencimento date not null,
	usuario_id int not null,
	
	foreign key (usuario_id) references dados_pessoal(id_dadopessoal)
);

alter table public.tabela_gastos
    add mes_referencia date,
    add recorrencia_id integer,
    add constraint fk_gastos_recorrencia
        foreign key (recorrencia_id) references public.recorrencias (id_recorrencias),
    add constraint ck_gastos_recorrencia_mes
        check (
            recorrencia_id is null
            or (
                mes_referencia is not null
                and extract(day from mes_referencia) = 1
            )
        ),
    add constraint uq_gastos_recorrencia_mes
        unique (recorrencia_id, mes_referencia);


