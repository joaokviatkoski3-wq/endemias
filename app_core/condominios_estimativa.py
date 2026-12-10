"""Regras de conciliação entre condomínios e imóveis do Registro Geográfico."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Contribuicao:
    residencias: int
    moradores: int | None
    criterio: str
    revisao: bool


def contribuicao(residencias_rg, *, situacao, unidades_ocupadas=None, moradores=None):
    """Calcula uma única contribuição para um imóvel do RG já vinculado."""
    for valor in (residencias_rg, unidades_ocupadas, moradores):
        if valor is not None and (type(valor) is not int or valor < 0):
            raise ValueError("As quantidades devem ser inteiros não negativos.")
    if residencias_rg is None:
        raise ValueError("Informe a quantidade registrada no RG.")
    if situacao not in {"obra", "operacao", "desconhecida"}:
        raise ValueError("Situação do condomínio inválida.")
    if moradores is not None:
        unidades = unidades_ocupadas if unidades_ocupadas is not None else (
            0 if situacao == "obra" else residencias_rg
        )
        return Contribuicao(unidades, moradores, "moradores_informados", unidades_ocupadas is None)
    if unidades_ocupadas is not None:
        return Contribuicao(unidades_ocupadas, None, "unidades_ocupadas", False)
    if situacao == "obra":
        return Contribuicao(0, None, "obra_sem_ocupacao_confirmada", True)
    return Contribuicao(residencias_rg, None, "registro_geografico", situacao == "desconhecida")


def populacao(contribuicao_imovel, media):
    if media <= 0:
        raise ValueError("A média de moradores deve ser positiva.")
    if contribuicao_imovel.moradores is not None:
        return contribuicao_imovel.moradores
    return round(contribuicao_imovel.residencias * media)
