"""Fila de bloqueios calculada sobre as leituras concluídas do laboratório."""

import hashlib
import json
from collections import defaultdict
from datetime import date, datetime

from app_core import db


INICIO_CICLO_14 = "2026-12-03"
FIM_PREVIA_2026 = "2027-01-01"


FAIXAS = {
    "verde": "Negativo",
    "amarelo": "Baixo",
    "laranja": "Médio",
    "vermelho": "Alto",
    "roxo": "Crítico",
    "sem_leitura": "Sem leitura",
}

# Ordem operacional crescente. A área 0 representa o polígono do quarteirão.
ACOES = {
    "quarteirao": (1, 0, "Orientação preventiva e monitoramento no quarteirão"),
    "amarelo": (2, 100, "Positividade recorrente · orientação preventiva em 100 m"),
    "laranja": (3, 0, "Busca ativa e visita casa a casa · bloqueio no quarteirão"),
    "subida_laranja": (3, 100, "Busca ativa no quarteirão e manutenção da ação amarela em 100 m"),
    "laranja_recorrente": (4, 150, "Reincidência laranja · busca ativa e bloqueio em 150 m"),
    "vermelho": (5, 200, "Intervenção prioritária em 200 m e avaliação de tratamento focal"),
    "vermelho_recorrente": (6, 200, "Reincidência vermelha · 200 m e indicação de tratamento perifocal"),
    "roxo": (7, 300, "Prioridade imediata · mutirão em 300 m e indicação de tratamento perifocal"),
}


def ensure_sqlite_schema(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS ovitrampas_risco_acompanhamento (
            id_item INTEGER PRIMARY KEY REFERENCES ovitrampas_laboratorio_itens(id_item),
            situacao TEXT NOT NULL CHECK (situacao IN ('em_andamento', 'concluida')),
            acao TEXT NOT NULL,
            revisao TEXT,
            atualizado_por INTEGER REFERENCES usuarios(id_usuario),
            atualizado_em TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_ovi_lab_itens_armadilha
            ON ovitrampas_laboratorio_itens (ovitrampa_id);
    """)


def faixa(ovos):
    if ovos is None:
        return "sem_leitura"
    if ovos == 0:
        return "verde"
    if ovos <= 24:
        return "amarelo"
    if ovos <= 50:
        return "laranja"
    return "vermelho" if ovos <= 99 else "roxo"


def _mesmo_ciclo(leitura, anterior):
    ciclo = (leitura["ciclo"] or "").strip().casefold()
    return (
        bool(ciclo) and leitura["id_grupo"] is not None
        and leitura["id_grupo"] == anterior.get("id_grupo")
        and ciclo == (anterior.get("ciclo") or "").strip().casefold()
        and leitura["instalacao"] == anterior.get("instalacao")
        and (leitura["instalacao"] is not None or leitura["data"][:4] == anterior.get("data", "")[:4])
    )


def acao_para(leitura, anterior):
    atual = faixa(leitura["ovos"])
    anterior = anterior or {}
    previa = faixa(anterior.get("ovos"))
    if atual == "amarelo":
        recorrente = (anterior.get("ovos") or 0) > 0 and _mesmo_ciclo(leitura, anterior)
        return "amarelo" if recorrente else "quarteirao"
    if atual == "laranja":
        return {
            "laranja": "laranja_recorrente",
            "amarelo": "subida_laranja",
        }.get(previa, "laranja")
    if atual == "vermelho":
        return "vermelho_recorrente" if previa == "vermelho" and _mesmo_ciclo(leitura, anterior) else "vermelho"
    return "roxo" if atual == "roxo" else None


def _leituras(conn, ovitrampa_id, hoje):
    filtro = "AND i.ovitrampa_id = ?" if ovitrampa_id is not None else ""
    args = (hoje,) if ovitrampa_id is None else (hoje, ovitrampa_id)
    return conn.execute(f"""
        WITH leituras AS (
            SELECT i.id_item, i.ovitrampa_id, i.ocorrencia,
                   CASE WHEN l.status IN ('concluido','enviado_conta_ovos')
                             AND (i.atualizado_em IS NOT NULL OR i.ovos > 0
                                  OR COALESCE(i.ocorrencia,0) NOT IN (2,3,4,5,6))
                        THEN i.ovos ELSE NULL END AS ovos,
                   CAST(l.data_movimento AS TEXT) AS data,
                   l.status, l.ciclo, e.id_grupo,
                   COALESCE(i.localidade, a.localidade) AS localidade,
                   a.localidade AS localidade_cadastro, a.quarteirao, a.latitude, a.longitude,
                   ROW_NUMBER() OVER (
                       PARTITION BY i.ovitrampa_id, l.data_movimento
                       ORDER BY CASE l.status WHEN 'enviado_conta_ovos' THEN 2
                                              WHEN 'concluido' THEN 1 ELSE 0 END DESC,
                                l.atualizado_em DESC, i.id_item DESC
                   ) AS ordem
              FROM ovitrampas_laboratorio_itens i
              JOIN ovitrampas_laboratorio_lotes l ON l.id_lote = i.id_lote
              JOIN ovitrampas_calendario_eventos e ON e.id_evento = l.id_evento
              JOIN ovitrampas_armadilhas a ON a.ovitrampa_id = i.ovitrampa_id
             WHERE l.data_movimento <= ? {filtro}
        )
        SELECT *, (
            SELECT MAX(CAST(e.data AS TEXT)) FROM ovitrampas_calendario_eventos e
             WHERE e.id_grupo = leituras.id_grupo AND e.movimento = 'instalacao'
               AND CAST(e.data AS TEXT) <= leituras.data
        ) AS instalacao
          FROM leituras WHERE ordem = 1
         ORDER BY ovitrampa_id, data, id_item
    """, args)


def _posicao(leitura):
    mesma_localidade = (leitura["localidade"] or "").strip().casefold() == (
        leitura["localidade_cadastro"] or ""
    ).strip().casefold()
    return {campo: leitura[campo] if mesma_localidade else None
            for campo in ("quarteirao", "latitude", "longitude")}


def _instantaneo(leitura, anterior, codigo):
    prioridade, raio, descricao = ACOES[codigo]
    return {
        "id_item": leitura["id_item"], "ovitrampa_id": leitura["ovitrampa_id"],
        "data": leitura["data"], "ovos": leitura["ovos"], "ciclo": leitura["ciclo"],
        "ovos_anteriores": anterior.get("ovos") if anterior else None,
        "data_anterior": anterior.get("data") if anterior else None,
        "localidade": leitura["localidade"],
        **_posicao(leitura),
        "codigo": codigo, "prioridade": prioridade, "raio": raio, "descricao": descricao,
    }


def _territorio(acao):
    return tuple(acao[campo] for campo in ("localidade", "quarteirao", "latitude", "longitude"))


def _ordem(acao):
    return acao["prioridade"], acao["data"], acao["id_item"]


def _resumo(conn, ovitrampa_id=None):
    hoje = date.today().isoformat()
    previa_encerrada = hoje >= FIM_PREVIA_2026
    anteriores = {}
    penultimas = {}
    acoes = defaultdict(dict)
    estados = defaultdict(dict)
    for leitura in _leituras(conn, ovitrampa_id, hoje):
        leitura = dict(leitura)
        armadilha = leitura["ovitrampa_id"]
        anterior = anteriores.get(armadilha)
        if leitura["data"] >= INICIO_CICLO_14:
            referencia = anterior if anterior and anterior["data"] >= INICIO_CICLO_14 else None
            codigo = acao_para(leitura, referencia)
            if codigo:
                acoes[armadilha][leitura["id_item"]] = _instantaneo(leitura, referencia, codigo)
        penultimas[armadilha] = anterior
        anteriores[armadilha] = leitura

    sql = """
        SELECT s.*, i.ovitrampa_id, u.nome AS responsavel
          FROM ovitrampas_risco_acompanhamento s
          JOIN ovitrampas_laboratorio_itens i ON i.id_item = s.id_item
          LEFT JOIN usuarios u ON u.id_usuario = s.atualizado_por
    """
    args = ()
    if ovitrampa_id is not None:
        sql += " WHERE i.ovitrampa_id = ?"
        args = (ovitrampa_id,)
    for estado in conn.execute(sql, args):
        estado = dict(estado)
        estado["acao"] = json.loads(estado["acao"])
        acao = estado["acao"]
        if acao["codigo"] == "laranja" and acao["raio"] is None:
            # As ações registradas antes do ajuste também podem abrir a folha.
            _, acao["raio"], acao["descricao"] = ACOES["laranja"]
        estados[estado["ovitrampa_id"]][estado["id_item"]] = estado

    filas = []
    for armadilha, leitura in anteriores.items():
        pendentes, historico = [], []
        atuais = acoes[armadilha]
        acompanhamentos = estados[armadilha]
        if leitura["data"] < INICIO_CICLO_14 and not acompanhamentos:
            continue
        revisoes = {}
        for id_item in atuais.keys() | acompanhamentos.keys():
            nova = atuais.get(id_item)
            estado = acompanhamentos.get(id_item)
            origem = estado["acao"] if estado else nova
            nova_acao = estado and nova and (
                nova["prioridade"] > origem["prioridade"] or _territorio(nova) != _territorio(origem)
            )
            if previa_encerrada and origem["data"] < FIM_PREVIA_2026:
                if estado and estado["situacao"] == "concluida":
                    historico.append(origem | {
                        "situacao": "concluida", "revisar": False,
                        "responsavel": estado["responsavel"], "atualizado_em": estado["atualizado_em"],
                    })
                    if nova_acao:
                        historico.append(nova | {"situacao": "arquivada", "revisar": False})
                else:
                    arquivada = (nova if nova_acao else origem) | {"situacao": "arquivada", "revisar": False}
                    if estado and not nova_acao:
                        arquivada.update(responsavel=estado["responsavel"], atualizado_em=estado["atualizado_em"])
                    historico.append(arquivada)
                continue
            if not estado:
                pendentes.append(nova | {"situacao": "pendente"})
                continue
            original = estado["acao"]
            revisoes[id_item] = _versao(nova, {})
            mudou = nova != original and estado["revisao"] != revisoes[id_item]
            registrada = original | {
                "situacao": estado["situacao"], "revisar": mudou,
                "responsavel": estado["responsavel"], "atualizado_em": estado["atualizado_em"],
            }
            historico.append(registrada)
            if nova_acao:
                pendentes.append(nova | {"situacao": "pendente", "revisar": True})
            elif estado["situacao"] == "em_andamento":
                pendentes.append(registrada)
        principal = max(pendentes, default=None, key=_ordem)
        historico.sort(key=_ordem, reverse=True)
        itens_pendentes = {acao["id_item"] for acao in pendentes}
        revisaveis = [
            acao["id_item"] for acao in historico
            if acao["revisar"] and acao["situacao"] == "concluida" and acao["id_item"] not in itens_pendentes
        ]
        anterior = penultimas[armadilha]
        filas.append({
            "ovitrampa_id": armadilha, "faixa": faixa(leitura["ovos"]),
            "ovos": leitura["ovos"], "data": leitura["data"], "ciclo": leitura["ciclo"],
            "ovos_anteriores": anterior["ovos"] if anterior else None,
            "data_anterior": anterior["data"] if anterior else None,
            "localidade": leitura["localidade"], "quarteirao": leitura["quarteirao"],
            "posicao": _posicao(leitura),
            "ocorrencia": leitura["ocorrencia"], "status_leitura": leitura["status"],
            "acao": principal, "pendentes": pendentes, "historico": historico,
            "revisar": any(acao["revisar"] for acao in historico),
            "revisoes": revisoes,
            "revisaveis": revisaveis,
            "versao": _versao({"acoes": atuais, "previa_encerrada": previa_encerrada}, acompanhamentos),
        })
    return sorted(filas, key=lambda fila: (
        -(fila["acao"]["prioridade"] if fila["acao"] else 0),
        not fila["revisar"],
        -date.fromisoformat(fila["data"]).toordinal(),
        fila["ovitrampa_id"],
    ))


def _versao(acoes, estados):
    return hashlib.sha256(json.dumps([acoes, estados], sort_keys=True, default=str).encode()).hexdigest()


def listar(target):
    conn = db.connect(target)
    try:
        return _resumo(conn)
    finally:
        conn.close()


def consultar_acao(target, ovitrampa_id, id_item, *, historico=None):
    conn = db.connect(target)
    try:
        for fila in _resumo(conn, ovitrampa_id):
            for acao in fila["historico"] if historico else fila["pendentes"]:
                if historico and (acao["situacao"] == "arquivada") != (historico == "arquivada"):
                    continue
                if acao["id_item"] == id_item and acao["raio"] is not None:
                    return acao
        return None
    finally:
        conn.close()


def atualizar(target, ovitrampa_id, situacao, versao, usuario):
    if not isinstance(situacao, str) or situacao not in {"em_andamento", "concluida", "revisada"}:
        raise ValueError("Selecione uma situação válida.")
    conn = db.connect(target)
    try:
        if db.is_sqlite(target):
            conn.execute("BEGIN IMMEDIATE")
        else:
            conn.execute("SELECT pg_advisory_xact_lock(84521, hashtext(?))", (ovitrampa_id,))
        filas = _resumo(conn, ovitrampa_id)
        if not filas or filas[0]["versao"] != versao:
            raise ValueError("A fila mudou. Atualize a aba antes de registrar a ação.")
        fila = filas[0]
        agora = datetime.now().isoformat(timespec="seconds")
        if situacao == "revisada":
            # Uma correção que criou ação mais urgente continua pendente.
            if not fila["revisaveis"]:
                raise ValueError("Esta armadilha não tem ação concluída para revisar.")
            for id_item in fila["revisaveis"]:
                conn.execute("""
                    UPDATE ovitrampas_risco_acompanhamento SET revisao = ? WHERE id_item = ?
                """, (fila["revisoes"][id_item], id_item))
        elif fila["acao"]:
            principal = fila["acao"]
            for acao in fila["pendentes"]:
                if _territorio(acao) != _territorio(principal):
                    continue
                dados = {k: v for k, v in acao.items() if k not in (
                    "situacao", "revisar", "responsavel", "atualizado_em",
                )}
                conn.execute("""
                    INSERT INTO ovitrampas_risco_acompanhamento
                        (id_item, situacao, acao, revisao, atualizado_por, atualizado_em)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT (id_item) DO UPDATE SET
                        situacao = excluded.situacao, acao = excluded.acao, revisao = excluded.revisao,
                        atualizado_por = excluded.atualizado_por, atualizado_em = excluded.atualizado_em
                """, (acao["id_item"], situacao, json.dumps(dados), fila["revisoes"].get(acao["id_item"]),
                      usuario["id_usuario"], agora))
        else:
            raise ValueError("Esta armadilha não tem ação pendente.")
        conn.commit()
    finally:
        conn.close()
