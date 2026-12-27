"""Acompanhamento da Central de Campo, com contagens e data da última conferência."""
import re
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app_core import db, formulario_revisao, setores

try:
    FUSO = ZoneInfo("America/Sao_Paulo")
except ZoneInfoNotFoundError:
    FUSO = timezone(timedelta(hours=-3))


def hoje():
    return datetime.now(FUSO).date()


def setor_ativo():
    return setores.atual() or "endemias"


def _assegurar_tabela(conn):
    if conn.backend == "postgresql":
        return
    conn.execute('''CREATE TABLE IF NOT EXISTS campo_acompanhamento (
        id_usuario INTEGER NOT NULL, setor TEXT NOT NULL, comunicado_em TEXT NOT NULL,
        versao TEXT NOT NULL, pendentes INTEGER NOT NULL, rascunhos INTEGER NOT NULL,
        PRIMARY KEY (id_usuario, setor)
    )''')


def comunicar(target, usuario, fase):
    if (not isinstance(fase, dict) or type(fase.get("usuario")) is not int
            or fase["usuario"] != usuario["id_usuario"]):
        raise ValueError("Reabra a Central na mesma conta.")
    versao = fase.get("versao")
    pendentes, rascunhos = fase.get("pendentes"), fase.get("rascunhos")
    if not isinstance(versao, str) or not re.fullmatch(r"[0-9]{1,6}(?:[.][0-9]{1,6}){2}", versao):
        raise ValueError("Confira a versão da Central.")
    if any(type(valor) is not int or not 0 <= valor <= 100_000 for valor in (pendentes, rascunhos)):
        raise ValueError("Confira as pendências neste aparelho.")
    agora = datetime.now(FUSO)
    carimbo = agora.isoformat(timespec="microseconds")
    limite = (agora-timedelta(minutes=5)).isoformat(timespec="microseconds")
    with closing(db.connect(target)) as conn, conn:
        _assegurar_tabela(conn)
        conn.execute('''INSERT INTO campo_acompanhamento AS anterior
            (id_usuario,setor,comunicado_em,versao,pendentes,rascunhos) VALUES (?,?,?,?,?,?)
            ON CONFLICT (id_usuario,setor) DO UPDATE
               SET comunicado_em=excluded.comunicado_em,versao=excluded.versao,
                   pendentes=excluded.pendentes,rascunhos=excluded.rascunhos
            WHERE anterior.comunicado_em < excluded.comunicado_em
              AND (anterior.comunicado_em <= ? OR anterior.versao <> excluded.versao
                   OR anterior.pendentes <> excluded.pendentes OR anterior.rascunhos <> excluded.rascunhos)
        ''', (usuario["id_usuario"], setor_ativo(), carimbo, versao, pendentes, rascunhos, limite))


def _recebimentos(conn, usuario, dia, *, titular=False):
    tipos = [tipo for tipo in formulario_revisao.tipos(usuario) if tipo != "kobo_LARVAS"]
    if not tipos or not db.table_exists(conn, "formularios"):
        return {}
    inicio = datetime.combine(dia, time.min).isoformat()
    fim = datetime.combine(dia+timedelta(days=1), time.min).isoformat()
    marcas = ",".join("?" for _ in tipos)
    escopo = " AND usuario_id=?" if titular else ""
    params = (inicio, fim, *tipos, *((usuario["id_usuario"],) if titular else ()))
    rows = conn.execute(f'''SELECT usuario_id, COUNT(*) AS recebidos,
            SUM(CASE WHEN status IN ('enviado','em_revisao','aprovado','devolvido')
                AND NOT (tipo_formulario='kobo_PE_CADASTRO' AND status='aprovado')
                THEN 1 ELSE 0 END) AS revisao,
            SUM(CASE WHEN status='oficializado' THEN 1 ELSE 0 END) AS registrados
        FROM formularios
        WHERE enviado_em >= ? AND enviado_em < ? AND tipo_formulario IN ({marcas})
          AND status <> 'rascunho'{escopo} GROUP BY usuario_id''', params)
    return {r["usuario_id"]: dict(r) for r in rows}


def recebidos_no_dia(target, usuario, dia):
    with closing(db.connect(target)) as conn:
        return _recebimentos(conn, usuario, dia, titular=True).get(usuario["id_usuario"], {}).get("recebidos", 0)


def painel(target, usuario, dia: date):
    with closing(db.connect(target)) as conn:
        recebidos = _recebimentos(conn, usuario, dia)
        setor = setor_ativo()
        comunicados = {}
        if db.table_exists(conn, "campo_acompanhamento"):
            comunicados = {r["id_usuario"]: dict(r) for r in conn.execute(
                "SELECT * FROM campo_acompanhamento WHERE setor=?", (setor,))}
        contas = conn.execute('''SELECT u.id_usuario, COALESCE(a.nome,u.nome,u.usuario) AS nome,
                u.usuario AS conta, u.id_agente, u.ativo
            FROM usuarios u LEFT JOIN agentes a ON a.id_agente=u.id_agente
            WHERE COALESCE(u.somente_laboratorio,0)=0
                AND u.nivel IN ('usuario','operador','admin','superadmin')
                AND (u.setor=? OR u.nivel IN ('admin','superadmin'))
            ORDER BY nome, u.id_usuario''', (setor,))
        linhas = []
        for conta in contas:
            ident = conta["id_usuario"]
            if ident not in recebidos and (
                    not conta["ativo"] or (ident not in comunicados and not conta["id_agente"])):
                continue
            linhas.append({**dict(conta), **recebidos.get(ident, {}),
                           "comunicado": comunicados.get(ident)})
        return linhas
