"""Avisos de boas-vindas e novidades exibidos nas areas web do VSATT."""

from app_core.version import APP_VERSION


POPUPS_ATIVOS = False


RELEASES = {
    "2.61.0": {
        "areas": ("ambiental",),
        "titulo": "Filtros da lista de Esporotricose",
        "mudancas": ["Selecione mais de uma opção nos filtros de doentes e encontre pendências de ficha e SINAN pela situação."],
    },
    "2.60.0": {
        "areas": ("endemias", "ambiental"),
        "titulo": "Boletim de Produção por período",
        "mudancas": ["Consulte os indicadores por mês, bimestre, trimestre, quadrimestre ou datas personalizadas e use as opções de exportação."],
    },
    "2.59.0": {
        "areas": ("ambiental",),
        "titulo": "Ficha de epizootia no cadastro de animais doentes",
        "mudancas": [
            "Marque Ficha de epizootia como Sim ao receber o documento.",
            "Confira na coluna Situação quais animais aguardam a ficha ou o SINAN.",
        ],
    },
    "2.58.0": {
        "areas": ("endemias",),
        "titulo": "Termo BRI em Pontos Estratégicos",
        "mudancas": ["Escolha a data e o período na linha do PE para imprimir o comunicado em uma folha A4."],
    },
    "2.57.1": {
        "areas": ("ambiental",),
        "titulo": "Entregas retroativas no estoque de Esporotricose",
        "mudancas": ["Registre a data real da entrega, mesmo anterior à abertura, e tenha a saída descontada do saldo atual."],
    },
    "2.57.0": {
        "areas": ("ambiental",),
        "titulo": "Cobertura das receitas de Esporotricose",
        "mudancas": ["A aba Estoque mostra a necessidade para concluir as receitas dos gatos em tratamento e a falta ou sobra de cápsulas."],
    },
    "2.56.0": {
        "areas": ("endemias",),
        "titulo": "EPIs e Equipamentos",
        "mudancas": ["Registre retiradas na Central de campo e consulte as fichas na Administração."],
    },
    "2.55.0": {
        "areas": ("geo",),
        "titulo": "Prioridades de Ovitrampas no mapa",
        "mudancas": [
            "Admin e superadmin podem abrir Ovitrampas · Prioridades na seção Vigilância.",
            "As cores acompanham a fila de Risco e alertas. Clique no ponto para conferir a área da ação.",
            "Use Abrir no GeoVSATT na aba de riscos para abrir o mapa com a camada ligada.",
        ],
    },
    "2.54.1": {
        "areas": ("endemias",),
        "titulo": "Prévia de Ovitrampas desde o ciclo 14",
        "mudancas": [
            "A aba Risco e alertas inclui as coletas desde 3 de dezembro de 2026.",
            "As pendências de 2026 ficam no histórico a partir de 1º de janeiro de 2027.",
        ],
    },
    "2.54.0": {
        "areas": ("endemias",),
        "titulo": "Risco e alertas em Ovitrampas",
        "mudancas": [
            "Admin e superadmin acompanham a prioridade das armadilhas após a conclusão das leituras.",
            "O menu mostra as pendências e a aba reúne mapas de bloqueio e acompanhamento das ações.",
        ],
    },
    "2.49.1": {
        "areas": ("endemias",),
        "titulo": "Mapa de ovitrampas em campo",
        "mudancas": ["O OpenFreeMap acompanha a preparação offline. Os pontos exibem os números das ovitrampas."],
    },
    "2.49.0": {
        "areas": ("endemias",),
        "titulo": "Bases do mapa de ovitrampas",
        "mudancas": ["Baixe uma área OpenFreeMap, use o satélite Esri online e veja a rota do diário no mapa giratório."],
    },
    "2.48.1": {
        "areas": ("endemias",),
        "titulo": "Mapa de ovitrampas em campo",
        "mudancas": ["Use os filtros recolhíveis e pressione o mapa para consultar coordenadas."],
    },
    "2.48.0": {
        "areas": ("endemias",),
        "titulo": "Visitas detalhadas e mapa de ovitrampas",
        "mudancas": [
            "Minhas visitas mostra totais, equipe, endereço e coletas dos registros do agente.",
            "O mapa da Central permite filtrar armadilhas por diário, acompanhar o GPS e copiar coordenadas.",
        ],
    },
    "2.47.1": {
        "areas": ("ambiental",),
        "titulo": "Anexos na ficha de Esporotricose",
        "mudancas": ["O PDF da ficha inclui os anexos em páginas A4 separadas, depois das informações do animal."],
    },
    "2.47.0": {
        "areas": ("ambiental",),
        "titulo": "Ficha de Esporotricose em PDF",
        "mudancas": [
            "Abra a ficha do animal e use Imprimir / baixar PDF. O documento inclui as receitas, as entregas e os dados do bloqueio, sem os anexos.",
        ],
    },
    "2.46.0": {
        "areas": ("endemias",),
        "titulo": "Consulta ao RG na Central de campo",
        "mudancas": [
            "Busque quarteirões pelo número ou escolha uma localidade.",
            "Consulte as informações dos imóveis em tabela, inclusive sem internet depois de preparar a Central.",
        ],
    },
    "2.45.1": {
        "areas": ("endemias",),
        "titulo": "Cards da Central de campo",
        "mudancas": ["Minhas visitas usa o mesmo card azul dos Diários de campo."],
    },
    "2.45.0": {
        "areas": ("endemias",),
        "titulo": "Minhas visitas na Central de campo",
        "mudancas": [
            "Consulte seus diários e as visitas vinculadas ao seu cadastro de agente.",
            "Filtre por período, atividade e situação ou busque por logradouro, quarteirão e número do envio.",
            "Confira a contagem dos devolvidos e retorne à lista depois de reenviar uma correção.",
        ],
    },
    "2.44.0": {
        "areas": ("endemias",),
        "titulo": "Diários de campo e acesso offline",
        "mudancas": [
            "Na Central, abra Diários de campo para escolher a atividade.",
            "Use Instalação e uso offline para instalar a Central, preparar os diários e sincronizar os envios.",
            "O sininho volta a mostrar os resultados das coletas dos agentes.",
        ],
    },
    "2.43.0": {
        "areas": ("endemias",),
        "titulo": "Central de campo e visitas em sequência",
        "mudancas": [
            "A Central de campo reúne os formulários e as funções disponíveis para o perfil de agente.",
            "Nos formulários compatíveis, a próxima visita abre com os dados de contexto do último envio.",
        ],
    },
    "2.40.3": {
        "areas": ("ambiental",),
        "titulo": "Compensação de estoque da Esporotricose",
        "mudancas": [
            "Ao registrar uma entrega SESA, selecione a compensação se ela fizer parte da conciliação municipal.",
            "Acompanhe no Estoque as cápsulas compensadas e o que resta do limite de 150.",
        ],
    },
    "2.40.2": {
        "areas": ("ambiental",),
        "titulo": "Edição das entregas da Esporotricose",
        "mudancas": [
            "Na ficha do animal, use Editar entrega para corrigir data, cápsulas, fonte e baixa ZooMed, inclusive no histórico.",
        ],
    },
    "2.40.1": {
        "areas": ("ambiental",),
        "titulo": "Autoria das saídas de medicação",
        "mudancas": [
            "Em Estoque, consulte quem registrou cada nova saída e quem confirmou a baixa no VSATT.",
            "Na ficha do animal, confirme ou reabra a baixa ZooMed de uma entrega do estoque atual.",
            "Na lista de doentes, veja as quantidades, os saldos e a previsão de entrega de cada receita.",
        ],
    },
    "2.40.0": {
        "areas": ("ambiental",),
        "titulo": "Estoque, doentes e receitas da Esporotricose",
        "mudancas": [
            "Abra o Estoque pela aba principal. Em Doentes, consulte o tratamento e gere o mapa do bloqueio.",
            "Indique se a receita é aguardada do tutor ou do veterinário.",
            "O Estoque lista as saídas de medicação. Abra uma entrega para ver a receita vinculada.",
            "Administradores podem apagar visitas sem vínculo com a ficha de um animal doente.",
        ],
    },
    "2.39.1": {
        "areas": ("ambiental",),
        "titulo": "Histórico de entregas da Esporotricose",
        "mudancas": [
            "Consulte as entregas anteriores, as saídas do período e o saldo de cada fonte no estoque.",
            "Veja a última entrega e a situação da receita na lista. Use os filtros de entrega, período, fonte e anexos.",
        ],
    },
    "2.39.0": {
        "areas": ("ambiental",),
        "titulo": "Esporotricose em Visitas e Doentes",
        "mudancas": [
            "Na Vigilância Ambiental, consulte as visitas, os animais de campo e as localidades na aba Visitas.",
            "Em Doentes, acompanhe as fichas e consulte entradas, saídas e saldo por fonte.",
            "Depois de registrar a entrega no ZooMed, confirme a baixa na fila do estoque.",
        ],
    },
    "2.35.0": {
        "titulo": "Focos positivos por visita ao imóvel",
        "mudancas": [
            "Alterne entre focos por imóvel e amostras positivas na página Positividade de Coletas.",
            "Consulte os tubos do foco e exporte o mesmo recorte mostrado na tela.",
        ],
    },
    "2.34.2": {
        "titulo": "Mais logradouros para as posições aproximadas",
        "mudancas": [
            "As coletas sem número também podem usar as faces de logradouros do IBGE quando a via não consta na base local.",
        ],
    },
    "2.34.1": {
        "titulo": "Conferência de nomes de ruas nas coletas",
        "mudancas": [
            "A localização das coletas reconhece variantes conferidas de nomes de ruas quando o número e o quarteirão coincidem com o CNEFE.",
        ],
    },
    "2.34.0": {
        "titulo": "Posições aproximadas de coletas sem número",
        "mudancas": [
            "Coletas sem número podem aparecer entre o centro do quarteirão e o logradouro da visita, com um círculo tracejado.",
            "Use Confirmar posição no mapa ou a lista de posições pendentes para registrar o local correto.",
        ],
    },
    "2.33.1": {
        "titulo": "Leitura das coordenadas de dengue",
        "mudancas": [
            "A sincronização aceita coordenadas copiadas com uma vírgula no fim do campo.",
        ],
    },
    "2.33.0": {
        "titulo": "Folgas excepcionais e relatórios de pessoal",
        "mudancas": [
            "Registre folgas excepcionais com saldo insuficiente e acompanhe a compensação.",
            "Consulte saldos e lançamentos em tabelas e exporte o recorte para Excel ou PDF.",
        ],
    },
    "2.32.0": {
        "titulo": "Coletas pendentes no mapa e filtros de calor",
        "mudancas": [
            "Localize uma coleta pendente pelo painel e marque a posição diretamente no mapa.",
            "Filtre coletas por espécie e tipo de trabalho.",
            "Aplique os filtros da camada no painel de calor e ajuste raio, intensidade e opacidade.",
        ],
    },
    "2.31.0": {
        "titulo": "Folgas e Ausências no Controle de Pessoal",
        "mudancas": [
            "A aba Servidores reúne o cadastro e a situação funcional da equipe.",
            "Administradores podem conceder saldo com validade e registrar folgas de meio dia ou de dia inteiro.",
            "A miniagenda e o extrato mostram reservas, utilizações e faltas registradas.",
        ],
    },
    "2.30.3": {
        "titulo": "Ajuste visual das coletas do LIRAa",
        "mudancas": [
            "O superadmin pode corrigir no mapa a posição de tubos do LIRAa, além das demais coletas já localizadas.",
        ],
    },
    "2.30.2": {
        "titulo": "Mais coletas localizadas no GeoVSATT",
        "mudancas": [
            "As coletas podem usar registros próximos do CNEFE ou o cadastro de ovitrampas quando o endereço e o quarteirão coincidem.",
            "O mapa indica a fonte da coordenada da coleta.",
        ],
    },
    "2.30.1": {
        "titulo": "Etiquetas no eixo das ruas nos mapas de campo",
        "mudancas": [
            "Os nomes das ruas são posicionados diretamente sobre a via, priorizando os trechos que cruzam o raio.",
            "No Endemias, Pacientes de dengue reúne as notificações e as folhas de bloqueio de 200 m.",
            "No GeoVSATT, recolha os grupos de camadas, alterne as etiquetas e ajuste a posição de uma coleta de tubo.",
        ],
    },
    "2.30.0": {
        "titulo": "Bloqueios de campo e correção de pontos no mapa",
        "mudancas": [
            "Abra e recolha os grupos de camadas e controle as etiquetas de cada camada.",
            "Acesse Pacientes de dengue no Endemias para consultar as notificações e imprimir o bloqueio.",
            "Veja a contagem de coletas e endereços pendentes e ajuste a posição de um tubo no mapa.",
            "As folhas de campo destacam o raio, os quarteirões e as ruas.",
        ],
    },
    "2.29.1": {
        "titulo": "Coletas de tubo no Google Earth",
        "mudancas": [
            "Baixe o CSV com chaves e endereços para localizar coletas em lote no Google Earth na web.",
            "Valide o KML devolvido pelo Earth em Gerenciar camadas → Coletas de tubo.",
        ],
    },
    "2.29.0": {
        "titulo": "Gerenciamento de camadas e localização em tempo real",
        "mudancas": [
            "Gerenciar camadas reúne catálogo, importação, estilos, dengue e coletas nas abas do superadmin.",
            "Escolha a cor de uma camada pelo seletor ou defina regras por campo, como a localidade dos quarteirões.",
            "Minha localização acompanha a posição do aparelho até você parar o acompanhamento.",
            "Os tubos aparecem a partir de 2026. Coletas de PE usam a posição do cadastro, e o retorno do Google Earth aceita KML ou KMZ.",
        ],
    },
    "2.28.0": {
        "titulo": "Localização e bloqueios no GeoVSATT",
        "mudancas": [
            "Use Minha localização para mostrar a posição e a precisão do aparelho no mapa.",
            "Abra o mapa de bloqueio com raio de 200 m a partir de uma leitura positiva em Ovitrampas.",
            "Consulte o recorte dos quarteirões trabalhados a partir das visitas registradas.",
            "Quando configurado, o GeoVSATT consulta as abas anuais de dengue do Google Sheets para o setor autorizado.",
            "O superadmin pode baixar o CSV de endereços de coletas pendentes e importar as coordenadas conferidas.",
        ],
    },
    "2.27.3": {
        "titulo": "GeoVSATT no campo e sem conexão",
        "mudancas": [
            "Os detalhes das feições abrem em um painel com rolagem. A legenda lateral acompanha as cores do mapa.",
            "O mapa de calor usa as feições da camada selecionada. A busca de lugares usa Nominatim quando configurado.",
            "Instale o GeoVSATT e prepare uma cópia offline com camadas, base de ruas e ortofotos selecionadas.",
            "Use busca, detalhes, medições, filtros, exportação e composições a partir da cópia no aparelho.",
            "Filtre os quarteirões trabalhados por datas, tipo de trabalho e localidade dentro do período baixado.",
            "Salve o mapa de calor e os filtros da camada de origem junto à composição de impressão.",
            "Busque endereços completos do RG na cópia e continue usando o mapa durante a troca de versão.",
        ],
    },
    "2.26.0": {
        "titulo": "Simbologia e etiquetas no GeoVSATT",
        "mudancas": [
            "Escolha cor única, categorias ou faixas numéricas no estilo de uma camada.",
            "Monte a etiqueta com dois campos, prefixo e sufixo, e ajuste os limites de zoom e o contorno.",
            "Confira uma amostra do símbolo, da etiqueta e da legenda antes de salvar.",
        ],
    },
    "2.25.0": {
        "titulo": "Ortofotos no GeoVSATT",
        "mudancas": [
            "O superadmin pode importar ortofotos MBTiles do QGIS, conferir a amostra e publicar uma versão.",
            "A ortofoto publicada aparece no seletor Mapa-base com fonte, data, condições de uso e opção de enquadrar.",
            "Use a ortofoto nas composições para impressão. O download completo exige autorização própria.",
        ],
    },
    "2.24.0": {
        "titulo": "Quarteirões trabalhados no GeoVSATT",
        "mudancas": [
            "Filtre as visitas do Endemias e do LIRAa por período, tipo de trabalho e localidade.",
            "Consulte os totais por tipo e situação ao clicar no quarteirão da malha ativa.",
            "Preserve o recorte nas composições e nas exportações autorizadas em CSV, GeoJSON e KML.",
        ],
    },
    "2.23.0": {
        "titulo": "Raios de bloqueio de esporotricose no GeoVSATT",
        "mudancas": [
            "Ative os raios de 150 m e consulte a situação e a data do bloqueio no cadastro animal.",
            "Veja os quarteirões alcançados, com área integral ou parcial no raio e contagem de casos sobrepostos.",
            "Abra o mapa de bloqueio do caso no Ambiental a partir do ponto ou do contorno do raio.",
        ],
    },
    "2.22.0": {
        "titulo": "Busca postal e mapa-base vetorial no GeoVSATT",
        "mudancas": [
            "Em Rua → CEP, consulte códigos postais dos logradouros de Almirante Tamandaré via ViaCEP.",
            "O Registro Geográfico sugere ruas e números enquanto você digita e abre os detalhes do quarteirão.",
            "A base OpenStreetMap · OpenFreeMap está disponível no mapa e nas composições para impressão.",
        ],
    },
    "2.21.0": {
        "titulo": "Equipamentos e composições salvas no GeoVSATT",
        "mudancas": [
            "O superadmin pode criar e editar equipamentos públicos e pontos de interesse na camada versionada.",
            "Salve composições com recorte, layout, títulos, camadas e filtros para reabrir na sua conta.",
            "Os filtros incluem comparações de datas e números, além de campos vazios ou preenchidos.",
        ],
    },
    "2.20.0": {
        "titulo": "Composição e exportação de mapas no GeoVSATT",
        "mudancas": [
            "Personalize o mapa, as camadas, a imagem-base e a legenda para imprimir ou salvar em PDF.",
            "Desenhe uma área para estimar sua população com as residências cadastradas no Registro Geográfico.",
            "As contas autorizadas pelo superadmin podem exportar camadas em CSV, GeoJSON e KML.",
        ],
    },
    "2.19.0": {
        "titulo": "Cartografia, filtros e vigilância no GeoVSATT",
        "mudancas": [
            "O mapa usa a nova malha de quarteirões, localidades em polígonos e o limite municipal na abertura.",
            "Busque endereços com sugestões do Registro Geográfico. Abra os detalhes clicando na feição.",
            "O menu oferece Esri World Imagery, filtros por camada e opções de estilo por categoria.",
            "Ovitrampas, pontos estratégicos e ações com coordenadas estão disponíveis para os perfis autorizados.",
        ],
    },
    "2.18.0": {
        "titulo": "Importação e novas camadas no GeoVSATT",
        "mudancas": [
            "Os atalhos de importação abrem formulários próprios para arquivos GeoJSON.",
            "A busca tem uma opção explícita de CEP, consultada na BrasilAPI.",
            "O menu oferece imagens de satélite e uma camada restrita de Esporotricose animal.",
        ],
    },
    "2.17.0": {
        "titulo": "Busca e medições no GeoVSATT",
        "mudancas": [
            "Pesquise endereços do RG e encontre a localidade e o quarteirão.",
            "Consulte um CEP, use o zoom de aproximação e meça distâncias e áreas no mapa.",
            "O superadmin encontra os atalhos de importação em Gerenciar camadas.",
        ],
    },
    "2.16.0": {
        "titulo": "GeoVSATT começou a ganhar forma",
        "mudancas": [
            "O portal VSATT agora apresenta o novo acesso ao GeoVSATT.",
            "O mapa territorial inicial reúne quarteirões, localidades e logradouros já disponíveis.",
            "O superadmin pode importar GeoJSON, publicar versões e definir o acesso a cada camada.",
            "Endemias, Ambiental e GeoVSATT passam a mostrar avisos de boas-vindas e novidades.",
        ],
    },
}


def aviso_atual(setor=None):
    setor = setor or "endemias"
    geo = setor == "geo"
    release = RELEASES.get(APP_VERSION)
    if not release or setor not in release.get("areas", (setor,)):
        release = {"titulo": "Novidades do VSATT", "mudancas": []}
    return {
        "versao": APP_VERSION,
        "area": setor,
        "titulo": "Bem-vindo ao GeoVSATT" if geo else release["titulo"],
        "resumo": (
            "Este é o novo espaço cartográfico da Vigilância em Saúde. Use o menu de camadas, "
            "a busca territorial e o clique nos quarteirões para explorar os dados disponíveis."
            if geo
            else "Veja o que mudou nesta versão. Este aviso voltará a aparecer quando houver uma nova atualização."
        ),
        "mudancas": list(release["mudancas"]),
    }
