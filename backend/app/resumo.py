import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import usuario_autenticado
from app.gastos import _banco
from app.schemas import UsuarioSaida

router = APIRouter(tags=["financeiro"], dependencies=[Depends(usuario_autenticado)])
MES = re.compile(r"[1-9]\d{3}-(?:0[1-9]|1[0-2])")


def mes_informado(mes: str) -> date:
    if not MES.fullmatch(mes) or mes.startswith("9999-"):
        raise HTTPException(422, detail=[{
            "campo": "mes", "mensagem": "Informe um mês válido no formato AAAA-MM.",
        }])
    return date.fromisoformat(f"{mes}-01")


@router.get("/resumo")
def consultar_resumo(
    mes: str = Query(min_length=7, max_length=7),
    usuario: UsuarioSaida = Depends(usuario_autenticado),
) -> dict:
    referencia = mes_informado(mes)
    parametros = {"mes": referencia, "usuario": usuario.id}
    with _banco() as conexao:
        historico = conexao.execute(
            """
            WITH meses AS (
                SELECT mes::date
                FROM generate_series(%(mes)s::timestamp - interval '11 months',
                                     %(mes)s::timestamp, interval '1 month') AS mes
            ), receitas AS (
                SELECT date_trunc('month', data::timestamp)::date AS mes, sum(valor) AS total
                FROM public.entradas
                WHERE usuario_id = %(usuario)s AND data >= (SELECT min(mes) FROM meses)
                    AND data < %(mes)s + interval '1 month'
                GROUP BY 1
            ), gastos_por_categoria AS (
                SELECT date_trunc('month', data_tabela::timestamp)::date AS mes,
                       CASE WHEN data_tabela >= %(mes)s THEN categoria END AS categoria,
                       sum(valor) AS total
                FROM public.tabela_gastos
                WHERE id_dadospessoal = %(usuario)s AND data_tabela >= (SELECT min(mes) FROM meses)
                    AND data_tabela < %(mes)s + interval '1 month'
                GROUP BY 1, 2
            ), despesas AS (
                SELECT mes, sum(total) AS total FROM gastos_por_categoria GROUP BY mes
            )
            SELECT to_char(mes, 'YYYY-MM'), coalesce(receitas.total, 0), coalesce(despesas.total, 0),
                CASE WHEN mes = %(mes)s THEN (
                    SELECT jsonb_agg(jsonb_build_object('categoria', categoria, 'total', total::text)
                                     ORDER BY total DESC, categoria)
                    FROM gastos_por_categoria WHERE mes = %(mes)s
                ) END
            FROM meses LEFT JOIN receitas USING (mes) LEFT JOIN despesas USING (mes) ORDER BY mes
            """,
            parametros,
        ).fetchall()

    _, entradas, gastos, categorias = historico[-1]
    return {
        "mes": mes,
        "entradas": f"{entradas:.2f}",
        "gastos": f"{gastos:.2f}",
        "saldo": f"{entradas - gastos:.2f}",
        "categorias": categorias or [],
        "historico": [{"mes": periodo, "entradas": f"{entrada:.2f}", "gastos": f"{gasto:.2f}"}
                      for periodo, entrada, gasto, _ in historico],
    }
