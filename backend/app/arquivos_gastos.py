import csv
import io
import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from html import unescape
from typing import NamedTuple

from app.schemas import GastoEntrada


class GastoImportado(NamedTuple):
    data: date
    descricao: str
    valor: Decimal
    chave: bytes


COLUNAS_CSV = {
    "data": {"data", "date", "data de lancamento"},
    "descricao": {"descricao", "description", "historico"},
    "valor": {"valor", "amount"},
}
DATA_BR = re.compile(r"\d{2}/\d{2}/\d{4}")
MONTANTE = re.compile(r"[+-]?(?:\d+(?:[.,]\d+)?|\d{1,3}(?:\.\d{3})+,\d+|\d{1,3}(?:,\d{3})+\.\d+)")
BLOCO_OFX = re.compile(r"<(\/?)(OFX|BANKTRANLIST|STMTTRN|BANKACCTFROM|CCACCTFROM)>", re.I)
CAMPO_OFX = re.compile(r"<(DTPOSTED|TRNAMT|MEMO|NAME|FITID|BANKID|BRANCHID|ACCTID)>([^<]*)", re.I)
DATA_OFX = re.compile(r"(\d{8})(?:\d{6}(?:\.\d+)?(?:\[[^\]\r\n]+\])?)?")


def ler_texto(conteudo: bytearray) -> str:
    if conteudo.startswith((b"\xff\xfe", b"\xfe\xff")):
        return conteudo.decode("utf-16")
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252")


def valor_assinado(texto: str) -> Decimal:
    valor = texto.strip().removeprefix("R$").strip()
    if not MONTANTE.fullmatch(valor):
        raise ValueError("Informe um valor numérico válido.")
    if "," in valor and "." in valor:
        separador_milhar = "." if valor.rfind(",") > valor.rfind(".") else ","
        valor = valor.replace(separador_milhar, "")
    return Decimal(valor.replace(",", "."))


def montar_gasto(data: date, descricao: str, valor: Decimal, identidade: str = "") -> GastoImportado:
    if "\x00" in descricao:
        raise ValueError("A descrição contém um caractere inválido.")
    descricao = GastoEntrada.validar_descricao(descricao)
    valor = GastoEntrada.validar_valor(valor.copy_abs())
    identidade = identidade or f"{data}|{valor}|{' '.join(descricao.casefold().split())}"
    return GastoImportado(data, descricao, valor, sha256(identidade.encode()).digest())


def ler_csv(texto: str) -> list[GastoImportado]:
    inicio = next((linha for linha in texto.splitlines() if linha.strip()), "")
    separador = max((",", ";", "\t"), key=inicio.count)
    linhas = csv.reader(io.StringIO(texto, newline=""), delimiter=separador, strict=True)
    try:
        cabecalho = next((linha for linha in linhas if any(campo.strip() for campo in linha)), [])
        nomes = [
            "".join(letra for letra in unicodedata.normalize("NFKD", campo.strip().lower())
                    if not unicodedata.combining(letra))
            for campo in cabecalho
        ]
        indices = {campo: [i for i, nome in enumerate(nomes) if nome in aliases]
                   for campo, aliases in COLUNAS_CSV.items()}
        if any(len(colunas) != 1 for colunas in indices.values()):
            raise ValueError("O CSV deve ter uma coluna para data, uma para descrição e uma para valor.")
        data_i, descricao_i, valor_i = (indices[nome][0] for nome in COLUNAS_CSV)
        gastos = []
        for linha in linhas:
            if not any(campo.strip() for campo in linha):
                continue
            try:
                if len(linha) != len(cabecalho):
                    raise ValueError("O número de colunas difere do cabeçalho.")
                campo_data = linha[data_i].strip()
                try:
                    data = (datetime.strptime(campo_data, "%d/%m/%Y").date()
                            if DATA_BR.fullmatch(campo_data) else date.fromisoformat(campo_data))
                except ValueError as erro:
                    raise ValueError("Data inválida. Use AAAA-MM-DD ou DD/MM/AAAA.") from erro
                gastos.append(montar_gasto(data, linha[descricao_i], valor_assinado(linha[valor_i])))
            except ValueError as erro:
                raise ValueError(f"Linha {linhas.line_num}: {erro}") from erro
    except csv.Error as erro:
        raise ValueError(f"CSV inválido na linha {linhas.line_num}.") from erro
    if not gastos:
        raise ValueError("O CSV não contém lançamentos.")
    return gastos


def campos_ofx(texto: str) -> dict[str, str]:
    return {tag.upper(): unescape(valor.strip()) for tag, valor in CAMPO_OFX.findall(texto)}


def ler_ofx(texto: str) -> tuple[list[GastoImportado], int]:
    gastos = []
    conta = ""
    conta_inicio = None
    transacao_inicio = None
    extrato = False
    encontrou_extrato = False
    dentro_ofx = False
    fechou_ofx = False
    transacoes = ignorados = 0
    for tag in BLOCO_OFX.finditer(texto):
        fechamento, nome = tag[1], tag[2].upper()
        if nome == "OFX":
            if bool(fechamento) != dentro_ofx or fechou_ofx or extrato or transacao_inicio is not None:
                raise ValueError("Estrutura OFX inválida.")
            dentro_ofx = not fechamento
            fechou_ofx = bool(fechamento)
        elif nome == "BANKTRANLIST":
            if not dentro_ofx or bool(fechamento) != extrato or transacao_inicio is not None:
                raise ValueError("Lista de transações OFX inválida.")
            extrato = not fechamento
            encontrou_extrato = True
        elif nome in {"BANKACCTFROM", "CCACCTFROM"}:
            if not fechamento:
                conta_inicio = tag.end()
            elif conta_inicio is not None:
                campos = campos_ofx(texto[conta_inicio:tag.start()])
                conta = "|".join(campos.get(campo, "") for campo in ("BANKID", "BRANCHID", "ACCTID"))
                conta_inicio = None
        elif not fechamento:
            if not extrato or transacao_inicio is not None:
                raise ValueError("Transação OFX fora da lista ou com fechamento ausente.")
            transacao_inicio = tag.end()
        else:
            if transacao_inicio is None:
                raise ValueError("Fechamento de transação OFX sem abertura.")
            campos = campos_ofx(texto[transacao_inicio:tag.start()])
            transacao_inicio = None
            transacoes += 1
            try:
                montante = valor_assinado(campos.get("TRNAMT", ""))
                data_ofx = DATA_OFX.fullmatch(campos.get("DTPOSTED", ""))
                if not data_ofx:
                    raise ValueError("Data inválida.")
                dia_ofx = data_ofx[1]
                data = date(int(dia_ofx[:4]), int(dia_ofx[4:6]), int(dia_ofx[6:]))
                if montante >= 0:
                    ignorados += 1
                    continue
                descricao = campos.get("MEMO") or campos.get("NAME") or ""
                fitid = campos.get("FITID", "")
                chave = f"ofx|{conta}|{fitid}" if fitid else ""
                gastos.append(montar_gasto(data, descricao, montante, chave))
            except ValueError as erro:
                raise ValueError(f"Transação {transacoes}: {erro}") from erro
    if not fechou_ofx or not encontrou_extrato or transacao_inicio is not None:
        raise ValueError("Estrutura OFX inválida ou lista de transações ausente.")
    return gastos, ignorados
