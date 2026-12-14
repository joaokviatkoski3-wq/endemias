"""Central de Campo e gestão de EPIs."""

import base64
from contextlib import closing
from datetime import date, datetime, timedelta
from uuid import uuid4

from flask import (
    Blueprint,
    abort,
    current_app,
    g,
    redirect,
    render_template,
    request,
    url_for,
    Response,
)
from itsdangerous import BadData, URLSafeTimedSerializer
from app_core import blueprint_helpers as bh, db, epi, permissoes

bp = Blueprint("epi", __name__, url_prefix="/epi")


@bp.before_request
def acesso():
    g.ator = bh.usuario_atual()
    if not epi.permitido(g.ator):
        abort(403)
    g.gestao = permissoes.gerencia(g.ator)
    if (
        request.endpoint in ("epi.gestao", "epi.material", "epi.anular")
        and not g.gestao
    ):
        abort(403)
    g.banco = bh.db_target()
    g.assinar = URLSafeTimedSerializer(current_app.secret_key, salt="epi-recebimento")
    if request.endpoint == "epi.material":
        request.max_content_length = 5 * 1024 * 1024


@bp.after_request
def privado(response):
    response.headers["Cache-Control"] = "private, no-store"
    return response


bp.add_app_template_filter(epi.formatar_data, "epi_data")


def tela(modo, admin=False, **dados):
    return render_template(
        "epi.html",
        modo=modo,
        central_campo=not admin,
        admin_epi=admin,
        hoje=date.today().isoformat(),
        categorias=epi.CATEGORIAS,
        estados=epi.ESTADOS,
        motivos=epi.MOTIVOS,
        relatorios=epi.RELATORIOS,
        **dados,
    )


@bp.errorhandler(OverflowError)
@bp.errorhandler(ValueError)
def erro(e):
    return (
        tela(
            "erro",
            request.path.startswith("/epi/gestao"),
            erro=(
                str(e)
                if isinstance(e, ValueError)
                and not str(e).startswith("invalid literal")
                else "Valor inválido."
            ),
        ),
        400,
    )


@bp.get("/campo")
def campo():
    return tela(
        "campo",
        p=epi.identidade(g.banco, g.ator),
        materiais=epi.catalogo(g.banco, True),
    )


@bp.get("/foto/<int:mid>")
def foto(mid):
    m = db.query_one(
        g.banco, "SELECT imagem,estado FROM epi_materiais WHERE id=?", (mid,)
    )
    if not m or not m["imagem"] or (not g.gestao and m["estado"] != "Disponível"):
        abort(404)
    return Response(base64.b64decode(m["imagem"]), mimetype="image/jpeg")


@bp.post("/revisar")
def revisar():
    dia = epi.data(request.form.get("dia"))
    if dia > date.today().isoformat():
        raise ValueError("A data não pode ser futura.")
    lista = []
    for key, v in request.form.items():
        if key.startswith("q_") and v and v != "0":
            mid = int(key[2:])
            lista.append((mid, int(request.form["r_" + str(mid)]), int(v)))
    with closing(db.connect(g.banco)) as c:
        itens = epi.itens(c, lista)
    p = epi.identidade(g.banco, g.ator)
    ultima = db.query_one(
        g.banco,
        "SELECT versao FROM epi_retiradas WHERE uid=? ORDER BY id DESC LIMIT 1",
        (p["uid"],),
    )
    recentes = {
        r["material"]
        for r in db.query(
            g.banco,
            """SELECT DISTINCT i.material FROM epi_itens i
        JOIN epi_retiradas r ON i.retirada=r.id WHERE r.uid=? AND r.anulada IS NULL AND r.confirmado>=?""",
            (
                p["uid"],
                (datetime.now() - timedelta(days=1)).isoformat(" ", timespec="seconds"),
            ),
        )
    }
    token = g.assinar.dumps([p, str(uuid4()), dia, lista, epi.VERSAO])
    return tela(
        "revisar",
        p=p,
        dia=dia,
        itens=itens,
        recentes=recentes,
        token=token,
        termo=epi.TERMO,
        integral=not ultima or ultima["versao"] != epi.VERSAO,
    )


@bp.post("/confirmar")
def confirmar():
    if request.form.get("aceite") != "sim":
        raise ValueError("Confirme o recebimento e a ciência do termo.")
    try:
        pessoa, op, dia, lista, versao = g.assinar.loads(
            request.form.get("token", ""), max_age=3600
        )
    except BadData:
        raise ValueError(
            "Confirmação inválida ou expirada. Revise novamente."
        ) from None
    if pessoa != epi.identidade(g.banco, g.ator) or versao != epi.VERSAO:
        raise ValueError("A identificação ou o termo mudou. Revise novamente.")
    ident = epi.confirmar(g.banco, pessoa, op, dia, lista)
    return redirect(url_for("epi.detalhe", ident=ident, novo=1), 303)


@bp.post("/gestao/material")
def material():
    epi.salvar(g.banco, request.form, request.files.get("imagem"))
    return redirect(url_for("epi.gestao", aba="materiais"), 303)


@bp.post("/gestao/anular/<int:ident>")
def anular(ident):
    if request.form.get("confirmar") != "sim":
        raise ValueError("Confirme a anulação.")
    epi.anular(g.banco, ident, g.ator, request.form)
    return redirect(url_for("epi.detalhe", ident=ident, gestao=1), 303)


def exportar(formato, titulo, linhas, rel=0, p=None, filtros=None):
    from app_core.epi_relatorios import documento

    if formato not in ("pdf", "xlsx"):
        abort(404)
    return documento(formato, titulo, linhas, rel, p, filtros or {})


@bp.get("/registro/<int:ident>")
def detalhe(ident):
    admin = g.gestao and request.args.get("gestao") == "1"
    rows, _ = epi.consultar(g.banco, {}, None if admin else g.ator["id_usuario"], ident)
    if not rows:
        abort(404)
    r = rows[0]
    if request.args.get("formato"):
        return exportar(
            request.args["formato"], "Comprovante de recebimento", rows, p=r
        )
    return tela("detalhe", admin, r=r, p=r, itens=r["itens"], termo=r["termo"])


def servidores():
    return db.query(
        g.banco,
        """SELECT u.id_usuario AS uid,COALESCE(NULLIF(a.nome_completo,''),a.nome,u.nome) AS nome,
        a.matricula,a.cargo,a.data_inicio AS admissao,a.data_saida AS saida,u.ativo,u.usuario AS conta
        FROM usuarios u LEFT JOIN agentes a ON a.id_agente=u.id_agente
        WHERE (u.setor='endemias' AND u.nivel IN ('admin','operador','usuario','superadmin'))
        OR EXISTS (SELECT 1 FROM epi_retiradas r WHERE r.uid=u.id_usuario) ORDER BY nome""",
    )


@bp.get("/historico")
def historico():
    return lista(False)


@bp.get("/gestao")
def gestao():
    return lista(True)


def lista(admin):
    f = request.args
    aba = f.get("aba", "retiradas") if admin else "retiradas"
    formato = f.get("formato")
    rel = int(f.get("rel", 0)) if admin else 0
    if rel not in range(len(epi.RELATORIOS)):
        abort(404)
    pagina = max(1, int(f.get("pagina", 1)))
    uid = f.get("uid", type=int) if admin else g.ator["id_usuario"]
    p = None
    if admin and "uid" in f and uid is None:
        abort(400)
    if uid is not None:
        if admin:
            p = next((s for s in servidores() if s["uid"] == uid), None)
            if not p:
                p = db.query_one(
                    g.banco,
                    "SELECT * FROM epi_retiradas WHERE uid=? ORDER BY id DESC LIMIT 1",
                    (uid,),
                )
            if not p:
                abort(404)
        else:
            p = epi.identidade(g.banco, g.ator)
    if formato:
        if rel == 4:
            rows = [
                m
                for m in epi.catalogo(g.banco, True)
                if (not f.get("categoria") or f["categoria"] == m["categoria"])
                and f.get("material", "").lower() in m["nome"].lower()
            ]
        else:
            rows, _ = epi.consultar(g.banco, f, uid, rel=rel)
        titulo = (
            "Ficha de controle de entrega de equipamentos"
            if p and not rel
            else epi.RELATORIOS[rel]
        )
        return exportar(formato, titulo, rows, rel, p, f)
    dados = {}
    if admin:
        mes = date.today().replace(day=1)
        dados["indicadores"] = db.query_one(
            g.banco,
            """SELECT COUNT(*) AS registros,COUNT(DISTINCT uid) AS pessoas,
            (SELECT COUNT(*) FROM epi_materiais WHERE estado='Disponível') AS livres,
            (SELECT COUNT(*) FROM epi_materiais WHERE estado='Indisponível') AS faltam
            FROM epi_retiradas WHERE anulada IS NULL AND dia>=?""",
            (mes.isoformat(),),
        )
    if aba == "materiais":
        dados["materiais"] = epi.catalogo(g.banco)
        dados["m"] = next(
            (m for m in dados["materiais"] if m["id"] == f.get("editar", type=int)), {}
        )
    elif aba == "servidores":
        dados["pessoas"] = [
            s
            for s in servidores()
            if f.get("busca", "").casefold()
            in f"{s['nome']} {s['matricula'] or ''}".casefold()
        ]
    elif aba == "retiradas":
        rows, total = epi.consultar(g.banco, f, uid, pagina=pagina)
        dados.update(rows=rows, total=total, pagina=pagina, ultima=(total + 24) // 25)
        if uid is not None:
            dados["resumo"] = db.query_one(
                g.banco,
                "SELECT COUNT(*) AS total, MAX(dia) AS ultima FROM epi_retiradas WHERE uid=? AND anulada IS NULL",
                (uid,),
            )
    elif aba != "relatorios":
        abort(404)
    return tela(
        aba,
        admin,
        p=p,
        f=f,
        link=lambda **kw: url_for(request.endpoint, **{**f.to_dict(), **kw}),
        **dados,
    )
