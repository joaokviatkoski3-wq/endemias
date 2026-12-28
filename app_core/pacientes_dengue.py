"""Cadastro interno de notificações e carga inicial da aba Geral."""

from collections import Counter
import csv
from datetime import date
from functools import lru_cache
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from app_core import db, geovsatt_dengue, registro_geografico as rg
from app_core.geovsatt_enderecos import ensure_schema, ponto
from app_core.normalizadores import normalizar_localidade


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


@lru_cache(maxsize=1)
def ubs_territoriais():
    arquivo = Path(__file__).resolve().parents[1] / "static" / "ubs_setor_endemias.geojson"
    unidades = {}
    for feature in json.loads(arquivo.read_text(encoding="utf-8-sig"))["features"]:
        props = feature["properties"]
        if props["Nomes"].casefold().startswith("ubs "):
            localidade = normalizar_localidade(props["Localidade"])
            unidades[rg._norm(localidade)] = f"UBS {localidade}"
    return unidades


def ubs_canonica(valor):
    chave = rg._norm(normalizar_localidade(rg._norm(valor).removeprefix("ubs ")))
    return ubs_territoriais().get(chave, "")


def localidades_ubs(conn):
    return [dict(linha) | {"ubs": ubs_canonica(linha["nome"])}
            for linha in conn.execute("SELECT id_localidade,nome FROM localidades ORDER BY nome")]


AVISO_NASCIMENTO = "Nascimento posterior à data da notificação."
AVISO_BLOQUEIO_SEM_DATA = "Bloqueio realizado sem data"


def bloqueio_realizado_sem_data(registro):
    status = bloqueio(registro.get("bloqueio") or "")
    return rg._norm(status) == "realizado" and not (registro.get("data_bloqueio") or "").strip()


def avisos_importacao(ficha):
    # A ausência da data é reavaliada na ficha atual. O texto importado pode
    # continuar gravado mesmo quando a equipe já corrigiu o bloqueio.
    return [aviso for aviso in (ficha.get("revisar_importacao") or "").splitlines()
            if aviso != AVISO_BLOQUEIO_SEM_DATA]


def nascimento_posterior(nascimento, notificacao):
    nascimento = geovsatt_dengue._data(nascimento or "")
    notificacao = geovsatt_dengue._data(notificacao or "")
    return bool(nascimento and notificacao and nascimento > notificacao)


def pendencias(caso, ficha):
    motivos = []
    if caso["conflito"]:
        motivos.append("Notificação com número repetido ou inconsistente")
    if caso.get("identidade_a_revisar"):
        motivos.append("Identidade a revisar")
    motivos.extend(avisos_importacao(ficha))
    if caso.get("situacao") == geovsatt_dengue.RESULTADO_A_REVISAR:
        motivos.append(geovsatt_dengue.RESULTADO_A_REVISAR)
    if caso.get("bloqueio_sem_data"):
        motivos.append(AVISO_BLOQUEIO_SEM_DATA)
    if nascimento_posterior(ficha.get("nascimento"), caso.get("data_notificacao")):
        motivos.append(AVISO_NASCIMENTO)
    if caso.get("cadastro_interno"):
        if not caso.get("centro"):
            motivos.append("Endereço sem localização confirmada")
        registrada = ubs_canonica(caso["unidade"])
        esperada = ubs_canonica(caso.get("localidade"))
        if not registrada:
            motivos.append("UBS de referência sem correspondência" if caso["unidade"] else "UBS de referência em branco")
        elif esperada and registrada != esperada and not ficha.get("ubs_divergencia_confirmada"):
            motivos.append("UBS de referência difere da localidade")
    return motivos


def prever_padronizacao(conn):
    linhas = []
    for row in conn.execute("SELECT chave,revisao,unidade FROM pacientes_dengue WHERE importado=1 AND ano=2026 ORDER BY chave"):
        proposta = ubs_canonica(row["unidade"])
        if proposta and proposta != row["unidade"]:
            linhas.append(dict(row) | {"proposta": proposta})
    return linhas


def aplicar_padronizacao(conn, plano):
    _bloquear_escrita(conn)
    alteradas, puladas = [], 0
    for item in plano:
        cursor = conn.execute("""
            UPDATE pacientes_dengue SET unidade=?, revisao=revisao+1
             WHERE chave=? AND revisao=? AND unidade=? AND importado=1 AND ano=2026
        """, (item["proposta"], item["chave"], item["revisao"], item["unidade"]))
        if cursor.rowcount:
            alteradas.append(item["chave"])
        else:
            puladas += 1
    return alteradas, puladas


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
    """Atualiza os campos enviados. Um valor vazio explícito pode limpar um campo opcional."""
    _bloquear_escrita(conn)
    anterior = ficha(conn, chave) if chave else None
    if chave and (not anterior or str(anterior["revisao"]) != valores.get("revisao")):
        raise ValueError("A ficha foi alterada. Reabra o registro antes de salvar.")

    anteriores = anterior or {}
    dados = {}
    for campo in CAMPOS_CSV:
        valor = valores.get(campo, anteriores.get(campo))
        dados[campo] = "" if valor is None else str(valor).strip()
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
    datas_alteradas = any(dados[campo] != anteriores.get(campo)
                          for campo in ("nascimento", "data_notificacao"))
    if datas_alteradas and nascimento_posterior(dados["nascimento"], dados["data_notificacao"]):
        raise ValueError(AVISO_NASCIMENTO)
    lat, lon = dados["latitude"], dados["longitude"]
    coordenadas = ponto(lat, lon)
    if (lat or lon) and not coordenadas:
        raise ValueError("Informe latitude e longitude válidas juntas.")
    dados["latitude"], dados["longitude"] = coordenadas or (None, None)
    if any(len(v) > (8000 if k == "observacoes" else 500) for k, v in dados.items() if isinstance(v, str)):
        raise ValueError("Um dos campos excede o tamanho permitido.")

    localidade_id = str(valores.get("id_localidade", anteriores.get("id_localidade")) or "").strip()
    localidade = None
    if localidade_id:
        if not localidade_id.isascii() or not localidade_id.isdecimal() or len(localidade_id) > 9:
            raise ValueError("Selecione uma localidade cadastrada.")
        localidade = conn.execute("SELECT nome FROM localidades WHERE id_localidade=?", (int(localidade_id),)).fetchone()
        if not localidade:
            raise ValueError("Selecione uma localidade cadastrada.")
    dados["id_localidade"] = int(localidade_id) if localidade else None
    unidade = dados["unidade"]
    if unidade:
        canonica = ubs_canonica(unidade)
        if not canonica and (not anterior or anterior["unidade"] != unidade):
            raise ValueError("Selecione uma UBS de referência do cadastro territorial.")
        dados["unidade"] = canonica or unidade
    elif localidade and not anterior:
        dados["unidade"] = ubs_canonica(localidade["nome"])
    esperada = ubs_canonica(localidade["nome"]) if localidade else ""
    divergencia = bool(esperada and ubs_canonica(dados["unidade"]) and dados["unidade"] != esperada)
    mesma_referencia = (dados["id_localidade"] == anteriores.get("id_localidade")
                        and dados["unidade"] == anteriores.get("unidade"))
    confirmacao_anterior = anteriores.get("ubs_divergencia_confirmada") if mesma_referencia else 0
    confirmacao = valores.get("ubs_divergencia_confirmada", str(confirmacao_anterior))
    dados["ubs_divergencia_confirmada"] = int(divergencia and confirmacao == "1")
    identidade = (dados["ano"], dados["notificacao"])
    if not anterior or identidade != (anterior["ano"], anterior["notificacao"]):
        origem = anteriores.get("notificacao_origem")
        ano_origem = geovsatt_dengue.ANO_CARGA_GERAL
        espelho_proprio = f"{ano_origem}:{origem}" if anteriores.get("importado") and origem else ""
        outra_ficha = conn.execute(
            "SELECT 1 FROM pacientes_dengue WHERE ano=? AND notificacao=? AND chave<>?",
            (*identidade, chave or ""),
        ).fetchone()
        outro_espelho = conn.execute(
            "SELECT 1 FROM geovsatt_dengue WHERE ano=? AND notificacao=? AND chave<>?",
            (*identidade, espelho_proprio),
        ).fetchone()
        if outra_ficha or outro_espelho:
            raise ValueError("Esse número já consta neste ano. Consulte o registro existente.")
    if anterior:
        campos_derivados = {"ano", "ubs_divergencia_confirmada"}
        dados = {campo: valor for campo, valor in dados.items()
                 if campo in valores or campo in campos_derivados}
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
        if bloqueio_realizado_sem_data(dados):
            alertas.append(AVISO_BLOQUEIO_SEM_DATA)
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
