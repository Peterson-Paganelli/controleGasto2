import argparse
import json
import os
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen
from zoneinfo import ZoneInfo

INTERVALO = 60
META = 95.0
FUSO = ZoneInfo("America/Sao_Paulo")
BANCO = Path(os.getenv("MONITOR_DB", "/data/disponibilidade.sqlite3"))


def abrir_banco(caminho: Path) -> sqlite3.Connection:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    conexao = sqlite3.connect(caminho)
    conexao.execute("""
        CREATE TABLE IF NOT EXISTS verificacoes (
            minuto integer PRIMARY KEY,
            sucesso integer NOT NULL CHECK (sucesso IN (0, 1)),
            latencia_ms integer NOT NULL,
            motivo text
        )
    """)
    return conexao


def verificar(conexao: sqlite3.Connection, url: str, instante: float) -> bool:
    inicio = time.monotonic()
    motivo = None
    try:
        with urlopen(url, timeout=5) as resposta:
            if resposta.status != 200 or json.loads(resposta.read(512)) != {"status": "ok"}:
                motivo = "Resposta inesperada"
    except HTTPError as erro:
        motivo = f"HTTP {erro.code}"
    except (OSError, ValueError) as erro:
        motivo = type(erro).__name__

    minuto = int(instante) // INTERVALO
    latencia = round((time.monotonic() - inicio) * 1000)
    with conexao:
        conexao.execute(
            """
            INSERT INTO verificacoes VALUES (?, ?, ?, ?)
            ON CONFLICT (minuto) DO UPDATE SET
                sucesso = min(verificacoes.sucesso, excluded.sucesso),
                latencia_ms = max(verificacoes.latencia_ms, excluded.latencia_ms),
                motivo = coalesce(excluded.motivo, verificacoes.motivo)
            """,
            (minuto, motivo is None, latencia, motivo),
        )
    return motivo is None


def relatorio(conexao: sqlite3.Connection, mes: str, agora: float, historico: bool = False) -> dict:
    inicio = datetime.strptime(mes, "%Y-%m").replace(tzinfo=FUSO)
    fim = inicio.replace(
        year=inicio.year + (inicio.month == 12),
        month=inicio.month % 12 + 1,
    )
    primeiro = conexao.execute("SELECT min(minuto) FROM verificacoes").fetchone()[0]
    minuto_atual = int(agora) // INTERVALO
    verificacao_atual = conexao.execute(
        "SELECT 1 FROM verificacoes WHERE minuto = ?", (minuto_atual,),
    ).fetchone()
    de = max(int(inicio.timestamp()) // INTERVALO, primeiro if primeiro is not None else minuto_atual + 1)
    ate = min(int(fim.timestamp()) // INTERVALO, minuto_atual + bool(verificacao_atual))
    total = max(0, ate - de)
    registrados, disponiveis = conexao.execute(
        "SELECT count(*), coalesce(sum(sucesso), 0) FROM verificacoes WHERE minuto >= ? AND minuto < ?",
        (de, ate),
    ).fetchone()
    percentual = round(100 * disponiveis / total, 4) if total else None
    resultado = {
        "mes": mes, "minutos_observados": total, "minutos_disponiveis": disponiveis,
        "minutos_indisponiveis": total - disponiveis, "verificacoes_ausentes": total - registrados,
        "disponibilidade_percentual": percentual, "meta_percentual": META,
        "meta_atingida": (100 * disponiveis >= META * total) if total else None,
    }
    if historico:
        falhas = conexao.execute(
            "SELECT minuto, motivo FROM verificacoes WHERE minuto >= ? AND minuto < ? AND sucesso = 0 ORDER BY minuto",
            (de, ate),
        )
        resultado["falhas"] = [
            {"inicio": datetime.fromtimestamp(minuto * INTERVALO, FUSO).isoformat(), "motivo": motivo}
            for minuto, motivo in falhas
        ]
    return resultado


def main() -> None:
    argumentos = argparse.ArgumentParser()
    argumentos.add_argument("--relatorio", metavar="AAAA-MM")
    argumentos.add_argument("--historico", action="store_true")
    argumentos.add_argument("--uma-vez", action="store_true")
    opcoes = argumentos.parse_args()
    conexao = abrir_banco(BANCO)
    if opcoes.relatorio:
        print(json.dumps(relatorio(conexao, opcoes.relatorio, time.time(), opcoes.historico), ensure_ascii=False, indent=2))
        return
    url = os.getenv("MONITOR_URL", "http://frontend:5173/health")
    anterior = None
    while True:
        agora = time.time()
        ok = verificar(conexao, url, agora)
        if ok != anterior:
            print(f"{datetime.fromtimestamp(agora, FUSO).isoformat()} {'disponível' if ok else 'indisponível'}", flush=True)
            anterior = ok
        if opcoes.uma_vez:
            return
        time.sleep(INTERVALO - time.time() % INTERVALO)


if __name__ == "__main__":
    main()
