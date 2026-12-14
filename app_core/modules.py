from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Tuple
from flask import g, has_request_context

from app_core import permissoes
from app_core import setores


LEVEL_ORDER = permissoes.LEVEL_ORDER


@dataclass(frozen=True)
class AppModule:
    key: str
    title: str
    href: str
    endpoint: str
    icon: str
    nav_section: str
    short_title: Optional[str] = None
    sidebar_title: Optional[str] = None
    description: str = ""
    tags: Tuple[str, ...] = ()
    min_level: str = "visualizador"
    show_topbar: bool = True
    show_sidebar: bool = True
    show_home: bool = True
    badge: Optional[str] = None
    required_permission: Optional[str] = None
    endpoints: Tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self):
        if not self.endpoints:
            object.__setattr__(self, "endpoints", (self.endpoint,))
        if self.short_title is None:
            object.__setattr__(self, "short_title", self.title)
        if self.sidebar_title is None:
            object.__setattr__(self, "sidebar_title", self.title)


MODULES: Tuple[AppModule, ...] = (
    AppModule(key='vigiagua',title='Vigiágua',href='/vigiagua',endpoint='ambiental.vigiagua',icon='agua.svg',nav_section='Analise'),
    AppModule(key='relatorios_ambientais',title='Relatórios',href='/relatorios',endpoint='ambiental.relatorios',icon='documento.svg',nav_section='Analise'),
    AppModule(
        key="home",
        title="Inicio",
        short_title="Inicio",
        href="/",
        endpoint="home.page",
        icon="casa.svg",
        nav_section="Principal",
        show_home=False,
        endpoints=("home", "home.page"),
    ),
    AppModule(
        key="dashboard",
        title="Dashboard Visitas",
        short_title="Dashboard",
        href="/dashboard",
        endpoint="consultas.dashboard",
        icon="grafico_barra.svg",
        nav_section="Analise",
        description="Indicadores, graficos e evolucao temporal das visitas de campo.",
        tags=("PE", "TB", "TBO", "PVE"),
        endpoints=("dashboard", "consultas.dashboard"),
    ),
    AppModule(
        key="meteorologia",
        title="Meteorologia",
        href="/meteorologia",
        endpoint="meteorologia.page",
        icon="sol.svg",
        nav_section="Analise",
        description="Dados meteorologicos oficiais do INMET para apoio ao planejamento e analise.",
        tags=("INMET", "Clima"),
    ),
    AppModule(
        key="visitas",
        title="Visitas Arboviroses",
        short_title="Visitas Arboviroses",
        href="/visitas",
        endpoint="consultas.visitas",
        icon="prancheta.svg",
        nav_section="Analise",
        description="Consulta completa das visitas de arboviroses, depositos, tratamentos e coletas.",
        tags=("Filtros", "Busca", "Kobo"),
        endpoints=("visitas", "consultas.visitas"),
    ),
    AppModule(
        key="laboratorio",
        title="Resultados Lab.",
        short_title="Laboratorio",
        href="/laboratorio",
        endpoint="consultas.laboratorio",
        icon="microscopio.svg",
        nav_section="Analise",
        description="Resultados de coletas de ovitrampas com analise por especie.",
        tags=("Aegypti", "Albopictus"),
        endpoints=("laboratorio", "consultas.laboratorio"),
    ),
    AppModule(
        key="positividade",
        title="Positividade",
        short_title="Positividade",
        href="/positividade",
        endpoint="consultas.positividade",
        icon="circulo_vermelho.svg",
        nav_section="Analise",
        description="Consulta unificada de focos positivos, incluindo o histórico pré-sistema.",
        tags=("Aedes aegypti", "Histórico", "Focos"),
        endpoints=("positividade", "consultas.positividade"),
    ),
    AppModule(
        key="laboratorio_lancamentos",
        title="Lançamentos Laboratório",
        short_title="Lançamentos Lab.",
        href="/laboratorio/lancamentos",
        endpoint="laboratorio_lancamentos.page",
        icon="tubo_ensaio.svg",
        nav_section="Analise",
        description="Leitura de tubos e ovitrampas, com filas e históricos do laboratório.",
        tags=("Tubos", "Ovitrampas", "Leitura"),
        required_permission="acesso_laboratorio",
    ),
    AppModule(
        key="conta_ovos_sispncd",
        title="SisPNCD",
        href="/conta-ovos-sispncd",
        endpoint="conta_ovos_sispncd.page",
        icon="fichario.svg",
        nav_section="Analise",
        description="Consolidado e pendências de registro do SisPNCD.",
        tags=("SisPNCD", "TBO"),
    ),
    AppModule(
        key="pacientes_dengue",
        title="Pacientes de dengue",
        href="/pacientes-dengue",
        endpoint="geovsatt.pacientes_dengue",
        icon="prancheta.svg",
        nav_section="Analise",
        description="Notificações de dengue e mapas de bloqueio para o trabalho de campo.",
    ),
    AppModule(
        key="ovitrampas",
        title="Ovitrampas",
        href="/ovitrampas",
        endpoint="ovitrampas.page",
        icon="ovitrampa.svg",
        nav_section="Analise",
        min_level="admin",
        badge="ovitrampas",
        description="Leituras semanais de ovos exportadas do Conta Ovos.",
        tags=("Conta Ovos", "CSV"),
        endpoints=("ovitrampas", "ovitrampas.page"),
    ),
    AppModule(
        key="esporotricose",
        title="Esporotricose",
        href="/esporotricose",
        endpoint="esporotricose.page",
        icon="pets.svg",
        nav_section="Analise",
        description="Visitas domiciliares para coleta de dados sobre moradores e animais.",
        tags=("Kobo", "Animais"),
        endpoints=("esporotricose", "esporotricose.page"),
    ),
    AppModule(
        key="recolhimentos",
        title="Recolhimentos",
        href="/recolhimentos",
        endpoint="recolhimentos.page",
        icon="pneu.svg",
        nav_section="Analise",
        description="Controle de recolhimento de pneus, loucas sanitarias, TVs, parachoques e outros materiais.",
        tags=("Kobo", "Materiais"),
        endpoints=("recolhimentos", "recolhimentos.page"),
    ),
    AppModule(
        key="amostras_animais",
        title="Amostra de Animais",
        short_title="Amostras",
        href="/amostras-animais",
        endpoint="amostras_animais.page",
        icon="amostra_animal.svg",
        nav_section="Analise",
        description="Reclamacoes, investigacoes, capturas e acidentes envolvendo animais de interesse.",
        tags=("Kobo", "Animais"),
        endpoints=("amostras_animais", "amostras_animais.page"),
    ),
    AppModule(
        key="bri",
        title="BRI",
        href="/bri",
        endpoint="bri.page",
        icon="borrifador.svg",
        nav_section="Analise",
        description="Borrifamento Residual Intradomiciliar em ovitrampas, pontos estrategicos e outros locais.",
        tags=("Tratamento", "Kobo"),
        endpoints=("bri", "bri.page"),
    ),
    AppModule(
        key="relatorio_agente",
        title="Rel. por Agente",
        short_title="Agente",
        href="/relatorio-agente",
        endpoint="relatorio_agente.page",
        icon="usuario.svg",
        nav_section="Analise",
        description="Desempenho individual: visitas, positividade, produtividade.",
        tags=("Relatorio",),
        endpoints=("relatorio_agente", "relatorio_agente.page"),
    ),
    AppModule(
        key="boletim_mensal",
        title="Boletim Mensal",
        href="/boletim-mensal",
        endpoint="boletim_mensal.page",
        icon="documento.svg",
        nav_section="Analise",
        description="Boletim mensal de producao com indicadores automaticos, linhas manuais e exportacao.",
        tags=("Mensal", "WhatsApp", "XLSX"),
        min_level="visualizador",
        endpoints=("boletim_mensal", "boletim_mensal.page"),
    ),
    AppModule(
        key="formularios",
        title="Formulários",
        href="/formularios",
        endpoint="formularios.page",
        icon="prancheta.svg",
        nav_section="Gestao",
        description="Formulários internos de captura em campo e revisão.",
        tags=("Campo", "RG", "Revisão"),
        endpoints=("formularios", "formularios.page", "formularios_kobo"),
    ),
    AppModule(
        key="notificacoes",
        title="Notificacoes",
        href="/notificacoes",
        endpoint="notificacoes.page",
        icon="sino.svg",
        nav_section="Gestao",
        description="Gestao de focos positivos, impressao e controle de entregas.",
        tags=("Gestao", "DOCX"),
        badge="notificacoes",
        endpoints=("notificacoes", "notificacoes.page"),
    ),
    AppModule(
        key="mapa",
        title="Mapa",
        href="/mapa",
        endpoint="mapa.page",
        icon="mapa.svg",
        nav_section="Gestao",
        description="Quarteiroes trabalhados, focos e cobertura por localidade no mapa.",
        tags=("Leaflet", "Esri"),
        endpoints=("mapa", "mapa.page"),
    ),
    AppModule(
        key="registro_geografico",
        title="Territorialização",
        short_title="Território",
        href="/territorializacao",
        endpoint="registro_geografico.page",
        icon="registro_geografico.svg",
        nav_section="Gestao",
        description="Registro Geográfico, microáreas dos ACS e condomínios.",
        tags=("Quarteiroes", "Imoveis", "RG", "Microareas", "ACS", "Condomínios"),
        endpoints=("registro_geografico", "registro_geografico.page", "condominios", "condominios.page"),
    ),
    AppModule(
        key="liraa",
        title="LIRAa",
        href="/liraa",
        endpoint="liraa.page",
        icon="registro_geografico.svg",
        nav_section="Gestao",
        description="Planejamento de ciclos, estratos e sorteio de quarteirões do LIRAa.",
        tags=("LIRAa", "Estratos", "Sorteio"),
        endpoints=("liraa", "liraa.page"),
    ),
    AppModule(
        key="pontos_estrategicos",
        title="Pontos Estrategicos",
        short_title="PEs",
        href="/pontos-estrategicos",
        endpoint="pontos_estrategicos.page",
        icon="marcador.svg",
        nav_section="Gestao",
        description="Cadastro mestre dos pontos estrategicos visitados quinzenalmente.",
        tags=("Cadastro", "PE"),
        endpoints=("pontos_estrategicos", "pontos_estrategicos.page"),
    ),
    AppModule(
        key="acoes_setor",
        title="Ações e Atendimentos",
        href="/acoes-setor",
        endpoint="acoes_setor.page",
        icon="acoes_setor.svg",
        nav_section="Gestao",
        description="Registro de ações coletivas, atendimentos técnicos e articulações do setor.",
        tags=("Atendimentos", "Palestras", "Mutirões", "Vistorias"),
        min_level="operador",
        endpoints=("acoes_setor.page",),
    ),
    AppModule(
        key="agenda",
        title="Agenda",
        href="/agenda",
        endpoint="agenda.page",
        icon="calendario.svg",
        nav_section="Gestao",
        description="Calendario de atividades, lembretes e eventos automaticos das visitas.",
        tags=("Calendario", "Lembretes"),
        badge="agenda",
        endpoints=("agenda", "agenda.page"),
    ),
    AppModule(
        key="epi", title="EPIs e Equipamentos", href="/epi/gestao", endpoint="epi.gestao",
        icon="epi.svg", nav_section="Administracao", min_level="admin",
        description="Materiais, retiradas e fichas individuais do setor de Endemias.",
    ),
    AppModule(
        key="sistema",
        title="Central do Sistema",
        short_title="Sistema",
        href="/admin/sistema",
        endpoint="admin.admin_sistema",
        icon="raio.svg",
        nav_section="Administracao",
        description="Saude operacional: banco, backups, importacoes, auditoria e atalhos.",
        tags=("Admin", "Status"),
        min_level="superadmin",
        endpoints=("admin_sistema", "admin.admin_sistema"),
    ),
    AppModule(
        key="processar",
        title="Importacao Kobo",
        short_title="Importacao Kobo",
        href="/processar",
        endpoint="processar.processar_page",
        icon="pasta.svg",
        nav_section="Administracao",
        description="Importacao por API Kobo e upload emergencial de planilhas exportadas do KoboToolbox.",
        tags=("Kobo", "API", "ETL"),
        min_level="admin",
        endpoints=("processar_page", "processar.processar_page"),
    ),
    AppModule(
        key="usuarios",
        title="Gestao de Usuarios",
        short_title="Usuarios",
        sidebar_title="Gestao de Usuarios",
        href="/admin/usuarios",
        endpoint="admin.admin_usuarios",
        icon="usuarios.svg",
        nav_section="Administracao",
        description="Gestao de acessos, niveis de permissao e reset de senhas.",
        tags=("Admin", "Acessos"),
        min_level="admin",
        endpoints=("admin_usuarios", "admin.admin_usuarios"),
    ),
    AppModule(
        key="controle_pessoal",
        title="Controle de Pessoal",
        short_title="Pessoal",
        href="/admin/agentes",
        endpoint="controle_pessoal.page",
        icon="usuarios.svg",
        nav_section="Administracao",
        description="Cadastro de servidores, saldo de folgas e agenda de ausências.",
        tags=("Admin", "Servidores", "Folgas"),
        min_level="admin",
        endpoints=("controle_pessoal", "controle_pessoal.page"),
    ),
    AppModule(
        key="auditoria",
        title="Auditoria",
        href="/admin/auditoria",
        endpoint="admin.admin_auditoria",
        icon="cadeado.svg",
        nav_section="Administracao",
        description="Consulta de eventos administrativos, seguranca e operacoes sensiveis.",
        tags=("Admin", "Log"),
        min_level="admin",
        endpoints=("admin_auditoria", "admin.admin_auditoria"),
    ),
)


SECTION_ORDER = ("Principal", "Analise", "Gestao", "Administracao")


def can_access(module: AppModule, user) -> bool:
    if not setores.permite_modulo(module.key):
        return False
    level = (user or {}).get("nivel") if isinstance(user, dict) else None
    if LEVEL_ORDER.get(level or "visualizador", 0) < LEVEL_ORDER.get(module.min_level, 999):
        return False
    if module.key == "epi" and level != "superadmin" and user.get("setor","endemias") != "endemias":
        return False
    if module.key == "pacientes_dengue":
        if setores.atual() != "endemias" or not user or not user.get("id_usuario"):
            return False
        if not has_request_context():
            return permissoes.permite(user, "tecnica")
        if not hasattr(g, "pode_consultar_dengue"):
            from app_core import blueprint_helpers as bh, geovsatt
            from app_core import geovsatt_catalogo as catalogo
            target = bh.db_target()
            camada = catalogo.obter(target, "dengue", geovsatt.BASES)
            g.pode_consultar_dengue = geovsatt.pode_ver_camada(target, camada, user)
        return g.pode_consultar_dengue
    if module.required_permission and not permissoes.gerencia(user):
        return bool((user or {}).get(module.required_permission))
    return True


def visible_modules(user, area: Optional[str] = None) -> List[AppModule]:
    modules = [module for module in MODULES if can_access(module, user)]
    if (
        isinstance(user, dict)
        and not permissoes.gerencia(user)
        and user.get("somente_laboratorio")
    ):
        modules = [module for module in modules if module.key in {"laboratorio_lancamentos","formularios"}]
    if area == "topbar":
        modules = [module for module in modules if module.show_topbar]
    elif area == "sidebar":
        modules = [module for module in modules if module.show_sidebar]
    elif area == "home":
        modules = [module for module in modules if module.show_home]
    return modules


def grouped_modules(modules: Iterable[AppModule]):
    result = []
    for section in SECTION_ORDER:
        items = [module for module in modules if module.nav_section == section]
        if items:
            result.append({"section": section, "items": items})
    return result
