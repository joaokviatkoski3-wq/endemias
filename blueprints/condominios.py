"""Cadastro e conferência dos condomínios da Vigilância em Saúde."""

from io import BytesIO

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from openpyxl import Workbook
from werkzeug.utils import secure_filename

from app_core import auth, blueprint_helpers as bh, condominios, permissoes
from app_core.excel import excel_safe


bp = Blueprint("condominios", __name__)
admin = bh.nivel_min("admin")


def _usuario():
    return bh.usuario_atual() or {}


def _item(ident):
    item = condominios.obter(bh.db_target(), ident)
    if not item:
        abort(404)
    return item


@bp.get("/condominios")
@auth.login_required
def page():
    busca = request.args.get("q", "").strip()[:120]
    situacao = request.args.get("situacao", "")
    localidade = request.args.get("localidade", "").strip()[:120]
    try:
        itens = condominios.listar(bh.db_target(), busca, situacao, localidade)
    except ValueError:
        abort(400)
    return render_template("condominios.html", itens=itens, busca=busca,
                           situacao=situacao, localidade=localidade,
                           obras_sem_vinculo=condominios.obras_sem_vinculo(bh.db_target()),
                           gerencia=permissoes.gerencia(_usuario()))


@bp.get("/condominios/exportar.xlsx")
@auth.login_required
@admin
def exportar():
    try:
        itens = condominios.listar(bh.db_target(), request.args.get("q", "").strip()[:120],
            request.args.get("situacao", ""), request.args.get("localidade", "").strip()[:120])
    except ValueError:
        abort(400)
    campos = (("id_origem", "ID da fonte"), ("nome", "Nome"), ("localidade", "Área da UBS / referência"),
              ("quarteirao", "Quarteirão"), ("endereco", "Endereço"), ("bairro", "Bairro"), ("cep", "CEP"),
              ("tipologia", "Tipologia"), ("situacao", "Situação"), ("unidades_publicadas", "Unidades publicadas"),
              ("unidades_liberadas", "Unidades liberadas"), ("unidades_ocupadas", "Unidades ocupadas"),
              ("moradores", "Moradores"), ("blocos", "Blocos"), ("pavimentos", "Pavimentos"),
              ("responsavel", "Responsável"), ("previsao", "Previsão"), ("latitude", "Latitude"),
              ("longitude", "Longitude"), ("confianca_localizacao", "Confiança da localização"),
              ("observacoes", "Observações"), ("atualizado_em", "Atualizado em"))
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Condomínios"
    sheet.append([label for _, label in campos])
    for item in itens:
        sheet.append([excel_safe(item[campo]) if isinstance(item[campo], str) else item[campo]
                      for campo, _ in campos])
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return send_file(output, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                     as_attachment=True, download_name="condominios.xlsx")


@bp.route("/condominios/novo", methods=["GET", "POST"])
@bp.route("/condominios/<int:ident>/editar", methods=["GET", "POST"])
@auth.login_required
@admin
def editar(ident=None):
    item = _item(ident) if ident else {}
    if request.method == "POST":
        dados = request.form.to_dict()
        try:
            ident = condominios.salvar(bh.db_target(), dados, _usuario()["id_usuario"], ident,
                                       dados.get("atualizado_em"))
        except ValueError as exc:
            return render_template("condominio_form.html", item=dados, ident=ident, erro=str(exc)), 400
        flash("Cadastro salvo.", "sucesso")
        return redirect(url_for("condominios.detalhe", ident=ident))
    return render_template("condominio_form.html", item=item, ident=ident)


@bp.get("/condominios/<int:ident>")
@auth.login_required
def detalhe(ident):
    item = _item(ident)
    busca = request.args.get("q", "").strip()[:120]
    candidatos = condominios.buscar_imoveis_rg(bh.db_target(), busca) if busca else []
    return render_template("condominio_detalhe.html", item=item, busca=busca,
                           candidatos=candidatos, gerencia=permissoes.gerencia(_usuario()))


@bp.post("/condominios/<int:ident>/vinculos")
@auth.login_required
@admin
def vincular(ident):
    _item(ident)
    try:
        imovel = int(request.form.get("imovel", ""))
        condominios.vincular_rg(bh.db_target(), ident, imovel,
            unidades_ocupadas=request.form.get("unidades_ocupadas"),
            moradores=request.form.get("moradores"), usuario_id=_usuario()["id_usuario"])
        flash("Vínculo salvo.", "sucesso")
    except (TypeError, ValueError) as exc:
        flash(str(exc), "erro")
    return redirect(url_for("condominios.detalhe", ident=ident))


@bp.post("/condominios/<int:ident>/vinculos/<int:imovel>/remover")
@auth.login_required
@admin
def desvincular(ident, imovel):
    _item(ident)
    condominios.desvincular_rg(bh.db_target(), ident, imovel, _usuario()["id_usuario"])
    flash("Vínculo removido.", "sucesso")
    return redirect(url_for("condominios.detalhe", ident=ident))


@bp.post("/condominios/<int:ident>/acompanhamentos")
@auth.login_required
@admin
def acompanhar(ident):
    _item(ident)
    try:
        condominios.acompanhar(bh.db_target(), ident, request.form.get("data_visita"),
            request.form.get("descricao"), request.form.get("proximo_retorno"),
            _usuario()["id_usuario"])
        flash("Acompanhamento registrado.", "sucesso")
    except ValueError as exc:
        flash(str(exc), "erro")
    return redirect(url_for("condominios.detalhe", ident=ident))


@bp.route("/condominios/importar", methods=["GET", "POST"])
@auth.login_required
@admin
def importar():
    if request.method == "POST":
        arquivo = request.files.get("arquivo")
        if not arquivo or not arquivo.filename.lower().endswith(".xlsx"):
            return render_template("condominios_importar.html", erro="Selecione uma planilha XLSX."), 400
        try:
            dados = arquivo.stream.read(10 * 1024 * 1024 + 1)
            ident = condominios.preparar_importacao(bh.db_target(), dados,
                secure_filename(arquivo.filename), _usuario()["id_usuario"])
        except ValueError as exc:
            return render_template("condominios_importar.html", erro=str(exc)), 400
        return redirect(url_for("condominios.revisar", ident=ident))
    return render_template("condominios_importar.html")


@bp.route("/condominios/importar/<ident>", methods=["GET", "POST"])
@auth.login_required
@admin
def revisar(ident):
    preview = condominios.obter_importacao(bh.db_target(), ident, _usuario()["id_usuario"])
    if not preview:
        abort(404)
    if request.method == "POST":
        try:
            selecionados = request.form.getlist("selecionados")
            situacoes = {codigo: request.form.get("situacao_" + codigo, "desconhecida")
                          for codigo in selecionados}
            resultado = condominios.confirmar_importacao(bh.db_target(), ident,
                _usuario()["id_usuario"], selecionados, situacoes,
                request.form.getlist("atualizar_localizacao"))
        except ValueError as exc:
            return render_template("condominios_revisar.html", preview=preview, erro=str(exc)), 400
        flash(f"{len(resultado['criados'])} condomínio(s) importado(s), "
              f"{len(resultado['atualizados'])} atualizado(s) e "
              f"{resultado['ignorados']} ignorado(s).", "sucesso")
        return redirect(url_for("condominios.page"))
    return render_template("condominios_revisar.html", preview=preview)
