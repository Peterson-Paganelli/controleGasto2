"""Medições de aceitação somente contra a API e o PostgreSQL de teste."""
import argparse
import asyncio
import json
import os
import platform
from secrets import token_hex
from time import perf_counter
from urllib.parse import urlsplit

import httpx

from app.auth import criar_token
from app.database import connect
from app.importacoes import LIMITE_ARQUIVO
from app.senhas import gerar_hash

MES = "2042-01"
ARQUIVO_CSV = "data,descricao,valor\n"
INICIO_OFX = (
    "OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\nENCODING:USASCII\n\n"
    "<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><CURDEF>BRL"
    "<BANKACCTFROM><BANKID>001<ACCTID>111</BANKACCTFROM><BANKTRANLIST>\n"
)
FIM_OFX = "</BANKTRANLIST></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>"


def criar_usuarios(quantidade: int, registros: int) -> list[int]:
    sufixo = token_hex(6)
    prefixo = str(int(sufixo, 16) % 100_000_000).zfill(8)
    senha = gerar_hash("senha-teste-de-carga", custo=10)
    with connect() as conexao:
        ids = [linha[0] for linha in conexao.execute(
            """
            INSERT INTO public.dados_pessoal (nome, cpf, numero_telefone, email, senha)
            SELECT 'Carga', %s || lpad(n::text, 3, '0'), %s || lpad(n::text, 3, '0'),
                n::text || '.' || %s || '@cgp-bench.example.com', %s
            FROM generate_series(1, %s) AS n
            RETURNING id_dadopessoal
            """,
            (prefixo, prefixo, sufixo, senha, quantidade),
        ).fetchall()]
        conexao.execute(
            """
            INSERT INTO public.tabela_gastos (id_dadospessoal, valor, data_tabela, descricao)
            SELECT u.id, 1, DATE '2042-01-01' + mod(n, 30), 'Carga ' || u.id
            FROM unnest(%s::integer[]) AS u(id) CROSS JOIN generate_series(1, %s) AS n
            """,
            (ids, registros),
        )
        conexao.execute(
            """
            INSERT INTO public.entradas (usuario_id, valor, data, descricao)
            SELECT u.id, 12000, DATE '2042-01-01', 'Carga ' || u.id
            FROM unnest(%s::integer[]) AS u(id)
            """,
            (ids,),
        )
    return ids


def limpar_usuarios(ids: list[int]) -> None:
    with connect() as conexao:
        conexao.execute("DELETE FROM public.entradas WHERE usuario_id = ANY(%s)", (ids,))
        conexao.execute("DELETE FROM public.tabela_gastos WHERE id_dadospessoal = ANY(%s)", (ids,))
        conexao.execute("DELETE FROM public.dados_pessoal WHERE id_dadopessoal = ANY(%s)", (ids,))


def arquivo_ate_limite(ofx: bool) -> tuple[bytes, int]:
    prefixo, final = (INICIO_OFX.encode(), FIM_OFX.encode()) if ofx else (ARQUIVO_CSV.encode(), b"")
    conteudo = bytearray(prefixo)
    total = 0
    texto = "x" * 160
    while True:
        total += 1
        if ofx:
            linha = (f"<STMTTRN><DTPOSTED>20420215<TRNAMT>-1.01<FITID>{total}"
                     f"<MEMO>OFX {texto}</STMTTRN>\n").encode()
        else:
            linha = f"2042-02-14,CSV {total} {texto},1.01\n".encode()
        if len(conteudo) + len(linha) + len(final) > LIMITE_ARQUIVO:
            break
        conteudo.extend(linha)
    conteudo.extend(final)
    conteudo.extend(b"\n" * (LIMITE_ARQUIVO - len(conteudo)))
    return bytes(conteudo), total - 1


async def medir_importacao(client: httpx.AsyncClient, headers: dict, formato: str) -> dict:
    arquivo, total = arquivo_ate_limite(formato == "ofx")
    inicio = perf_counter()
    resposta = await client.post("/gastos/importar", params={"arquivo": f"carga.{formato}"},
                                  content=arquivo, headers=headers)
    segundos = perf_counter() - inicio
    resposta.raise_for_status()
    if resposta.json() != {"importados": total, "duplicados": 0, "ignorados": 0}:
        raise RuntimeError(f"Resultado incorreto na importação {formato}: {resposta.json()}")
    return {"formato": formato, "bytes": len(arquivo), "registros": total,
            "segundos": round(segundos, 4), "dentro_da_meta": segundos <= 10}


def validar_consulta(caminho: str, dados, id: int, registros: int) -> bool:
    if caminho.startswith("/resumo"):
        return dados["saldo"] == f"{12000 - registros}.00" and dados["gastos"] == f"{registros}.00"
    quantidade = registros if caminho == "/gastos" else (
        1 if caminho.startswith("/entradas") else min(50, registros)
    )
    return len(dados) == quantidade and all(item["descricao"] == f"Carga {id}" for item in dados)


async def medir_consultas(client: httpx.AsyncClient, tokens: dict, registros: int) -> list[dict]:
    resultados = []
    for caminho in ("/gastos", "/gastos?limite=50", "/entradas?limite=50", f"/resumo?mes={MES}"):
        amostra = list(tokens.items())[:1] if caminho == "/gastos" else list(tokens.items())
        largada = asyncio.Event()

        async def consultar(id, headers):
            await largada.wait()
            inicio = perf_counter()
            resposta = await client.get(caminho, headers=headers)
            segundos = perf_counter() - inicio
            resposta.raise_for_status()
            if not validar_consulta(caminho, resposta.json(), id, registros):
                raise RuntimeError(f"Falha na correção ou no isolamento em {caminho}, usuário {id}.")
            return segundos

        tarefas = [asyncio.create_task(consultar(id, headers)) for id, headers in amostra]
        await asyncio.sleep(0)
        largada.set()
        tempos = sorted(await asyncio.gather(*tarefas))
        resultados.append({"rota": caminho, "consultas": len(tempos), "registros_por_usuario": registros,
                           "p95_segundos": round(tempos[(len(tempos) * 95 + 99) // 100 - 1], 4),
                           "max_segundos": round(tempos[-1], 4), "dentro_da_meta": tempos[-1] <= 2})
    return resultados


async def medir(url: str, quantidade: int, registros: int, modo: str) -> dict:
    with connect() as conexao:
        versao = conexao.execute("SHOW server_version").fetchone()[0]
    resultado = {"python": platform.python_version(), "sistema": platform.platform(), "postgres": versao}
    limites = httpx.Limits(max_connections=100, max_keepalive_connections=100)
    async with httpx.AsyncClient(base_url=url, timeout=30, limits=limites, trust_env=False) as client:
        (await client.get("/health")).raise_for_status()
        if modo in {"todos", "consultas"}:
            ids = criar_usuarios(quantidade, registros)
            try:
                tokens = {id: {"Authorization": "Bearer " + criar_token(id)} for id in ids}
                resultado["consultas"] = await medir_consultas(client, tokens, registros)
            finally:
                limpar_usuarios(ids)
        if modo in {"todos", "importacoes"}:
            ids = criar_usuarios(1, 0)
            try:
                headers = {"Authorization": "Bearer " + criar_token(ids[0])}
                resultado["importacoes"] = [await medir_importacao(client, headers, formato)
                                            for formato in ("csv", "ofx")]
            finally:
                limpar_usuarios(ids)
    return resultado


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--url", default="http://127.0.0.1:58000")
    cli.add_argument("--usuarios", type=int, default=100)
    cli.add_argument("--registros", type=int, default=10_000)
    cli.add_argument("--modo", choices=["todos", "consultas", "importacoes"], default="todos")
    opcoes = cli.parse_args()
    if not os.getenv("POSTGRES_DB", "").endswith("_test") or not os.getenv("JWT_SECRET"):
        cli.error("Configure um banco com sufixo _test e o mesmo JWT_SECRET da API de teste.")
    if urlsplit(opcoes.url).hostname not in {"127.0.0.1", "::1", "localhost"}:
        cli.error("Use uma API local de teste.")
    if not 1 <= opcoes.usuarios <= 100 or not 1 <= opcoes.registros <= 10_000:
        cli.error("Use de 1 a 100 usuários e até 10.000 registros por usuário.")
    resultado = asyncio.run(medir(opcoes.url, opcoes.usuarios, opcoes.registros, opcoes.modo))
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    if not all(item["dentro_da_meta"] for chave in ("consultas", "importacoes") for item in resultado.get(chave, [])):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
