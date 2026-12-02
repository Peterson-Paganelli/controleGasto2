from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from psycopg import Connection
from pydantic import BaseModel, Field, field_serializer, field_validator

from app.auth import usuario_autenticado
from app.gastos import _banco
from app.schemas import GastoEntrada, UsuarioSaida

router = APIRouter(
    prefix="/recorrencias", tags=["recorrências"], dependencies=[Depends(usuario_autenticado)]
)


class RecorrenciaEntrada(BaseModel):
    descricao: str = "Despesa recorrente"
    valor: Decimal
    categoria: str = Field(min_length=1, max_length=100)
    primeiro_vencimento: date

    @field_validator("valor")
    @classmethod
    def validar_valor(cls, valor: Decimal) -> Decimal:
        return GastoEntrada.validar_valor(valor)

    @field_validator("categoria", "descricao")
    @classmethod
    def validar_texto(cls, valor: str) -> str:
        return GastoEntrada.validar_descricao(valor)


class RecorrenciaSaida(RecorrenciaEntrada):
    id: int

    @field_serializer("valor")
    def serializar_valor(self, valor: Decimal) -> str:
        return f"{valor:.2f}"


def gerar_lancamentos(conexao: Connection, ate: date | None = None, recorrencia_id: int | None = None) -> int:
    """Registra cada ciclo uma vez, inclusive quando o usuário exclui seu lançamento."""
    return conexao.execute(
        """
        WITH ciclos AS (
            SELECT r.id_recorrencias AS recorrencia_id, r.usuario_id, r.valor,
                   r.descricao, r.categoria, mes::date AS mes_referencia,
                   public.vencimento_recorrencia(mes::date, r.primeiro_vencimento) AS vencimento
            FROM public.recorrencias AS r
            JOIN public.dados_pessoal AS u ON u.id_dadopessoal = r.usuario_id
            CROSS JOIN LATERAL (
                SELECT (CURRENT_TIMESTAMP AT TIME ZONE 'America/Sao_Paulo')::date AS hoje
            ) AS calendario
            CROSS JOIN LATERAL generate_series(
                date_trunc('month', r.primeiro_vencimento::timestamp),
                date_trunc('month', COALESCE(
                    %s::date, hoje + LEAST(u.antecedencia_aviso_dias, DATE '9999-12-31' - hoje)::integer
                )::timestamp),
                interval '1 month'
            ) AS mes
            WHERE (%s::integer IS NULL OR r.id_recorrencias = %s)
                AND NOT EXISTS (
                    SELECT 1 FROM public.recorrencia_ciclos AS c
                    WHERE c.recorrencia_id = r.id_recorrencias AND c.mes_referencia = mes::date
                )
        ), novos AS (
            INSERT INTO public.recorrencia_ciclos (recorrencia_id, mes_referencia)
            SELECT recorrencia_id, mes_referencia FROM ciclos
            ORDER BY recorrencia_id, mes_referencia
            ON CONFLICT DO NOTHING
            RETURNING recorrencia_id, mes_referencia
        )
        INSERT INTO public.tabela_gastos
            (id_dadospessoal, valor, data_tabela, descricao, categoria, vencimento,
             origem, recorrencia_id, mes_referencia)
        SELECT usuario_id, valor, vencimento, descricao, categoria, vencimento,
               'recorrente', recorrencia_id, mes_referencia
        FROM novos JOIN ciclos USING (recorrencia_id, mes_referencia)
        """,
        (ate, recorrencia_id, recorrencia_id),
    ).rowcount


@router.get("", response_model=list[RecorrenciaSaida])
def listar(usuario: UsuarioSaida = Depends(usuario_autenticado)) -> list[RecorrenciaSaida]:
    with _banco() as conexao:
        linhas = conexao.execute(
            """SELECT id_recorrencias, descricao, valor, categoria, primeiro_vencimento
               FROM public.recorrencias WHERE usuario_id = %s ORDER BY id_recorrencias DESC""",
            (usuario.id,),
        ).fetchall()
    return [
        RecorrenciaSaida(id=id, descricao=descricao, valor=valor, categoria=categoria, primeiro_vencimento=vencimento)
        for id, descricao, valor, categoria, vencimento in linhas
    ]


@router.post("", status_code=201, response_model=RecorrenciaSaida)
def criar(dados: RecorrenciaEntrada, usuario: UsuarioSaida = Depends(usuario_autenticado)) -> RecorrenciaSaida:
    with _banco() as conexao:
        id, ate = conexao.execute(
            """INSERT INTO public.recorrencias
                   (usuario_id, descricao, valor, categoria, primeiro_vencimento)
               VALUES (%s, %s, %s, %s, %s)
               RETURNING id_recorrencias, GREATEST(
                   primeiro_vencimento, (CURRENT_TIMESTAMP AT TIME ZONE 'America/Sao_Paulo')::date
               )""",
            (usuario.id, dados.descricao, dados.valor, dados.categoria, dados.primeiro_vencimento),
        ).fetchone()
        gerar_lancamentos(conexao, ate, id)
    return RecorrenciaSaida(id=id, **dados.model_dump())
