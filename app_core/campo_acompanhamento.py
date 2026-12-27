"""Acompanhamento da Central de Campo, com contagens e data da última conferência."""
import re
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app_core import db, formulario_revisao, setores
from app_core.version import APP_VERSION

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
    if db.table_exists(conn, "campo_acompanhamento"):
        if any(r[1] == "aparelho" for r in conn.execute("PRAGMA table_info(campo_acompanhamento)")):
            return
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("ALTER TABLE campo_acompanhamento RENAME TO campo_anterior")
    conn.execute('''CREATE TABLE IF NOT EXISTS campo_acompanhamento (
        id_usuario INTEGER NOT NULL, setor TEXT NOT NULL, comunicado_em TEXT NOT NULL,
        versao TEXT NOT NULL, pendentes INTEGER NOT NULL, rascunhos INTEGER NOT NULL,
        aparelho TEXT NOT NULL DEFAULT '', falhas INTEGER, pendente_desde TEXT, ultimo_envio TEXT, sincronizado_em TEXT,
        PRIMARY KEY (id_usuario, setor, aparelho)
    )''')
    if db.table_exists(conn, "campo_anterior"):
        conn.execute('''INSERT INTO campo_acompanhamento
            (id_usuario,setor,comunicado_em,versao,pendentes,rascunhos)
            SELECT id_usuario,setor,comunicado_em,versao,pendentes,rascunhos FROM campo_anterior''')
        conn.execute("DROP TABLE campo_anterior")


def _instante(valor, agora):
    if valor is None:
        return None
    if type(valor) is not int or not 0 < valor < 4102444800000:
        raise ValueError("Confira o horário do aparelho.")
    return min(datetime.fromtimestamp(valor/1000, FUSO), agora).isoformat(timespec="seconds")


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
    aparelho = fase.get("aparelho", "")
    if not isinstance(aparelho, str) or (aparelho and not re.fullmatch(r"[0-9a-f]{32}", aparelho)):
        raise ValueError("Confira a identificação do aparelho.")
    falhas = fase.get("falhas")
    if falhas is not None and (type(falhas) is not int or not 0 <= falhas <= pendentes):
        raise ValueError("Confira os envios com falha.")
    agora = datetime.now(FUSO)
    envio = _instante(fase.get("ultimo_envio"), agora)
    desde = _instante(fase.get("pendente_desde"), agora) if pendentes else None
    with closing(db.connect(target)) as conn, conn:
        _assegurar_tabela(conn)
        conn.execute("""INSERT INTO campo_acompanhamento AS anterior
            (id_usuario,setor,aparelho,comunicado_em,versao,pendentes,rascunhos,falhas,pendente_desde,ultimo_envio,sincronizado_em)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT (id_usuario,setor,aparelho) DO UPDATE
               SET comunicado_em=excluded.comunicado_em,versao=excluded.versao,
                   pendentes=excluded.pendentes,rascunhos=excluded.rascunhos,falhas=excluded.falhas,
                   pendente_desde=excluded.pendente_desde,
                   sincronizado_em=COALESCE(excluded.sincronizado_em,anterior.sincronizado_em),
                   ultimo_envio=COALESCE(excluded.ultimo_envio,anterior.ultimo_envio)
            WHERE anterior.comunicado_em < excluded.comunicado_em
        """, (usuario["id_usuario"], setor_ativo(), aparelho, agora.isoformat(timespec="microseconds"),
              versao, pendentes, rascunhos, falhas, desde, envio, agora.isoformat() if aparelho and not pendentes else None))


def _situacao(row, agora):
    item = {"aparelho": "", "falhas": None, "pendente_desde": None, "ultimo_envio": None,
            "sincronizado_em": None, **dict(row)}
    alertas = []
    limite = agora - timedelta(hours=24)
    if datetime.fromisoformat(item["comunicado_em"]) <= limite:
        alertas.append("Sem comunicação há 24 h ou mais")
    if item["pendente_desde"] and datetime.fromisoformat(item["pendente_desde"]) <= limite:
        alertas.append("Fila há 24 h ou mais")
    if item["falhas"]:
        alertas.append(f'Envios com falha · {item["falhas"]}')
    if tuple(map(int, item["versao"].split("."))) < tuple(map(int, APP_VERSION.split("."))):
        alertas.append("Atualização disponível")
    return {**item, "alertas": alertas}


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
            agora = datetime.now(FUSO)
            for item in conn.execute("""SELECT * FROM campo_acompanhamento
                    WHERE setor=? ORDER BY comunicado_em DESC""", (setor,)):
                comunicados.setdefault(item["id_usuario"], []).append(_situacao(item, agora))
        contas = conn.execute('''SELECT u.id_usuario, COALESCE(a.nome,u.nome,u.usuario) AS nome,
                u.usuario AS conta, u.id_agente, u.ativo
            FROM usuarios u LEFT JOIN agentes a ON a.id_agente=u.id_agente
            WHERE COALESCE(u.somente_laboratorio,0)=0
                AND u.nivel IN ('usuario','operador','admin','superadmin')
                AND (u.setor=? OR u.nivel IN ('admin','superadmin'))
            ORDER BY nome, u.id_usuario''', (setor,))
        grupos = {}
        for conta in contas:
            ident = conta["id_usuario"]
            if ident not in recebidos and (
                    not conta["ativo"] or (ident not in comunicados and not conta["id_agente"])):
                continue
            chave = ("agente", conta["id_agente"]) if conta["id_agente"] else ("conta", ident)
            linha = grupos.setdefault(chave, {
                "nome": conta["nome"], "contas": [], "aparelhos": [], "pendentes": 0,
                "rascunhos": 0, "recebidos": 0, "revisao": 0, "registrados": 0, "alertas": False,
            })
            linha["contas"].append(conta["conta"])
            for campo in ("recebidos", "revisao", "registrados"):
                linha[campo] += recebidos.get(ident, {}).get(campo, 0)
            aparelhos = comunicados.get(ident, [])
            identificados = any(a["aparelho"] for a in aparelhos)
            for item in aparelhos:
                # O informe antigo pode ser do mesmo navegador já atualizado.
                separado = identificados and not item["aparelho"]
                if not separado:
                    linha["pendentes"] += item["pendentes"]
                    linha["rascunhos"] += item["rascunhos"]
                if item["alertas"] and (not separado or item["pendentes"]):
                    linha["alertas"] = True
                linha["aparelhos"].append({**item, "conta": conta["conta"], "separado": separado})
        return list(grupos.values())
