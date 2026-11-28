alter table public.dados_pessoal
    add column antecedencia_aviso_dias numeric not null default 3,
    add constraint ck_dados_pessoal_antecedencia_aviso_dias
        check (
            antecedencia_aviso_dias >= 3
            and antecedencia_aviso_dias < 'Infinity'::numeric
            and antecedencia_aviso_dias = trunc(antecedencia_aviso_dias)
        );
