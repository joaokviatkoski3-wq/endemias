"""Leitura e conferência da planilha de condomínios, sem alterar cadastros."""

from datetime import date, datetime
from io import BytesIO
import re
import unicodedata
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook


def _chave(value):
    text = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(char for char in text if not unicodedata.combining(char)).strip().casefold()


def _valor(value):
    if isinstance(value, (date, datetime)):
        return value.date().isoformat() if isinstance(value, datetime) else value.isoformat()
    return value.strip() if isinstance(value, str) else value


def _linhas(sheet, header_row, id_label):
    rows = sheet.iter_rows(values_only=True)
    for _ in range(header_row - 1):
        next(rows, None)
    headers = next(rows, ())
    keys = [_chave(value) for value in headers]
    if id_label not in keys:
        raise ValueError(f"A aba {sheet.title} não contém a coluna ID esperada.")
    index = keys.index(id_label)
    result = {}
    for row_number, row in enumerate(rows, header_row + 1):
        ident = str(row[index] or "").strip() if len(row) > index else ""
        if not ident:
            continue
        if not re.fullmatch(r"AT[0-9]+", ident):
            continue
        if ident in result:
            raise ValueError(f"O identificador {ident} aparece mais de uma vez na aba {sheet.title}.")
        result[ident] = {key: _valor(row[pos]) for pos, key in enumerate(keys)
                         if key and pos < len(row)}
        result[ident]["_linha"] = row_number
    return result


def _fontes(sheet):
    result = {}
    for row in sheet.iter_rows(min_row=8, values_only=True):
        ident = str(row[1] or "").strip() if len(row) > 1 else ""
        if not re.fullmatch(r"F[0-9]+", ident):
            continue
        if ident in result:
            raise ValueError(f"A fonte {ident} aparece mais de uma vez.")
        result[ident] = {
            "codigo": ident,
            "tipo": _valor(row[2]) if len(row) > 2 else None,
            "titulo": _valor(row[3]) if len(row) > 3 else None,
            "url": _valor(row[6]) if len(row) > 6 else None,
            "data_consulta": _valor(row[7]) if len(row) > 7 else None,
        }
    return result


def ler_planilha(conteudo):
    """Retorna registros para revisão, preservando campos e fontes da planilha."""
    if len(conteudo) > 10 * 1024 * 1024:
        raise ValueError("A planilha deve ter no máximo 10 MB.")
    try:
        with ZipFile(BytesIO(conteudo)) as arquivo:
            partes = arquivo.infolist()
            if len(partes) > 1000 or sum(parte.file_size for parte in partes) > 80 * 1024 * 1024:
                raise ValueError("A planilha descompactada excede o tamanho permitido.")
    except BadZipFile as exc:
        raise ValueError("Não foi possível abrir a planilha XLSX.") from exc
    try:
        workbook = load_workbook(BytesIO(conteudo), read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError("Não foi possível abrir a planilha XLSX.") from exc
    try:
        sheets = {_chave(name): workbook[name] for name in workbook.sheetnames}
        required = {"cadastro", "estimativa", "geolocalizacao"}
        if not required.issubset(sheets):
            raise ValueError("A planilha deve conter as abas Cadastro, Estimativa e Geolocalização.")
        cadastro = _linhas(sheets["cadastro"], 7, "id")
        estimativa = _linhas(sheets["estimativa"], 7, "id")
        localizacao = _linhas(sheets["geolocalizacao"], 5, "id")
        fontes = _fontes(sheets["fontes"]) if "fontes" in sheets else {}
        if not cadastro:
            raise ValueError("A aba Cadastro não contém condomínios identificados.")
        desconhecidos = (set(estimativa) | set(localizacao)) - set(cadastro)
        if desconhecidos:
            raise ValueError("Há identificadores sem correspondência na aba Cadastro.")
        return [
            {"id_origem": ident, "cadastro": data,
             "estimativa": estimativa.get(ident, {}),
             "geolocalizacao": localizacao.get(ident, {}),
             "fontes": [fontes[codigo] for codigo in re.findall(
                 r"\bF[0-9]+\b", str(data.get("fontes") or "")) if codigo in fontes]}
            for ident, data in cadastro.items()
        ]
    finally:
        workbook.close()
