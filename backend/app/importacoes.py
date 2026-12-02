from pathlib import PurePath

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from app.arquivos_gastos import ler_csv, ler_ofx, ler_texto
from app.auth import usuario_autenticado
from app.gastos import _banco, bloquear_alteracoes
from app.schemas import UsuarioSaida

router = APIRouter(tags=["gastos"], dependencies=[Depends(usuario_autenticado)])
LIMITE_ARQUIVO = 5 * 1024 * 1024


def importar_arquivo(conteudo: bytearray, formato: str, usuario_id: int) -> dict[str, int]:
    try:
        texto = ler_texto(conteudo)
        gastos, ignorados = (ler_csv(texto), 0) if formato == ".csv" else ler_ofx(texto)
    except UnicodeError as erro:
        raise HTTPException(422, detail=[{
            "campo": "arquivo", "mensagem": "Codificação inválida. Use UTF-8 ou Windows-1252.",
        }]) from erro
    except ValueError as erro:
        raise HTTPException(422, detail=[{"campo": "arquivo", "mensagem": str(erro)}]) from erro

    if not gastos:
        return {"importados": 0, "duplicados": 0, "ignorados": ignorados}
    datas, descricoes, valores, chaves = map(list, zip(*gastos))
    with _banco() as conexao:
        bloquear_alteracoes(conexao, usuario_id)
        total = conexao.execute(
            """
            INSERT INTO public.tabela_gastos
                (id_dadospessoal, data_tabela, descricao, valor, origem, importacao_chave)
            SELECT %(usuario)s, lote.data, lote.descricao, lote.valor, 'importado', lote.chave
            FROM unnest(%(datas)s::date[], %(descricoes)s::text[], %(valores)s::numeric[],
                        %(chaves)s::bytea[]) AS lote(data, descricao, valor, chave)
            WHERE NOT EXISTS (
                SELECT 1 FROM public.tabela_gastos AS manual
                WHERE manual.id_dadospessoal = %(usuario)s AND manual.origem = 'manual'
                    AND manual.data_tabela = lote.data AND manual.valor = lote.valor
            )
            ON CONFLICT (id_dadospessoal, importacao_chave)
                WHERE importacao_chave IS NOT NULL DO NOTHING
            """,
            {"usuario": usuario_id, "datas": datas, "descricoes": descricoes, "valores": valores, "chaves": chaves},
        ).rowcount
    return {"importados": total, "duplicados": len(gastos) - total, "ignorados": ignorados}


@router.post("/gastos/importar")
async def importar(
    request: Request,
    arquivo: str = Query(min_length=1, max_length=255),
    usuario: UsuarioSaida = Depends(usuario_autenticado),
) -> dict[str, int]:
    formato = PurePath(arquivo).suffix.lower()
    if formato not in {".csv", ".ofx"}:
        raise HTTPException(422, detail=[{"campo": "arquivo", "mensagem": "Selecione um arquivo CSV ou OFX."}])
    conteudo = bytearray()
    async for parte in request.stream():
        if len(conteudo) + len(parte) > LIMITE_ARQUIVO:
            raise HTTPException(413, detail="O arquivo deve ter no máximo 5 MB.")
        conteudo.extend(parte)
    return await run_in_threadpool(importar_arquivo, conteudo, formato, usuario.id)
