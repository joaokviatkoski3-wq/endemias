"""Regras de cadastro e manutencao das contas de acesso."""

import os
from datetime import datetime

from app_core import auth
from app_core import db as db_core
from app_core import permissoes


VALID_LEVELS = tuple(permissoes.LEVEL_ORDER)
EDITABLE_FIELDS = {
    "nivel",
    "ativo",
    "acesso_laboratorio",
    "somente_laboratorio",
    "id_agente",
    "senha",
    "setor",
}


def _open_connection(target):
    if hasattr(target, "execute"):
        return target, False
    if isinstance(target, (str, bytes, os.PathLike, db_core.DatabaseTarget)):
        return db_core.connect(target), True
    raise TypeError("Destino ou conexao de banco invalido.")


def _insert_id(conn, statement, parameters):
    if getattr(conn, "backend", "sqlite") == "postgresql":
        row = conn.execute(
            statement.rstrip().rstrip(";") + " RETURNING id_usuario",
            parameters,
        ).fetchone()
        return row[0]
    return conn.execute(statement, parameters).lastrowid


def listar(target):
    conn, close = _open_connection(target)
    try:
        return [
            dict(row)
            for row in conn.execute(
                """SELECT u.*, a.nome AS agente_nome
                     FROM usuarios u
                LEFT JOIN agentes a ON a.id_agente=u.id_agente
                 ORDER BY u.nivel, u.nome"""
            ).fetchall()
        ]
    finally:
        if close:
            conn.close()


def _ator(conn, actor_id):
    row = conn.execute("SELECT id_usuario,nivel,ativo FROM usuarios WHERE id_usuario=?", (actor_id,)).fetchone()
    ator = dict(row) if row else None
    if not ator or not ator["ativo"] or not permissoes.gerencia(ator):
        raise ValueError("Conta sem permissão para gerenciar usuários.")
    return ator


def _bloquear_gestao(conn):
    if getattr(conn, "backend", "sqlite") == "postgresql":
        conn.execute("SELECT pg_advisory_xact_lock(?)", (1840364333,))
    else:
        conn.execute("BEGIN IMMEDIATE")


def criar(target, dados, agora=None, *, actor_id=None):
    setor=dados.get('setor')
    exclusivo = dados.get("somente_epidemiologia") in (1, "1")
    if setor is not None and setor not in {'endemias','ambiental'}:
        raise ValueError('Setor inválido.')
    usuario = str(dados.get("usuario") or "").strip().lower()
    nome = str(dados.get("nome") or "").strip()
    nivel = str(dados.get("nivel") or "visualizador").strip()
    senha = str(dados.get("senha") or "").strip()
    acesso_laboratorio = (
        1 if str(dados.get("acesso_laboratorio") or "0") == "1" else 0
    )
    somente_laboratorio = (
        1 if str(dados.get("somente_laboratorio") or "0") == "1" else 0
    )
    if exclusivo:
        setor, nivel = "endemias", "visualizador"
        acesso_laboratorio = somente_laboratorio = 0
    if somente_laboratorio:
        if setor=="ambiental":raise ValueError("O laboratório pertence ao setor de Endemias.")
        acesso_laboratorio = 1
    if not usuario or not nome or not senha:
        raise ValueError("Preencha todos os campos.")
    if not auth.senha_valida(senha):
        raise ValueError(auth.mensagem_senha_invalida())
    if nivel not in VALID_LEVELS:
        raise ValueError("Nivel invalido.")

    conn, close = _open_connection(target)
    try:
        _bloquear_gestao(conn)
        ator = _ator(conn, actor_id)
        if nivel not in permissoes.niveis_atribuiveis(ator):
            raise ValueError("Você não pode atribuir esse nível de acesso.")
        if exclusivo and not permissoes.permite(ator, "tecnica"):
            raise ValueError("Só o superadmin pode criar contas da Vigilância Epidemiológica.")
        id_agente = None if exclusivo else _id_agente_valido(conn, dados.get("id_agente"))
        novo_id = _insert_id(
            conn,
            """
            INSERT INTO usuarios
                (usuario, nome, senha_hash, nivel, ativo, criado_em,
                 acesso_laboratorio, somente_laboratorio, id_agente)
            VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)
            """,
            (
                usuario,
                nome,
                auth.hash_senha(senha),
                nivel,
                agora or datetime.now().isoformat(),
                acesso_laboratorio,
                somente_laboratorio,
                id_agente,
            ),
        )
        if setor is not None:
            conn.execute('UPDATE usuarios SET setor=? WHERE id_usuario=?',(setor,novo_id))
        if exclusivo:
            conn.execute("UPDATE usuarios SET somente_epidemiologia=1 WHERE id_usuario=?", (novo_id,))
        conn.commit()
        return novo_id
    finally:
        if close:
            conn.close()


def editar(target, uid, campo, valor, usuario_atual_id=None):
    campo = str(campo or "")
    valor = str(valor or "").strip()
    if campo not in EDITABLE_FIELDS:
        raise ValueError("Parametro invalido.")

    conn, close = _open_connection(target)
    try:
        _bloquear_gestao(conn)
        ator = _ator(conn, usuario_atual_id)
        row = conn.execute(
            """
            SELECT *
              FROM usuarios
             WHERE id_usuario=?
            """,
            (uid,),
        ).fetchone()
        if not row:
            raise ValueError("Usuario nao encontrado.")
        anterior = dict(row)
        anterior.pop("senha_hash", None)
        if campo=='setor':
            anterior['setor']=conn.execute('SELECT setor FROM usuarios WHERE id_usuario=?',(uid,)).fetchone()[0]
        if campo=='somente_laboratorio' and valor=='1':
            conta=dict(conn.execute('SELECT * FROM usuarios WHERE id_usuario=?',(uid,)).fetchone())
            if conta.get('setor')=='ambiental':raise ValueError('O laboratório pertence ao setor de Endemias.')
        if not permissoes.pode_gerenciar_conta(ator, anterior):
            raise ValueError("Esta conta é protegida contra alterações pelo seu perfil.")

        if permissoes.epidemiologia_exclusiva(anterior) and campo not in {"ativo", "senha"}:
            raise ValueError("A conta tem acesso exclusivo à Vigilância Epidemiológica.")
        if campo == "nivel" and valor in VALID_LEVELS:
            if valor not in permissoes.niveis_atribuiveis(ator):
                raise ValueError("Você não pode atribuir esse nível de acesso.")
            novo = valor
            conn.execute(
                "UPDATE usuarios SET nivel=? WHERE id_usuario=?",
                (novo, uid),
            )
        elif campo == "ativo" and valor in ("0", "1"):
            if uid == usuario_atual_id:
                raise ValueError("Voce nao pode desativar sua propria conta.")
            novo = int(valor)
            conn.execute(
                "UPDATE usuarios SET ativo=? WHERE id_usuario=?",
                (novo, uid),
            )
            if novo == 0 and permissoes.epidemiologia_exclusiva(anterior):
                conn.execute("DELETE FROM usuarios_sessoes WHERE usuario_id=?", (uid,))
        elif campo == "acesso_laboratorio" and valor in ("0", "1"):
            novo = int(valor)
            if novo == 0:
                conn.execute(
                    """
                    UPDATE usuarios
                       SET acesso_laboratorio=0, somente_laboratorio=0
                     WHERE id_usuario=?
                    """,
                    (uid,),
                )
            else:
                conn.execute(
                    """
                    UPDATE usuarios
                       SET acesso_laboratorio=1
                     WHERE id_usuario=?
                    """,
                    (uid,),
                )
        elif campo == "somente_laboratorio" and valor in ("0", "1"):
            novo = int(valor)
            conn.execute(
                """
                UPDATE usuarios
                   SET somente_laboratorio=?, acesso_laboratorio=1
                 WHERE id_usuario=?
                """,
                (novo, uid),
            )
        elif campo == "id_agente":
            novo = _id_agente_valido(conn, valor)
            conn.execute(
                "UPDATE usuarios SET id_agente=? WHERE id_usuario=?",
                (novo, uid),
            )
        elif campo == 'setor' and valor in {'endemias','ambiental'}:
            if valor=='ambiental' and anterior.get('somente_laboratorio'):
                raise ValueError('Remova o acesso exclusivo ao laboratório antes de mudar para Ambiental.')
            novo=valor
            conn.execute('UPDATE usuarios SET setor=? WHERE id_usuario=?',(novo,uid))
            conn.execute('DELETE FROM usuarios_sessoes WHERE usuario_id=?',(uid,))
        elif campo == "senha" and auth.senha_valida(valor):
            novo = "***"
            conn.execute(
                "UPDATE usuarios SET senha_hash=? WHERE id_usuario=?",
                (auth.hash_senha(valor), uid),
            )
        else:
            raise ValueError("Parametro invalido.")

        conn.commit()
        return anterior, novo
    finally:
        if close:
            conn.close()


def _id_agente_valido(conn, valor):
    texto = str(valor or "").strip()
    if not texto:
        return None
    try:
        id_agente = int(texto)
    except (TypeError, ValueError) as exc:
        raise ValueError("Agente vinculado invalido.") from exc
    if id_agente <= 0:
        raise ValueError("Agente vinculado invalido.")
    agente = conn.execute(
        "SELECT id_agente FROM agentes WHERE id_agente=? AND ativo=1",
        (id_agente,),
    ).fetchone()
    if not agente:
        raise ValueError("Selecione um agente ativo para o vinculo.")
    return id_agente


def resetar_senha(target, uid, nova_senha, *, actor_id=None):
    if not auth.senha_valida(nova_senha):
        raise ValueError(auth.mensagem_senha_invalida())
    conn, close = _open_connection(target)
    try:
        _bloquear_gestao(conn)
        ator = _ator(conn, actor_id)
        row = conn.execute(
            "SELECT * FROM usuarios WHERE id_usuario=?",
            (uid,),
        ).fetchone()
        if not row:
            raise ValueError("Usuario nao encontrado.")
        if not permissoes.pode_gerenciar_conta(ator, dict(row)):
            raise ValueError("Esta conta é protegida contra redefinição de senha pelo seu perfil.")
        conn.execute(
            "UPDATE usuarios SET senha_hash=? WHERE id_usuario=?",
            (auth.hash_senha(nova_senha), uid),
        )
        conn.commit()
        return {campo: row[campo] for campo in ("usuario", "nome", "nivel", "ativo")}
    finally:
        if close:
            conn.close()
