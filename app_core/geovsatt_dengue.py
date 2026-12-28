"""Consulta territorial de dengue e compatibilidade com o espelho histórico."""

from collections import defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import re

from app_core import db, registro_geografico as rg
from app_core.geovsatt_enderecos import ensure_schema, ponto


# Por contrato, a única carga que cria fichas a partir do espelho é a Geral de 2026.
ANO_CARGA_GERAL = 2026

ANO = re.compile(r"20[0-9]{2}")
RESULTADO_A_REVISAR = "Resultado a revisar"
COLUNAS = ("chave", "ano", "notificacao", "data_notificacao", "data_bloqueio", "origem",
           "unidade", "resultado", "endereco", "latitude", "longitude", "conflito")


def _data(texto):
    for formato in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, formato).date().isoformat()
        except ValueError:
            continue
    return None


def _notificacao(texto):
    texto = re.sub(r"[.,]0+$", "", texto)
    if re.fullmatch(r"[0-9]{1,30}", texto):
        return texto.lstrip("0") or None
    return None


def ler_registros(abas):
    grupos = defaultdict(list)
    for ano, linhas in abas.items():
        if not linhas or not ANO.fullmatch(ano):
            raise ValueError("A leitura de uma aba anual está incompleta.")
        campos = {rg._norm(campo): i for i, campo in enumerate(linhas[0]) if str(campo).strip()}
        numero = next((campo for campo in campos if re.fullmatch(r"n[oaº°.]?\s*(?:da )?notificacao", campo)), "")
        if not all(k in campos for k in ("data notificacao", "endereco", "resultado", numero)):
            raise ValueError(f"Cabeçalho da aba {ano} fora do formato esperado.")
        for linha in linhas[1:]:
            def campo(nome):
                indice = campos.get(nome, -1)
                valor = str(linha[indice]).strip() if 0 <= indice < len(linha) else ""
                return "" if valor in {"#REF!", "#N/A", "#VALUE!", "#ERROR!"} else valor

            nome, raw_id = campo("nome"), campo(numero)
            if not nome and not raw_id:
                continue
            notificacao = _notificacao(raw_id)
            endereco = campo("endereco")
            data = _data(campo("data notificacao"))
            # A latitude copiada de um par pode vir com a vírgula separadora.
            coords = ponto(campo("latitude").removesuffix(","), campo("longitude").removesuffix(","))
            preliminar = notificacao is None or data is None or data[:4] != ano
            chave = f"{ano}:{notificacao}" if notificacao else (
                f"{ano}:sem-numero:{sha256(repr((nome, endereco, data)).encode()).hexdigest()[:20]}")
            grupos[chave].append({
                "chave": chave, "ano": int(ano), "notificacao": notificacao or "",
                "data_notificacao": data, "data_bloqueio": _data(campo("data bloqueio")),
                "origem": campo("unidade notificadora"), "unidade": campo("unidade de referencia"),
                "resultado": campo("resultado"), "endereco": endereco, "coordenadas": coords,
                "nome": nome, "conflito": preliminar,
            })
    registros = []
    for linhas in grupos.values():
        mesclado = linhas[0].copy()
        conflito = any(linha["conflito"] for linha in linhas)
        for campo in ("data_notificacao", "data_bloqueio", "unidade", "origem", "resultado",
                      "endereco", "coordenadas", "nome"):
            valores = {rg._norm(valor) if isinstance(valor, str) else valor: valor
                       for linha in linhas if (valor := linha[campo])}
            if len(valores) > 1:
                conflito = True
                mesclado[campo] = None
            elif valores:
                mesclado[campo] = next(iter(valores.values()))
        lat, lon = mesclado.pop("coordenadas") or (None, None)
        mesclado.pop("nome")
        registros.append(mesclado | {"conflito": int(conflito), "latitude": lat, "longitude": lon})
    return registros


def sincronizar(target, config, *, carregar):
    """Reproduz um espelho histórico a partir de dados fornecidos pelo chamador."""
    iniciado = datetime.now(timezone.utc).isoformat()
    registros = ler_registros(carregar(config))
    anos = {row["ano"] for row in registros}
    if not registros or not {2025, 2026}.issubset(anos):
        raise ValueError("Uma aba geral ficou sem registros. O último espelho foi preservado.")
    conn = db.connect(target)
    try:
        if db.is_sqlite(target):
            conn.execute("BEGIN IMMEDIATE")
        ensure_schema(conn)
        if not db.is_sqlite(target):
            conn.execute("LOCK TABLE geovsatt_dengue_sync IN EXCLUSIVE MODE")
        ultimo = conn.execute("SELECT * FROM geovsatt_dengue_sync WHERE id = 1").fetchone()
        if ultimo and ultimo["sincronizado_em"] >= iniciado:
            return {"total": ultimo["total"], "sincronizado_em": ultimo["sincronizado_em"]}
        ativos = {row["ano"] for row in conn.execute("SELECT DISTINCT ano FROM geovsatt_dengue WHERE ativo=1")}
        if ativos - anos:
            raise ValueError("Uma aba anual publicada está ausente. O último espelho foi preservado.")
        conn.execute("UPDATE geovsatt_dengue SET ativo=0 WHERE ativo=1")
        update = ", ".join(f"{coluna}=excluded.{coluna}" for coluna in COLUNAS if coluna != "chave")
        sql = f"""INSERT INTO geovsatt_dengue ({', '.join(COLUNAS)}, ativo)
                   VALUES ({', '.join('?' for _ in COLUNAS)}, 1)
                   ON CONFLICT (chave) DO UPDATE SET {update}, ativo=1"""
        conn.executemany(sql, [tuple(row[coluna] for coluna in COLUNAS) for row in registros])
        agora = datetime.now(timezone.utc).isoformat()
        conn.execute("""INSERT INTO geovsatt_dengue_sync (id, sincronizado_em,total) VALUES (1,?,?)
                        ON CONFLICT (id) DO UPDATE SET sincronizado_em=excluded.sincronizado_em,total=excluded.total""",
                     (agora, len(registros)))
        conn.commit()
        return {"total": len(registros), "sincronizado_em": agora}
    finally:
        conn.close()


def estado(target):
    conn = db.connect(target)
    try:
        if not db.table_exists(conn, "geovsatt_dengue_sync"):
            return None
        row = conn.execute("SELECT sincronizado_em,total FROM geovsatt_dengue_sync WHERE id=1").fetchone()
        return db.serialize_row(row) if row else None
    finally:
        conn.close()


def casos(target, chave=None):
    conn = db.connect(target)
    try:
        if not db.table_exists(conn, "geovsatt_dengue"):
            return []
        colunas = ", ".join(COLUNAS[:-1])
        consulta = f"""
            SELECT {colunas}, conflito, 0 AS cadastro_interno, 0 AS cadastro_manual,
                   NULL AS localidade_confirmada
              FROM geovsatt_dengue e WHERE ativo=1
        """
        if db.table_exists(conn, "pacientes_dengue"):
            consulta += f"""
                AND NOT EXISTS (
                    SELECT 1 FROM pacientes_dengue p
                     WHERE p.importado=1 AND e.ano={ANO_CARGA_GERAL}
                       AND p.notificacao_origem=e.notificacao AND e.notificacao<>''
                       AND e.chave=(CAST(e.ano AS TEXT) || ':' || e.notificacao)
                )
                UNION ALL
                SELECT {colunas}, CASE WHEN EXISTS (
                    SELECT 1 FROM pacientes_dengue outro WHERE outro.chave<>p.chave
                       AND outro.ano=p.ano AND outro.notificacao=p.notificacao
                ) THEN 1 ELSE 0 END AS conflito, 1 AS cadastro_interno,
                    CASE WHEN p.importado=0 THEN 1 ELSE 0 END AS cadastro_manual,
                    (SELECT l.nome FROM localidades l WHERE l.id_localidade=p.id_localidade) AS localidade_confirmada
                FROM pacientes_dengue p
            """
        condicao, parametros = ("WHERE chave=?", (chave,)) if chave else ("", ())
        return [db.serialize_row(row) for row in conn.execute(f"""
            WITH casos AS ({consulta})
            SELECT c.*, EXISTS (
                SELECT 1 FROM casos outro
                 WHERE c.notificacao<>'' AND c.ano=outro.ano AND c.notificacao=outro.notificacao
                   AND ((c.cadastro_manual=1 AND outro.cadastro_interno=0)
                     OR (c.cadastro_interno=0 AND outro.cadastro_manual=1))
            ) AS identidade_a_revisar
            FROM casos c {condicao} ORDER BY data_notificacao DESC, notificacao
        """, parametros)]
    finally:
        conn.close()


def situacao(resultado):
    valor = rg._norm(resultado)
    if re.match(r"^(?:nao reagente|negativ|descartad|nao detectad)", valor):
        # Resultado laboratorial e classificação do caso são registrados
        # juntos na planilha. Preserve a descrição original no painel.
        return "Negativo ou descartado"
    if re.match(r"^(?:positiv|reagente|confirmad|detectad)", valor):
        return "Positivo ou confirmado"
    if not valor or re.match(r"^(?:suspeit|aguard|pend|inconcl|em investig)", valor):
        return "Suspeito ou em investigação"
    return RESULTADO_A_REVISAR
