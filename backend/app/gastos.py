"""Gastos do usuário autenticado (S1-06).

Recurso usado nesta sprint para provar o isolamento de dados por usuário:
- o dono do registro vem sempre do token (usuario_autenticado), nunca do corpo
  nem da URL;
- toda consulta SQL filtra por id_dadospessoal = dono, então registros de outro
  usuário não são listados, vistos, alterados nem excluídos;
- registro de outro usuário e registro inexistente respondem igual (404), sem
  revelar que o registro existe;
- o router inteiro exige autenticação (401 sem token válido).
"""

from contextlib import contextmanager

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Path, Query

from app.auth import usuario_autenticado
from app.database import conexao_operacao as connect
from app.schemas import GastoEntrada, GastoSaida, UsuarioSaida
from app.vinculos import validar_vinculos

# A dependência no router garante a autenticação mesmo em rotas futuras.
router = APIRouter(
    prefix="/gastos", tags=["gastos"], dependencies=[Depends(usuario_autenticado)]
)

COLUNAS = "id_gastos, valor, data_tabela, descricao, categoria, vencimento, conta_id, cartao_id, origem, recorrencia_id"
ID_GASTO = Path(ge=1, le=2_147_483_647)


@contextmanager
def _banco():
    try:
        with connect() as conexao:
            yield conexao
    except psycopg.OperationalError as error:
        raise HTTPException(status_code=503, detail="Banco indisponível") from error


def bloquear_alteracoes(conexao: psycopg.Connection, usuario_id: int) -> None:
    # Serializa a deduplicação da importação com alterações nos gastos do mesmo usuário.
    conexao.execute("SELECT pg_advisory_xact_lock(20261201, %s)", (usuario_id,))


def _saida(linha: tuple) -> GastoSaida:
    return GastoSaida(id=linha[0], valor=linha[1], data=linha[2], descricao=linha[3],
                     categoria=linha[4], vencimento=linha[5], conta_id=linha[6], cartao_id=linha[7],
                     origem=linha[8], recorrencia_id=linha[9])


def _nao_encontrado() -> HTTPException:
    return HTTPException(status_code=404, detail="Gasto não encontrado.")


@router.get("", response_model=list[GastoSaida])
def listar(
    usuario: UsuarioSaida = Depends(usuario_autenticado),
    limite: int | None = Query(default=None, ge=1, le=100),
    deslocamento: int = Query(default=0, ge=0, le=2_147_483_647),
) -> list[GastoSaida]:
    with _banco() as conexao:
        linhas = conexao.execute(
            f"SELECT {COLUNAS} FROM public.tabela_gastos WHERE id_dadospessoal = %s "
            "ORDER BY data_tabela DESC, id_gastos DESC LIMIT %s OFFSET %s",
            (usuario.id, limite, deslocamento),
        ).fetchall()
    return [_saida(linha) for linha in linhas]


@router.post("", status_code=201, response_model=GastoSaida)
def criar(
    dados: GastoEntrada, usuario: UsuarioSaida = Depends(usuario_autenticado)
) -> GastoSaida:
    with _banco() as conexao:
        bloquear_alteracoes(conexao, usuario.id)
        validar_vinculos(conexao, usuario.id, dados.conta_id, dados.cartao_id)
        linha = conexao.execute(
            "INSERT INTO public.tabela_gastos (id_dadospessoal, valor, data_tabela, descricao, categoria, vencimento, conta_id, cartao_id) "
            f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING {COLUNAS}",
            (usuario.id, dados.valor, dados.data, dados.descricao, dados.categoria, dados.vencimento, dados.conta_id, dados.cartao_id),
        ).fetchone()
    return _saida(linha)


@router.get("/{id_gasto}", response_model=GastoSaida)
def visualizar(
    id_gasto: int = ID_GASTO, usuario: UsuarioSaida = Depends(usuario_autenticado)
) -> GastoSaida:
    with _banco() as conexao:
        linha = conexao.execute(
            f"SELECT {COLUNAS} FROM public.tabela_gastos "
            "WHERE id_gastos = %s AND id_dadospessoal = %s",
            (id_gasto, usuario.id),
        ).fetchone()
    if linha is None:
        raise _nao_encontrado()
    return _saida(linha)


@router.put("/{id_gasto}", response_model=GastoSaida)
def alterar(
    dados: GastoEntrada,
    id_gasto: int = ID_GASTO,
    usuario: UsuarioSaida = Depends(usuario_autenticado),
) -> GastoSaida:
    with _banco() as conexao:
        bloquear_alteracoes(conexao, usuario.id)
        existe = conexao.execute(
            "SELECT id_gastos FROM public.tabela_gastos WHERE id_gastos = %s AND id_dadospessoal = %s",
            (id_gasto, usuario.id),
        ).fetchone()
        if existe is None:
            raise _nao_encontrado()
        validar_vinculos(conexao, usuario.id, dados.conta_id, dados.cartao_id)
        linha = conexao.execute(
            "UPDATE public.tabela_gastos SET valor = %s, data_tabela = %s, descricao = %s, "
            "categoria = %s, vencimento = %s, conta_id = %s, cartao_id = %s "
            f"WHERE id_gastos = %s AND id_dadospessoal = %s RETURNING {COLUNAS}",
            (dados.valor, dados.data, dados.descricao, dados.categoria, dados.vencimento,
             dados.conta_id, dados.cartao_id, id_gasto, usuario.id),
        ).fetchone()
    if linha is None:
        raise _nao_encontrado()
    return _saida(linha)


@router.delete("/{id_gasto}", status_code=204)
def excluir(
    id_gasto: int = ID_GASTO, usuario: UsuarioSaida = Depends(usuario_autenticado)
) -> None:
    with _banco() as conexao:
        bloquear_alteracoes(conexao, usuario.id)
        linha = conexao.execute(
            "DELETE FROM public.tabela_gastos "
            "WHERE id_gastos = %s AND id_dadospessoal = %s RETURNING id_gastos",
            (id_gasto, usuario.id),
        ).fetchone()
    if linha is None:
        raise _nao_encontrado()
