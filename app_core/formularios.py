"""Hub de formulários internos (captura em campo + revisão/oficialização).

O primeiro formulário é a atualização de Registro Geográfico (RG). A tabela
``formularios`` é genérica: guarda o rascunho de qualquer formulário; a
aplicação do dado aprovado fica em cada módulo específico (ex.: o RG chama
``registro_geografico.salvar_quarteirao``).
"""

import json
import hashlib
from datetime import datetime

from app_core import db as db_core
from app_core import campo_protocolo


TABLE = "formularios"

STATUS_RASCUNHO = "rascunho"
STATUS_ENVIADO = "enviado"
STATUS_EM_REVISAO = "em_revisao"
STATUS_APROVADO = "aprovado"
STATUS_OFICIALIZADO = "oficializado"
STATUS_DEVOLVIDO = "devolvido"

STATUS_VALIDOS = (
    STATUS_RASCUNHO,
    STATUS_ENVIADO,
    STATUS_EM_REVISAO,
    STATUS_APROVADO,
    STATUS_OFICIALIZADO,
    STATUS_DEVOLVIDO,
)

# Registro dos formulários disponíveis. Cada formulário futuro entra aqui.
FORMULARIOS = (
    {
        "tipo": "rg_atualizacao",
        "titulo": "Atualização de Registro Geográfico (RG)",
        "descricao": "Levantamento de campo dos imóveis de um quarteirão, do zero.",
        "href_campo": "/formularios/rg-campo",
        "href_revisao": "/formularios/rg-revisao",
        "icone": "registro_geografico.svg",
    },
)


def formulario_por_tipo(tipo):
    if isinstance(tipo,str) and tipo.startswith('kobo_'):
        from app_core.formularios_kobo import TITULOS
        code=tipo[5:]
        return {'tipo':tipo,'titulo':TITULOS[code]} if code in TITULOS else None
    return next((f for f in FORMULARIOS if f["tipo"] == tipo), None)


def _open_connection(target):
    if hasattr(target, "execute"):
        return target, False
    return db_core.connect(target), True


def _now():
    return datetime.now().isoformat(timespec="seconds")


def versao(row):
    return hashlib.sha256((row["payload_json"] + "|" + row["status"]).encode()).hexdigest()


def rascunho_apagavel(row, id_usuario):
    return (row["usuario_id"] == id_usuario and row["status"] == STATUS_RASCUNHO
            and row["enviado_em"] is None)


def ensure_schema(conn):
    if getattr(conn, "backend", "sqlite") == "postgresql":
        return
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS formularios (
            id_formulario INTEGER PRIMARY KEY AUTOINCREMENT,
            tipo_formulario TEXT NOT NULL,
            usuario_id INTEGER,
            agente_nome TEXT,
            status TEXT NOT NULL DEFAULT 'rascunho',
            payload_json TEXT NOT NULL,
            uuid_cliente TEXT UNIQUE,
            revisado_por_usuario_id INTEGER,
            revisado_por_nome TEXT,
            oficializado_por_usuario_id INTEGER,
            oficializado_por_nome TEXT,
            motivo_devolucao TEXT,
            criado_em TEXT NOT NULL,
            enviado_em TEXT,
            revisado_em TEXT,
            oficializado_em TEXT
        );
        CREATE TABLE IF NOT EXISTS formularios_edicoes (
            id_edicao INTEGER PRIMARY KEY,
            id_formulario bigint NOT NULL,
            usuario_id bigint NOT NULL,
            alterado_em text NOT NULL,
            alteracoes_json text NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_formularios_edicoes ON formularios_edicoes(id_formulario, id_edicao);
        CREATE INDEX IF NOT EXISTS idx_formularios_tipo_status
            ON formularios(tipo_formulario, status, id_formulario);
        CREATE TABLE IF NOT EXISTS formularios_rascunhos_descartados (
            uuid_cliente TEXT PRIMARY KEY
        );
        """
    )


def salvar(target, tipo, payload, usuario, uuid_cliente=None, status=STATUS_ENVIADO, *, captura=None, auditar=None):
    """Cria (ou atualiza por uuid_cliente) um formulário.

    Idempotência: se ``uuid_cliente`` já existir, atualiza payload/status e
    devolve o mesmo id — evita duplicidade ao reenviar do campo.
    """
    if formulario_por_tipo(tipo) is None:
        raise ValueError("Formulário desconhecido.")
    if status not in (STATUS_RASCUNHO, STATUS_ENVIADO):
        raise ValueError("Status inválido.")
    if not isinstance(payload, dict):
        raise ValueError("Payload inválido.")
    metadata = campo_protocolo.preparar(tipo, payload, uuid_cliente, status, captura)
    usuario = usuario or {}
    agora = _now()
    stored = dict(payload)
    if metadata:
        stored[campo_protocolo.META] = metadata
    payload_json = json.dumps(stored, ensure_ascii=False)
    agente_nome = usuario.get("nome") or usuario.get("usuario") or None

    conn, close = _open_connection(target)
    try:
        ensure_schema(conn)
        if (tipo == "rg_atualizacao" and "_base_rg" not in stored
                and payload.get("id_localidade") and payload.get("quarteirao")
                and db_core.table_exists(conn, "registro_geografico_imoveis")
                and db_core.table_exists(conn, "registro_geografico_quarteiroes")):
            from app_core.rg_formulario import versao_base
            stored["_base_rg"] = versao_base(conn, payload)
            payload_json = json.dumps(stored, ensure_ascii=False)
        if uuid_cliente:
            if getattr(conn, "backend", "sqlite") == "postgresql":
                key = int.from_bytes(hashlib.sha256(str(uuid_cliente).encode()).digest()[:8], "big", signed=True)
                conn.execute("SELECT pg_advisory_xact_lock(?)", (key,))
            else:
                conn.execute("BEGIN IMMEDIATE")
        if uuid_cliente:
            lock = " FOR UPDATE" if getattr(conn, "backend", "sqlite") == "postgresql" else ""
            existente = conn.execute(
                "SELECT id_formulario, usuario_id, status, tipo_formulario, payload_json FROM formularios WHERE uuid_cliente=?" + lock, (uuid_cliente,)
            ).fetchone()
            if existente:
                if existente["usuario_id"] != usuario.get("id_usuario"):
                    raise ValueError("Formulario indisponivel para este usuario.")
                if campo_protocolo.conferir(existente, metadata):
                    conn.commit()
                    return existente["id_formulario"]
                if existente["tipo_formulario"] != tipo or existente["status"] not in (STATUS_RASCUNHO, STATUS_ENVIADO, STATUS_DEVOLVIDO):
                    raise campo_protocolo.ConflitoCampo("Formulario em revisao ou oficializado nao pode ser sobrescrito.")
                if tipo == "rg_atualizacao":
                    anterior = json.loads(existente["payload_json"])
                    if "_base_rg" in anterior:
                        stored["_base_rg"] = anterior["_base_rg"]
                        payload_json = json.dumps(stored, ensure_ascii=False)
                estado = (STATUS_DEVOLVIDO if status == STATUS_RASCUNHO
                          and existente["status"] == STATUS_DEVOLVIDO else status)
                result = conn.execute(
                    """UPDATE formularios
                          SET payload_json=?, status=?, agente_nome=COALESCE(?, agente_nome),
                              enviado_em=COALESCE(enviado_em, ?)
                        WHERE id_formulario=? AND usuario_id=?
                          AND status IN ('rascunho','enviado','devolvido')""",
                    (payload_json, estado, agente_nome, agora if status==STATUS_ENVIADO else None, existente["id_formulario"], usuario.get("id_usuario")),
                )
                if result.rowcount != 1:
                    raise campo_protocolo.ConflitoCampo("Formulario alterado durante o envio. Recarregue e confira.")
                if auditar:
                    auditar(conn, existente["id_formulario"], metadata)
                conn.commit()
                return existente["id_formulario"]

            if str(tipo).startswith("kobo_") and conn.execute(
                "SELECT 1 FROM formularios_rascunhos_descartados WHERE uuid_cliente=?", (uuid_cliente,)
            ).fetchone():
                raise campo_protocolo.ConflitoCampo("Este rascunho foi apagado. Inicie um novo preenchimento.")

        novo_id = db_core.insert_and_get_id(
            conn,
            """INSERT INTO formularios
                (tipo_formulario, usuario_id, agente_nome, status, payload_json,
                 uuid_cliente, criado_em, enviado_em)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                tipo,
                usuario.get("id_usuario"),
                agente_nome,
                status,
                payload_json,
                uuid_cliente,
                agora,
                agora if status != STATUS_RASCUNHO else None,
            ),
            "id_formulario",
        )
        if auditar:
            auditar(conn, novo_id, metadata)
        conn.commit()
        return novo_id
    except Exception:
        conn.rollback()
        raise
    finally:
        if close:
            conn.close()


def listar(target, tipo=None, status=None, usuario=None, limite=200, mais_antigos=False):
    """Lista formulários. Usuário não-admin vê apenas os próprios."""
    conn, close = _open_connection(target)
    try:
        ensure_schema(conn)
        where, params = "WHERE 1=1", []
        if tipo:
            where += " AND tipo_formulario=?"
            params.append(tipo)
        if status:
            where += " AND status=?"
            params.append(status)
        if usuario and usuario.get("nivel") not in {"admin", "superadmin"}:
            where += " AND usuario_id=?"
            params.append(usuario.get("id_usuario"))
        rows = [
            db_core.serialize_row(r)
            for r in conn.execute(
                f"SELECT * FROM formularios {where} ORDER BY id_formulario {'ASC' if mais_antigos else 'DESC'} LIMIT ?",
                params + [int(limite)],
            )
        ]
        for row in rows:
            row["payload"] = json.loads(row["payload_json"] or "{}")
        return rows
    finally:
        if close:
            conn.close()


def obter(target, id_formulario):
    conn, close = _open_connection(target)
    try:
        if close:
            ensure_schema(conn)
        row = conn.execute(
            "SELECT * FROM formularios WHERE id_formulario=?", (id_formulario,)
        ).fetchone()
        if not row:
            return None
        item = db_core.serialize_row(row)
        item["payload"] = json.loads(item["payload_json"] or "{}")
        return item
    finally:
        if close:
            conn.close()


def revisar(target, id_formulario, payload, decisao, usuario, motivo=None, *, esperado=None,
            auditar=None, transacao_externa=False):
    """Admin corrige o payload e decide aprovar/devolver."""
    if decisao not in (STATUS_APROVADO, STATUS_DEVOLVIDO, STATUS_EM_REVISAO):
        raise ValueError("Decisão inválida.")
    if not isinstance(payload, dict):
        raise ValueError("Payload inválido.")
    usuario = usuario or {}
    conn, close = _open_connection(target)
    try:
        if not transacao_externa:
            ensure_schema(conn)
        if not transacao_externa and getattr(conn, "backend", "sqlite") != "postgresql":
            conn.execute("BEGIN IMMEDIATE")
        lock = " FOR UPDATE" if getattr(conn, "backend", "sqlite") == "postgresql" else ""
        row = conn.execute(
            "SELECT status, payload_json FROM formularios WHERE id_formulario=?" + lock, (id_formulario,)
        ).fetchone()
        if not row:
            raise ValueError("Formulário não encontrado.")
        if esperado is not None and esperado != versao(row):
            raise campo_protocolo.ConflitoCampo('O envio mudou. Reabra e confira antes de revisar.')
        if row["status"] == STATUS_OFICIALIZADO:
            raise ValueError("Formulário já oficializado.")
        if decisao == STATUS_EM_REVISAO and not esperado:
            raise ValueError("Reabra o registro antes de editar.")
        if (transacao_externa or decisao == STATUS_EM_REVISAO) and row["status"] not in (STATUS_ENVIADO, STATUS_EM_REVISAO, STATUS_APROVADO):
            raise ValueError("Aguarde o envio para revisão pelo agente.")
        reviewed = dict(payload)
        reviewed.pop("_editor", None)  # A revisão de linhas prevalece sobre o editor bruto do aparelho.
        original = json.loads(row["payload_json"] or "{}")
        if "_base_rg" in original:
            reviewed["_base_rg"] = original["_base_rg"]
        metadata = original.get(campo_protocolo.META)
        reviewed.pop(campo_protocolo.META, None)
        if metadata:
            reviewed[campo_protocolo.META] = metadata
        # Histórico restrito à gestão, na mesma transação da revisão.
        alteracoes = {}
        for campo in ("values", "repeats", "linhas", "data_atualizacao", "agentes_ids", "acompanhamento"):
            antes, depois = original.get(campo), reviewed.get(campo)
            if antes == depois:
                continue
            if isinstance(antes, dict) and isinstance(depois, dict):
                alteracoes[campo] = {k: [antes.get(k), depois.get(k)] for k in antes.keys() | depois.keys()
                                      if antes.get(k) != depois.get(k)}
            else:
                alteracoes[campo] = [antes, depois]
        if alteracoes:
            conn.execute("""INSERT INTO formularios_edicoes
                (id_formulario, usuario_id, alterado_em, alteracoes_json) VALUES (?, ?, ?, ?)""",
                (id_formulario, usuario["id_usuario"], _now(), json.dumps(alteracoes, ensure_ascii=False)))
        cur = conn.execute(
            """UPDATE formularios
                  SET payload_json=?, status=?, revisado_por_usuario_id=?,
                      revisado_por_nome=?, revisado_em=?, motivo_devolucao=?
                WHERE id_formulario=? AND status<>?""",
            (
                json.dumps(reviewed, ensure_ascii=False),
                decisao,
                usuario.get("id_usuario"),
                usuario.get("nome") or usuario.get("usuario") or None,
                _now(),
                motivo or None,
                id_formulario,
                STATUS_OFICIALIZADO,
            ),
        )
        if cur.rowcount != 1:
            raise ValueError("O formulário já foi alterado. Recarregue e confira.")
        if auditar:
            auditar(conn)
        if not transacao_externa:
            conn.commit()
        return True
    except Exception:
        if not transacao_externa:
            conn.rollback()
        raise
    finally:
        if close:
            conn.close()


def excluir(target, id_formulario):
    """Exclui um formulário ainda não oficializado."""
    conn, close = _open_connection(target)
    try:
        ensure_schema(conn)
        row = conn.execute(
            "SELECT status FROM formularios WHERE id_formulario=?", (id_formulario,)
        ).fetchone()
        if not row:
            raise ValueError("Formulário não encontrado.")
        if row["status"] == STATUS_OFICIALIZADO:
            raise ValueError("Formulário oficializado não pode ser apagado.")
        cur = conn.execute("DELETE FROM formularios WHERE id_formulario=? AND status<>?", (id_formulario, STATUS_OFICIALIZADO))
        if cur.rowcount != 1:
            raise ValueError("O formulário já foi alterado. Recarregue e confira.")
        conn.commit()
        return True
    finally:
        if close:
            conn.close()


def excluir_rascunho(target, tipo, ident, id_usuario, esperado, *, auditar):
    """Descarta um rascunho próprio que nunca entrou na fila de revisão."""
    conn, close = _open_connection(target)
    try:
        ensure_schema(conn)
        pg = getattr(conn, "backend", "sqlite") == "postgresql"
        if not pg:
            conn.execute("BEGIN IMMEDIATE")
        lock = " FOR UPDATE" if pg else ""
        row = conn.execute(
            "SELECT * FROM formularios WHERE id_formulario=? AND tipo_formulario=? AND usuario_id=?" + lock,
            (ident, tipo, id_usuario),
        ).fetchone()
        if row is None:
            conn.rollback()
            return False
        if not rascunho_apagavel(row, id_usuario) or versao(row) != esperado:
            raise campo_protocolo.ConflitoCampo("O lançamento mudou. Reabra em Meus envios antes de tentar apagar.")
        if row["uuid_cliente"]:
            conn.execute("INSERT INTO formularios_rascunhos_descartados (uuid_cliente) VALUES (?)",
                         (row["uuid_cliente"],))
        conn.execute("DELETE FROM formularios WHERE id_formulario=?", (ident,))
        auditar(conn)
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        if close:
            conn.close()


def marcar_oficializado(target, id_formulario, usuario, *, commit=True):
    """Marca o formulário como oficializado (chamado pelo módulo específico)."""
    usuario = usuario or {}
    conn, close = _open_connection(target)
    try:
        if close:
            ensure_schema(conn)
        cur = conn.execute(
            """UPDATE formularios
                  SET status=?, oficializado_por_usuario_id=?, oficializado_por_nome=?,
                      oficializado_em=?
                WHERE id_formulario=? AND status=?""",
            (
                STATUS_OFICIALIZADO,
                usuario.get("id_usuario"),
                usuario.get("nome") or usuario.get("usuario") or None,
                _now(),
                id_formulario,
                STATUS_APROVADO,
            ),
        )
        if cur.rowcount != 1:
            raise ValueError("O formulário já foi alterado. Recarregue e confira.")
        if commit:
            conn.commit()
        return True
    finally:
        if close:
            conn.close()
