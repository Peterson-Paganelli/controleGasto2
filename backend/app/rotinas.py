import asyncio
import logging

from app.database import conexao_operacao
from app.recorrencias import gerar_lancamentos
from app.prazos import processar_avisos

logger = logging.getLogger(__name__)


def executar_rotinas() -> None:
    with conexao_operacao() as conexao:
        exclusivo = conexao.execute("SELECT pg_try_advisory_xact_lock(20261201, 0)").fetchone()[0]
        if exclusivo:
            gerar_lancamentos(conexao)
            processar_avisos(conexao)


async def rotinas_periodicas() -> None:
    while True:
        try:
            await asyncio.to_thread(executar_rotinas)
        except Exception:
            logger.exception("Falha ao processar as rotinas financeiras")
        await asyncio.sleep(60)
