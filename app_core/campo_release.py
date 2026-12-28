"""Informações da versão para quem já preparou o aplicativo de campo."""

import re

from app_core.version import APP_VERSION


RESUMOS = {
    "2.68.1": [
        "Na visita de PE, informe a quantidade de BTI uma única vez, em gramas.",
        "Visitas de hoje inclui as recebidas para revisão e as já registradas.",
    ],
    "2.68.0": [
        "Confira o código do aparelho na Central para identificar envios pendentes com a gestão.",
        "Ative os avisos de coleta em cada aparelho compatível.",
    ],
    "2.67.0": [
        "A Central reúne as pendências, os rascunhos e a produção de campo.",
        "A ficha do RG tem tabela completa no tablet e lista compacta no celular.",
        "A administração pode corrigir os envios e aceitar os registros elegíveis em lote.",
        "As cópias offline são atualizadas por componente. A ortofoto pode retomar do último lote recebido.",
    ],
    "2.64.2": ["A Central preserva a ortofoto já baixada ao atualizar o aplicativo."],
    "2.64.1": ["A Agenda mostra as cores e a legenda do calendário de ovitrampas."],
    "2.64.0": ["A Agenda da Central mostra o calendário de ovitrampas e os feriados cadastrados."],
    "2.63.0": ["Prepare a Central para baixar a ortofoto AMEP 2023 e usá-la offline no mapa de ovitrampas."],
    "2.56.0": ["Retire materiais e consulte seus comprovantes com conexão à internet."],
    "2.53.2": ["Condomínios abre na própria Territorialização."],
    "2.53.1": ["Condomínios passa a integrar Territorialização."],
    "2.53.0": ["Cadastro de condomínios e consulta no GeoVSATT."],
    "2.52.0": ["O mapa de ovitrampas permite ocultar os quarteirões e seus números."],
    "2.51.0": ["O mapa de ovitrampas oferece Protomaps offline e ruas Esri online."],
    "2.50.0": ["A Central renova o acesso offline por 30 dias e indica atualizações disponíveis."],
    "2.49.3": ["A pausa dos avisos de versão também vale para instalações antigas da Central de campo."],
    "2.49.2": ["O mapa de ovitrampas abre em tela inteira com o OpenFreeMap alinhado às feições."],
    "2.49.1": ["A preparação offline baixa o OpenFreeMap. O mapa ganhou pontos numerados e controles de visualização."],
    "2.49.0": [
        "O mapa de ovitrampas permite baixar uma área do OpenFreeMap e oferece imagens Esri com conexão.",
        "As armadilhas têm cor distinta do GPS. A rota segue o diário e o mapa gira com dois dedos.",
    ],
    "2.48.1": [
        "O mapa de ovitrampas tem filtros recolhíveis e rótulos alinhados às ruas.",
        "Pressione o mapa para copiar coordenadas e limpar o ponto depois.",
    ],
    "2.48.0": [
        "Minhas visitas ganhou mais filtros, total no período e detalhes dos registros.",
        "Abra Mapa de ovitrampas para filtrar por diário, acompanhar o GPS e copiar coordenadas.",
    ],
    "2.46.0": [
        "O card Registro Geográfico (RG) abre uma consulta dos imóveis por quarteirão.",
        "Busque pelo número ou navegue por localidade. Prepare a Central para baixar a tabela e usá-la offline.",
    ],
    "2.45.1": [
        "Minhas visitas agora aparece no mesmo padrão de card azul dos Diários de campo.",
    ],
    "2.45.0": [
        "Abra Minhas visitas para consultar seu histórico e acompanhar a revisão dos diários.",
        "Busque por logradouro, quarteirão ou número do envio.",
        "Os resumos recentes ficam disponíveis depois de preparar a Central para uso offline.",
    ],
    "2.44.0": [
        "Abra o card Diários de campo para ver os formulários. A Central tem um atalho próprio de instalação e uso offline.",
        "Prepare o aparelho com sua conta para abrir a Central e preencher os diários sem internet.",
        "O sininho de Endemias volta a mostrar os resultados das coletas. A ajuda orienta como instalar e sincronizar.",
    ],
    "2.43.0": [
        "A Central de campo reúne os formulários e os recursos deste aparelho.",
        "Ao salvar ou enviar uma visita, o próximo formulário abre no topo. Os dados de contexto vêm do último envio.",
    ],
    "2.21.0": [
        "O GeoVSATT passou a salvar composições e permite o cadastro manual de equipamentos pelo superadmin.",
    ],
    "2.20.0": [
        "O GeoVSATT ganhou composição de mapas para impressão, população por área e exportação de camadas autorizadas.",
    ],
    "2.19.0": [
        "O GeoVSATT ganhou filtros por camada, sugestões de endereço do RG e a opção Esri World Imagery.",
    ],
    "2.18.0": [
        "O GeoVSATT ganhou importação de camadas, busca explícita por CEP e satélite Sentinel-2.",
    ],
    "2.17.0": [
        "No portal GeoVSATT, busque endereços do RG e consulte CEPs.",
    ],
    "2.16.0": [
        "O portal VSATT agora apresenta o acesso ao novo GeoVSATT.",
        "Endemias, Ambiental e GeoVSATT passam a mostrar avisos de boas-vindas e novidades.",
    ],
    "2.14.2": [
        "Compatibilidade com o cadastro de avisos nas versões atuais do Chrome para Android.",
        "O sininho confirma o agendamento do teste e informa se o serviço aceitou o envio.",
    ],
    "2.14.1": [
        "O superadmin pode testar os avisos neste aparelho pelo sininho.",
        "O aviso de atualização fica centralizado e reúne as mudanças das versões que o aparelho pulou.",
    ],
    "2.14.0": [
        "A conta do piloto pode autorizar e testar avisos de campo com o app fechado no Chrome para Android.",
    ],
    "2.13.1": [
        "Agora você pode apagar seus rascunhos de visita no formulário e na lista de rascunhos.",
    ],
    "2.13.0": [
        "Novo nome e logo do Endemias no aplicativo instalado.",
        "RG por localidade e quarteirão, com uma linha por imóvel e ruas disponíveis offline.",
        "Sininho com os resultados dos tubos coletados pela sua equipe.",
    ],
}


def atual():
    return {"versao": APP_VERSION, "mudancas": RESUMOS.get(APP_VERSION, [])}


def _numero(versao):
    if not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){2}", versao):
        return ()
    return tuple(map(int, versao.split(".")))


def historico(desde):
    instalada, atual = _numero(desde), _numero(APP_VERSION)
    return [
        {"versao": versao, "mudancas": RESUMOS[versao]}
        for versao in sorted(RESUMOS, key=_numero, reverse=True)
        if instalada < _numero(versao) <= atual
    ]
