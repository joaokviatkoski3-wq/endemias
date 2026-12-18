"""Cadastro interno de notificações e carga inicial da aba Geral."""

from collections import Counter
import csv
from datetime import date
import hashlib
import json
from uuid import uuid4

from app_core import db, geovsatt_dengue, registro_geografico as rg
from app_core.geovsatt_enderecos import ensure_schema, ponto


CAMPOS_CSV = {
    "data_notificacao": "data notificacao", "notificacao": "no notificacao",
    "origem": "unidade notificadora", "ids": "ids", "nome": "nome", "sexo": "sexo",
    "nascimento": "data nascimento", "celular": "celular", "telefone": "telefone",
    "endereco": "endereco", "unidade": "unidade de referencia", "bloqueio": "bloqueio",
    "data_bloqueio": "data bloqueio", "sintomas": "inicio dos sintomas",
    "data_coleta": "coleta sorologia", "realizou_coleta": "realizou coleta",
    "resultado": "resultado", "contaminacao": "contaminacao", "encerrada": "fechada",
    "criterio": "criterio", "observacoes": "observacoes gerais",
    "latitude": "latitude", "longitude": "longitude",
}
DATAS = {
    "nascimento": "Nascimento", "data_bloqueio": "Data do bloqueio",
    "sintomas": "Início dos sintomas", "data_coleta": "Data da coleta",
}


def ficha(conn, chave):
    if not db.table_exists(conn, "pacientes_dengue"):
        return None
    row = conn.execute("""
        SELECT p.*, EXISTS (SELECT 1 FROM pacientes_dengue outro WHERE outro.chave<>p.chave
            AND outro.ano=p.ano AND outro.notificacao=p.notificacao) AS numero_repetido
          FROM pacientes_dengue p WHERE p.chave=?
    """, (chave,)).fetchone()
    return dict(row) if row else None


def bloqueio(valor):
    return {"6- realizado": "Realizado", "7- nao realizado": "Não realizado",
            "1- aguarda confirmacao": "Aguarda confirmação", "---------": ""}.get(rg._norm(valor), valor)


def _bloquear_escrita(conn):
    if conn.backend == "postgresql":
        conn.execute("LOCK TABLE pacientes_dengue IN SHARE ROW EXCLUSIVE MODE")
    else:
        conn.execute("BEGIN IMMEDIATE")
        ensure_schema(conn)


def _insert(conn, chave, dados):
    colunas = ("chave", *dados)
    marcadores = ",".join("?" for _ in colunas)
    conn.execute(f"INSERT INTO pacientes_dengue ({','.join(colunas)}) VALUES ({marcadores})",
                 (chave, *dados.values()))


def salvar(conn, valores, chave=None):
    dados = {campo: str(valores.get(campo) or "").strip() for campo in CAMPOS_CSV}
    dados["notificacao"] = geovsatt_dengue._notificacao(dados["notificacao"])
    if not dados["nome"] or not dados["notificacao"]:
        raise ValueError("Informe o nome e o número da notificação.")
    try:
        dia = date.fromisoformat(dados["data_notificacao"])
        if dia.isoformat() != dados["data_notificacao"] or not 2000 <= dia.year <= 2099:
            raise ValueError
    except ValueError:
        raise ValueError("Informe uma data de notificação válida.") from None
    dados["ano"] = dia.year
    for campo, label in DATAS.items():
        if dados[campo] and geovsatt_dengue._data(dados[campo]) != dados[campo]:
            raise ValueError(f"Confira o campo {label}.")
    lat, lon = dados["latitude"], dados["longitude"]
    coordenadas = ponto(lat, lon)
    if (lat or lon) and not coordenadas:
        raise ValueError("Informe latitude e longitude válidas juntas.")
    dados["latitude"], dados["longitude"] = coordenadas or (None, None)
    if any(len(v) > (8000 if k == "observacoes" else 500) for k, v in dados.items() if isinstance(v, str)):
        raise ValueError("Um dos campos excede o tamanho permitido.")

    _bloquear_escrita(conn)
    anterior = ficha(conn, chave) if chave else None
    if chave and (not anterior or str(anterior["revisao"]) != valores.get("revisao")):
        raise ValueError("A ficha foi alterada. Reabra o registro antes de salvar.")
    identidade = (dados["ano"], dados["notificacao"])
    if not anterior or identidade != (anterior["ano"], anterior["notificacao"]):
        for tabela in ("pacientes_dengue", "geovsatt_dengue"):
            if conn.execute(f"SELECT 1 FROM {tabela} WHERE ano=? AND notificacao=?", identidade).fetchone():
                raise ValueError("Esse número já consta neste ano. Consulte o registro existente.")
    if anterior:
        if valores.get("revisado") == "1":
            dados["revisar_importacao"] = ""
        atribuicoes = ",".join(f"{campo}=?" for campo in dados)
        conn.execute(f"UPDATE pacientes_dengue SET {atribuicoes}, revisao=revisao+1 WHERE chave=?",
                     (*dados.values(), chave))
    else:
        chave = f"{dia.year}:local-{uuid4().hex}"
        _insert(conn, chave, dados)
    return chave


def ler_geral(arquivo):
    leitor = csv.DictReader(arquivo)
    colunas = {rg._norm(nome): nome for nome in (leitor.fieldnames or [])}
    if not set(CAMPOS_CSV.values()) <= colunas.keys():
        raise ValueError("Use o CSV exportado da aba Geral de 2026 com o cabeçalho completo.")
    registros = []
    for linha, raw in enumerate(leitor, 2):
        dados = {campo: str(raw.get(colunas[nome]) or "").strip() for campo, nome in CAMPOS_CSV.items()}
        if not (dados["notificacao"] or dados["nome"]):
            continue
        dados = {campo: "" if valor in {"#REF!", "#N/A", "#VALUE!", "#ERROR!"} else valor
                 for campo, valor in dados.items()}
        notificacao = geovsatt_dengue._notificacao(dados["notificacao"])
        dia = geovsatt_dengue._data(dados["data_notificacao"])
        if not notificacao or not dados["nome"] or not dia or dia[:4] != "2026":
            raise ValueError(f"Linha {linha} com notificação, nome ou data de 2026 inválida.")
        dados.update(ano=2026, notificacao=notificacao, data_notificacao=dia, notificacao_origem=notificacao, importado=1)
        alertas = []
        for campo, label in DATAS.items():
            if dados[campo]:
                original = dados[campo]
                dados[campo] = geovsatt_dengue._data(original) or ""
                if not dados[campo]:
                    alertas.append(f"{label} inválida no CSV ({original})")
        lat, lon = dados["latitude"], dados["longitude"]
        posicao = ponto(lat.removesuffix(","), lon)
        if (lat or lon) and not posicao:
            alertas.append("Coordenadas incompletas ou inválidas")
        dados["latitude"], dados["longitude"] = posicao or (None, None)
        dados["bloqueio"] = bloqueio(dados["bloqueio"])
        if dados["bloqueio"] == "Realizado" and not dados["data_bloqueio"]:
            alertas.append("Bloqueio realizado sem data")
        dados["revisar_importacao"] = "\n".join(alertas)
        registros.append(dados)
    if not registros:
        raise ValueError("O CSV está sem notificações de 2026.")
    return registros


def importar(conn, registros):
    """Inclui fichas em uma transação. Uma nova carga não sobrescreve fichas."""
    _bloquear_escrita(conn)
    numeros = Counter(item["notificacao"] for item in registros)
    por_chave = dict(zip(_chaves_ordenadas(registros, numeros), registros))
    chaves = set(por_chave)
    for numero in numeros:
        if conn.execute("""SELECT 1 FROM pacientes_dengue
                            WHERE ano=2026 AND notificacao=? AND importado=0""", (numero,)).fetchone():
            raise ValueError("A carga contém número já cadastrado manualmente em 2026.")
    anteriores = {row["chave"] for row in conn.execute("SELECT chave FROM pacientes_dengue WHERE importado=1")}
    if anteriores:
        if anteriores != chaves:
            raise ValueError("A carga inicial já existe. Revise diferenças pelo cadastro.")
        return 0
    if len(chaves) != len(registros):
        raise ValueError("A aba Geral contém linhas integralmente repetidas. Confira antes de carregar.")
    for chave, dados in por_chave.items():
        _insert(conn, chave, dados)
    return len(registros)


def _chaves_ordenadas(registros, numeros):
    for dados in registros:
        chave = f"2026:{dados['notificacao']}"
        if numeros[dados["notificacao"]] > 1:
            assinatura = json.dumps(dados, sort_keys=True, ensure_ascii=False).encode()
            chave += ":carga-" + hashlib.sha256(assinatura).hexdigest()[:24]
        yield chave
