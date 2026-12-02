from datetime import datetime

from fastapi import APIRouter, Depends, Query
from psycopg import Connection
from pydantic import BaseModel, Field

from app.auth import usuario_autenticado
from app.gastos import _banco
from app.resumo import mes_informado
from app.schemas import UsuarioSaida

router = APIRouter(tags=["vencimentos"], dependencies=[Depends(usuario_autenticado)])


class PreferenciaAvisos(BaseModel):
    antecedencia_dias: int = Field(strict=True, ge=3)


@router.get("/agenda")
def consultar_agenda(mes: str = Query(min_length=7, max_length=7),
                     usuario: UsuarioSaida = Depends(usuario_autenticado)) -> list[dict]:
    referencia = mes_informado(mes)
    with _banco() as conexao:
        linhas = conexao.execute(
            """
            SELECT id_gastos, recorrencia_id, descricao, categoria, valor, vencimento, origem
            FROM public.tabela_gastos
            WHERE id_dadospessoal = %(usuario)s AND vencimento >= %(mes)s
                AND vencimento < %(mes)s + interval '1 month'
            UNION ALL
            SELECT NULL, r.id_recorrencias, r.descricao, r.categoria, r.valor,
                   public.vencimento_recorrencia(%(mes)s, r.primeiro_vencimento), 'recorrente'
            FROM public.recorrencias AS r
            WHERE r.usuario_id = %(usuario)s
                AND r.primeiro_vencimento < %(mes)s + interval '1 month'
                AND NOT EXISTS (
                    SELECT 1 FROM public.recorrencia_ciclos AS c
                    WHERE c.recorrencia_id = r.id_recorrencias AND c.mes_referencia = %(mes)s
                )
            ORDER BY vencimento, descricao, id_gastos, recorrencia_id
            """,
            {"usuario": usuario.id, "mes": referencia},
        ).fetchall()
    return [
        {"id": id, "recorrencia_id": recorrencia, "descricao": descricao, "categoria": categoria,
         "valor": f"{valor:.2f}", "vencimento": vencimento, "origem": origem}
        for id, recorrencia, descricao, categoria, valor, vencimento, origem in linhas
    ]


@router.get("/preferencias/avisos", response_model=PreferenciaAvisos)
def consultar_preferencia(usuario: UsuarioSaida = Depends(usuario_autenticado)) -> PreferenciaAvisos:
    with _banco() as conexao:
        dias = conexao.execute(
            "SELECT antecedencia_aviso_dias FROM public.dados_pessoal WHERE id_dadopessoal = %s",
            (usuario.id,),
        ).fetchone()[0]
    return PreferenciaAvisos(antecedencia_dias=int(dias))


@router.put("/preferencias/avisos", response_model=PreferenciaAvisos)
def alterar_preferencia(dados: PreferenciaAvisos, usuario: UsuarioSaida = Depends(usuario_autenticado)) -> PreferenciaAvisos:
    with _banco() as conexao:
        conexao.execute(
            "UPDATE public.dados_pessoal SET antecedencia_aviso_dias = %s WHERE id_dadopessoal = %s",
            (dados.antecedencia_dias, usuario.id),
        )
    return dados


def processar_avisos(conexao: Connection, agora: datetime | None = None) -> int:
    parametros = {"agora": agora}
    conexao.execute(
        """
        DELETE FROM public.avisos_vencimento AS aviso
        USING public.tabela_gastos AS gasto
        WHERE aviso.gasto_id = gasto.id_gastos AND aviso.usuario_id = gasto.id_dadospessoal
            AND aviso.processado_em IS NULL AND aviso.vencimento IS DISTINCT FROM gasto.vencimento
        """
    )
    conexao.execute(
        """
        WITH candidatos AS (
            SELECT g.id_gastos, g.id_dadospessoal, g.vencimento,
                ((g.vencimento - LEAST(u.antecedencia_aviso_dias,
                    g.vencimento - DATE '0001-01-01')::integer)::timestamp
                    AT TIME ZONE 'America/Sao_Paulo') AS programado
            FROM public.tabela_gastos AS g
            JOIN public.dados_pessoal AS u ON u.id_dadopessoal = g.id_dadospessoal
            WHERE g.vencimento >= (COALESCE(%(agora)s::timestamptz, CURRENT_TIMESTAMP)
                                    AT TIME ZONE 'America/Sao_Paulo')::date
        )
        INSERT INTO public.avisos_vencimento (gasto_id, usuario_id, vencimento, programado_para)
        SELECT c.id_gastos, c.id_dadospessoal, c.vencimento, c.programado
        FROM candidatos AS c
        LEFT JOIN public.avisos_vencimento AS aviso
            ON aviso.gasto_id = c.id_gastos AND aviso.usuario_id = c.id_dadospessoal
            AND aviso.vencimento = c.vencimento
        WHERE aviso.id IS NULL OR (aviso.processado_em IS NULL AND aviso.programado_para <> c.programado)
        ORDER BY c.id_gastos
        ON CONFLICT (gasto_id, usuario_id, vencimento)
        DO UPDATE SET programado_para = EXCLUDED.programado_para
        WHERE avisos_vencimento.processado_em IS NULL
        """,
        parametros,
    )
    return conexao.execute(
        """
        UPDATE public.avisos_vencimento AS aviso
        SET processado_em = COALESCE(%(agora)s::timestamptz, CURRENT_TIMESTAMP)
        FROM public.tabela_gastos AS gasto
        WHERE aviso.gasto_id = gasto.id_gastos AND aviso.usuario_id = gasto.id_dadospessoal
            AND aviso.vencimento = gasto.vencimento
            AND aviso.processado_em IS NULL
            AND aviso.programado_para <= COALESCE(%(agora)s::timestamptz, CURRENT_TIMESTAMP)
            AND aviso.vencimento >= (COALESCE(%(agora)s::timestamptz, CURRENT_TIMESTAMP)
                                     AT TIME ZONE 'America/Sao_Paulo')::date
        """,
        parametros,
    ).rowcount


@router.get("/avisos")
def listar_avisos(usuario: UsuarioSaida = Depends(usuario_autenticado)) -> list[dict]:
    with _banco() as conexao:
        linhas = conexao.execute(
            """
            SELECT aviso.id, aviso.vencimento, gasto.descricao, gasto.valor
            FROM public.avisos_vencimento AS aviso
            JOIN public.tabela_gastos AS gasto ON gasto.id_gastos = aviso.gasto_id
                AND gasto.id_dadospessoal = aviso.usuario_id AND gasto.vencimento = aviso.vencimento
            WHERE aviso.usuario_id = %s AND aviso.processado_em IS NOT NULL
                AND aviso.vencimento >= (CURRENT_TIMESTAMP AT TIME ZONE 'America/Sao_Paulo')::date
            ORDER BY aviso.vencimento, aviso.id
            """,
            (usuario.id,),
        ).fetchall()
    return [{"id": id, "vencimento": vencimento, "descricao": descricao, "valor": f"{valor:.2f}"}
            for id, vencimento, descricao, valor in linhas]
