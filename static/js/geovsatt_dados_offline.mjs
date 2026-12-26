const semAcentos = valor => String(valor ?? '').normalize('NFKD').replace(/\p{Diacritic}/gu, '').toLowerCase();
const normalizar = valor => semAcentos(valor).replace(/[^a-z0-9]+/g, ' ').trim();
const numero = valor => String(valor ?? '').trim().replace(/^0+(?=\d)/, '').toLowerCase();
const nomeDaFeicao = (props, rotulo) => props[rotulo] ?? props.nome ?? props.NOME ?? props.Name ?? props.rotulo;
const temFonteDeCalor = (pacote, codigo) =>
  pacote.camadas.some(camada => camada.id === codigo && camada.tipo === 'ponto') && Object.hasOwn(pacote.dados, codigo);

const projetoNaCopia = (projeto, pacote) => {
  const dados = projeto.configuracao;
  const camadas = dados.camadas.filter(codigo => Object.hasOwn(pacote.dados, codigo));
  const fontes = new Set(camadas);
  const calorIndisponivel = dados.calor && !temFonteDeCalor(pacote, dados.calor.camada);
  if (dados.calor && !calorIndisponivel) fontes.add(dados.calor.camada);
  const baseIndisponivel = dados.base !== 'none' && !(dados.base === 'openfreemap' && pacote.openfreemap)
    && !pacote.ortofotos?.some(item => item.base === dados.base);
  const configuracao = {...dados, base: baseIndisponivel ? 'none' : dados.base, camadas,
    filtros: Object.fromEntries(Object.entries(dados.filtros || {}).filter(([id]) => fontes.has(id)))};
  if (calorIndisponivel) delete configuracao.calor;
  return {...projeto, camadas_indisponiveis: projeto.camadas_indisponiveis + dados.camadas.length - camadas.length,
    base_indisponivel: projeto.base_indisponivel || Boolean(baseIndisponivel),
    calor_indisponivel: Boolean(projeto.calor_indisponivel || calorIndisponivel), configuracao};
};

function numeroDeImovel(valor) {
  const texto = semAcentos(valor).replace(/\s/g, '');
  if (texto === 's/n' || texto === 'sn') return 'sn';
  return /^\d+[a-z]?$/.test(texto) ? numero(texto) : '';
}

function interpretarEndereco(texto, palavrasDaVia, palavrasDaLocalidade) {
  const ruaComComplementos = semAcentos(texto).trim()
    .replace(/(?:[,;\s-]+cep\s*|[,;\s]+)\d{5}-\d{3}$|[,;\s-]+cep\s*\d{8}$/, '')
    .replace(/,\s*brasil$/, '')
    .replace(/(?:,|\s+-|\s*\/)\s*(?:pr|parana)$/, '')
    .replace(/(?:,|\s+-)\s*almirante tamandare$/, '')
    .replace(/\bn(?:[º°.]|o\.?|umero)\s*(?=\d)/g, '')
    .replace(/\bs\s*\/\s*n\b/g, 'sn');
  const [rua, ...complementos] = ruaComComplementos.split(',');
  const via = palavrasDaVia(rua);
  if (via.join('').length < 3) return [];
  if (complementos.length) {
    const resto = complementos.join(',').replace(/^[\s,-]+/, '');
    const inicial = resto.match(/^(\d+[a-z]?|sn)(?=[\s,;-]|$)/);
    return [{via, numero: numeroDeImovel(inicial?.[0]),
      localidade: palavrasDaLocalidade(resto.slice(inicial?.[0].length || 0))}];
  }
  const consultas = [{via, numero: '', localidade: []}];
  for (let i = 1; i < via.length; i += 1) {
    const casa = numeroDeImovel(via[i]);
    if (casa) consultas.push({via: via.slice(0, i), numero: casa,
      localidade: palavrasDaLocalidade(via.slice(i + 1).join(' '))});
  }
  return consultas;
}

function conferePalavras(consulta, base) {
  if (!consulta.length) return true;
  return base.some((_, inicio) => consulta.every((palavra, i) => {
    const atual = base[inicio + i];
    return atual === palavra || (i === consulta.length - 1 && palavra.length >= 3 && atual?.startsWith(palavra));
  }));
}

function buscarEnderecos(pacote, entrada, limite) {
  const {abreviacoes = {r: 'rua', av: 'avenida', rod: 'rodovia', trav: 'travessa'},
    prefixos = ['rua', 'avenida', 'rodovia', 'estrada', 'travessa', 'alameda', 'viela']} = pacote.rg_vocabulario || {};
  const palavras = texto => normalizar(texto).split(' ').filter(Boolean)
    .map(palavra => Object.hasOwn(abreviacoes, palavra) ? abreviacoes[palavra] : palavra);
  const palavrasDaVia = texto => {
    const via = palavras(texto);
    while (prefixos.includes(via[0])) via.shift();
    return via;
  };
  const palavrasDaLocalidade = texto => {
    const parte = palavras(texto);
    return ['bairro', 'localidade'].includes(parte[0]) ? parte.slice(1) : parte;
  };
  const consultas = interpretarEndereco(entrada.q, palavrasDaVia, palavrasDaLocalidade);
  if (!consultas.length) return [];
  const enderecos = new Map();
  const vias = new Map();
  const localidades = new Map();
  for (const [chave, bloco] of Object.entries(pacote.rg || {})) {
    for (const item of bloco.registros) {
      if (!item.logradouro || item.tipo === 'REF') continue;
      const local = item.localidade || bloco.localidade.nome;
      if (!vias.has(item.logradouro)) vias.set(item.logradouro, palavrasDaVia(item.logradouro));
      if (!localidades.has(local)) localidades.set(local, palavrasDaLocalidade(local));
      const via = vias.get(item.logradouro);
      const localidade = localidades.get(local);
      const casa = numeroDeImovel(item.numero);
      const rua = via.join(' ');
      for (const consulta of consultas) {
        const porNumero = Boolean(consulta.numero);
        const numeroExato = casa === consulta.numero;
        if (porNumero && !(entrada.sugestao ? casa.startsWith(consulta.numero) : numeroExato)) continue;
        if (!conferePalavras(consulta.via, via) || !conferePalavras(consulta.localidade, localidade)) continue;
        const viaExata = consulta.via.length === via.length && consulta.via.at(-1) === via.at(-1);
        const prioridade = (porNumero ? 8 : 0) + (viaExata ? 4 : 0) +
          (consulta.localidade.length ? 2 : 0) + (porNumero && numeroExato ? 1 : 0);
        const id = [chave, rua, porNumero ? casa : ''].join('|');
        const encontrado = enderecos.get(id);
        if (encontrado && encontrado.prioridade >= prioridade) {
          if (porNumero) encontrado.resultado.imoveis.add(item.id_imovel);
          continue;
        }
        enderecos.set(id, {prioridade, porNumero, resultado: {tipo: 'endereco',
          titulo: porNumero ? item.logradouro + ', ' + item.numero : item.logradouro,
          logradouro: item.logradouro, subtitulo: local + ' · Q. ' + bloco.quarteirao + ' · RG offline',
          id_localidade: Number(chave.split(':')[0]), quarteirao: bloco.quarteirao, chave,
          imoveis: new Set(porNumero ? [item.id_imovel] : [])}});
      }
    }
  }
  const ordenados = [...enderecos.values()].sort((a, b) => b.prioridade - a.prioridade ||
    a.resultado.titulo.localeCompare(b.resultado.titulo, 'pt-BR') ||
    a.resultado.subtitulo.localeCompare(b.resultado.subtitulo, 'pt-BR'));
  return ordenados.filter(item => !ordenados[0]?.porNumero || item.porNumero).slice(0, limite)
    .map(({resultado}) => ({...resultado, imoveis: [...resultado.imoveis].sort((a, b) => a - b).slice(0, 100)}));
}

function buscar(pacote, entrada) {
  const termo = normalizar(entrada.q);
  if (termo.length < 2 || (entrada.sugestao && termo.length < 3)) return [];
  const limite = entrada.sugestao ? 7 : 30;
  const blocoExplicito = termo.match(/^(?:quarteirao|q) ([\da-z ]+)$/);
  if (!blocoExplicito && pacote.rg) {
    const enderecos = buscarEnderecos(pacote, entrada, limite);
    if (enderecos.length) return enderecos;
  }
  const resultados = [];
  const blocos = new Set();
  for (const camada of pacote.camadas) {
    for (const feature of pacote.dados[camada.id].features) {
      const props = feature.properties || {};
      const nome = nomeDaFeicao(props, camada.estilo?.rotulo);
      if (camada.id === 'quarteiroes') {
        const {chave, id_quart, Localidade: id, Localidade_nome: local} = props;
        const confere = blocoExplicito ? numero(blocoExplicito[1]) === numero(id_quart)
          : normalizar([local, id_quart].join(' ')).includes(termo);
        if (!confere || (chave && blocos.has(chave))) continue;
        if (chave) blocos.add(chave);
        resultados.push({tipo: chave && Object.hasOwn(pacote.rg || {}, chave) ? 'quarteirao' : 'feicao',
          titulo: 'Quarteirão ' + id_quart, subtitulo: local,
          id_localidade: id, quarteirao: id_quart, chave, camada: camada.id, feature});
      } else if (!blocoExplicito && nome && normalizar(nome).includes(termo)) {
        resultados.push({tipo: camada.id === 'localidades' ? 'localidade' : 'feicao', titulo: nome, subtitulo: camada.nome,
          id_localidade: props.id_localidade, camada: camada.id, feature});
      }
      if (resultados.length >= limite) return resultados;
    }
  }
  return resultados;
}

function areaAssinada(anel) {
  const [x0, y0] = anel[0];
  return anel.reduce((total, [x, y], i) => {
    const [u, v] = anel[(i + 1) % anel.length];
    return total + (x - x0) * (v - y0) - (u - x0) * (y - y0);
  }, 0) / 2;
}

const areaAnel = anel => Math.abs(areaAssinada(anel));
const area = multi => multi.reduce((total, poligono) => total + poligono.reduce((soma, anel, i) =>
  soma + (i ? -1 : 1) * areaAnel(anel), 0), 0);
const caixa = multi => {
  const limites = [Infinity, Infinity, -Infinity, -Infinity];
  for (const poligono of multi) for (const anel of poligono) for (const [x, y] of anel) {
    limites[0] = Math.min(limites[0], x);
    limites[1] = Math.min(limites[1], y);
    limites[2] = Math.max(limites[2], x);
    limites[3] = Math.max(limites[3], y);
  }
  return limites;
};

function cruza(a, b, c, d) {
  const orientacao = (p, q, r) => Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]));
  const entre = (p, q, r) => [0, 1].every(i => Math.min(p[i], q[i]) <= r[i] && r[i] <= Math.max(p[i], q[i]));
  const ac = orientacao(a, b, c), ad = orientacao(a, b, d), ca = orientacao(c, d, a), cb = orientacao(c, d, b);
  return (ac * ad < 0 && ca * cb < 0) || (!ac && entre(a, b, c)) || (!ad && entre(a, b, d))
    || (!ca && entre(c, d, a)) || (!cb && entre(c, d, b));
}

export function estimar(pacote, pontos, incluir, operacoes) {
  if (!pacote.populacao || !Array.isArray(pontos) || pontos.length < 3 || pontos.length > 120
      || pontos.some(p => !Array.isArray(p) || p.length !== 2 || !p.every(Number.isFinite)
        || Math.abs(p[0]) > 180 || Math.abs(p[1]) > 90)) throw Error('Desenhe uma área válida com 3 a 120 vértices.');
  const repetidos = new Set(pontos.map(p => p.join(','))).size !== pontos.length;
  for (let i = 0; i < pontos.length; i++) for (let j = i + 2; j < pontos.length; j++) {
    if (i === 0 && j === pontos.length - 1) continue;
    if (cruza(pontos[i], pontos[i + 1], pontos[j], pontos[(j + 1) % pontos.length])) {
      throw Error('Desenhe uma área sem cruzamentos.');
    }
  }
  if (repetidos || !areaAnel(pontos)) throw Error('Desenhe uma área com vértices distintos.');
  const anel = [...pontos, pontos[0]];
  const limite = caixa([[anel]]);
  const blocos = new Map();
  const dados = pacote.dados.quarteiroes;
  for (const [i, feature] of dados.features.entries()) {
    const props = feature.properties || {};
    const geo = feature.geometry;
    if (!geo || !['Polygon', 'MultiPolygon'].includes(geo.type)) continue;
    const chave = props.chave || i;
    const coords = geo.type === 'Polygon' ? [geo.coordinates] : geo.coordinates;
    if (!blocos.has(chave)) blocos.set(chave, {formas: [], props});
    blocos.get(chave).formas.push(coords);
  }
  let com = 0, sem = 0, parciais = 0, residencias = 0;
  for (const {formas, props} of blocos.values()) {
    if (formas.every(forma => {
      const b = caixa(forma);
      return b[0] > limite[2] || b[2] < limite[0] || b[1] > limite[3] || b[3] < limite[1];
    })) continue;
    const forma = operacoes.union(...formas);
    const ocupada = area(operacoes.intersection(forma, [anel]));
    if (ocupada <= 0) continue;
    if (!props.imoveis) {
      sem += 1;
      continue;
    }
    const proporcao = Math.min(1, ocupada / area(forma));
    com += 1;
    parciais += Number(proporcao < .999999);
    residencias += proporcao * (Number(incluir ? props.residencias_reais : props.residencias_sem_condominio) || 0);
  }
  const {media, fonte} = pacote.populacao;
  const pessoas = residencias * media;
  const arredondado = pessoas % 1 === .5 && Math.floor(pessoas) % 2 === 0 ? Math.floor(pessoas) : Math.round(pessoas);
  return {
    populacao_estimada: com ? arredondado : null, residencias_equivalentes: com ? Number(residencias.toFixed(2)) : null,
    quarteiroes_com_cadastro: com, quarteiroes_sem_cadastro: sem, quarteiroes_parciais: parciais,
    media_pessoas_por_residencia: media, fonte_populacao: fonte, origem_malha: dados.metadata.origem,
  };
}

function dataIso(valor) {
  return /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(valor) && !valor.startsWith('0000-') &&
    Number.isFinite(Date.parse(valor)) && new Date(valor).toISOString().slice(0, 10) === valor;
}

function consultarTrabalhos(original, historico, parametros) {
  if (!historico || !parametros.size) return original;
  const {periodo, malha, dias} = historico;
  const consulta = {
    inicio: parametros.get('inicio') || periodo.inicio,
    fim: parametros.get('fim') || periodo.fim,
    tipo: (parametros.get('tipo') || '').trim().toUpperCase(),
    localidade: (parametros.get('localidade') || '').trim(),
  };
  const {inicio, fim, tipo, localidade} = consulta;
  if (!dataIso(inicio) || !dataIso(fim) || inicio > fim) {
    throw Error('Informe datas válidas para o período das visitas.');
  }
  if (inicio < periodo.inicio || fim > periodo.fim) {
    const formatar = valor => valor.split('-').reverse().join('/');
    throw Error('Consulte datas de ' + formatar(periodo.inicio) + ' a ' + formatar(periodo.fim) + ', período desta cópia.');
  }
  if (tipo && !/^[A-Z0-9_-]{1,24}$/.test(tipo)) throw Error('O tipo de trabalho é inválido.');
  if (localidade && !/^[1-9][0-9]{0,17}$/.test(localidade)) throw Error('A localidade é inválida.');

  const grupos = new Map();
  let total = 0;
  for (const dia of dias) {
    if (dia.dia < inicio || dia.dia > fim || (tipo && dia.tipo !== tipo) ||
      (localidade && dia.localidade !== localidade)) continue;
    total += dia.total;
    if (!Object.hasOwn(malha, dia.chave)) continue;
    if (!grupos.has(dia.chave)) {
      grupos.set(dia.chave, {tipos: new Map(), total: 0, normais: 0, fechadas: 0, recuperadas: 0, ultimo: ''});
    }
    const grupo = grupos.get(dia.chave);
    grupo.tipos.set(dia.tipo, (grupo.tipos.get(dia.tipo) || 0) + dia.total);
    for (const campo of ['total', 'normais', 'fechadas', 'recuperadas']) grupo[campo] += dia[campo];
    if (dia.dia > grupo.ultimo) grupo.ultimo = dia.dia;
  }
  const rotulos = new Map(original.metadata.tipos.map(({codigo, nome}) => [codigo, nome]));
  const rotulo = codigo => rotulos.get(codigo) || codigo;
  const features = [];
  let comMalha = 0;
  for (const [chave, forma] of Object.entries(malha)) {
    const grupo = grupos.get(chave);
    if (!grupo) continue;
    comMalha += grupo.total;
    const codigos = [...grupo.tipos.keys()].sort();
    features.push({...forma, properties: {...forma.properties,
      rotulo: 'Q. ' + forma.properties.id_quart,
      atividade: codigos.length > 1 ? 'Mais de um tipo' : rotulo(codigos[0]),
      tipos_registrados: codigos.map(codigo => rotulo(codigo) + ' (' + grupo.tipos.get(codigo) + ')').join(', '),
      total_registros: grupo.total, visitas_normais: grupo.normais,
      visitas_fechadas: grupo.fechadas, visitas_recuperadas: grupo.recuperadas,
      visitas_outras_situacoes: grupo.total - grupo.normais - grupo.fechadas - grupo.recuperadas,
      ultimo_registro: grupo.ultimo,
    }});
  }
  return {...original, features, metadata: {...original.metadata, consulta,
    registros_no_recorte: total, registros_com_malha: comMalha, registros_sem_malha: total - comMalha,
  }};
}

export function criarApiLocal(pacote, projetos, gravar, operacoes) {
  let alterados = projetos;
  const combinados = () => new Map([...pacote.composicoes || [], ...alterados].map(item => [item.id_composicao, item]));
  return async (caminho, opcoes = {}) => {
    const url = new URL(caminho, 'https://geovsatt.invalid');
    const rota = url.pathname.split('/').slice(3);
    const carga = opcoes.body ? JSON.parse(opcoes.body) : {};
    const [recurso, id, extra] = rota.map(decodeURIComponent);
    switch (recurso) {
      case 'camadas':
        if (id === 'quarteiroes_trabalhados' && Object.hasOwn(pacote.dados, id)) {
          return consultarTrabalhos(pacote.dados[id], pacote.historico_trabalhos, url.searchParams);
        }
        if (Object.hasOwn(pacote.dados, id)) return pacote.dados[id];
        throw Error('Esta camada não está nesta cópia.');
      case 'busca':
        return {resultados: buscar(pacote, carga)};
      case 'quarteiroes':
        if (Object.hasOwn(pacote.rg || {}, id + ':' + extra)) return pacote.rg[id + ':' + extra];
        throw Error('A ficha de endereço deste quarteirão não está na cópia.');
      case 'populacao':
        return estimar(pacote, carga.pontos, carga.incluir_condominios, operacoes);
      case 'composicoes': {
        const projetosAtuais = combinados();
        const anterior = projetosAtuais.get(Number(id));
        if (opcoes.method === 'POST' || opcoes.method === 'PUT') {
          if (id && (!anterior || anterior.atualizada_em !== carga.atualizada_em)) {
            throw Error('Abra a composição novamente antes de salvar.');
          }
          if (carga.calor != null) {
            const {camada, raio, ponderar_ovos: ponderar, intensidade, opacidade} = carga.calor;
            if (!temFonteDeCalor(pacote, camada) || !Number.isInteger(raio) || raio < 16 || raio > 64 ||
              typeof ponderar !== 'boolean' || (ponderar && camada !== 'ovitrampas') ||
              (intensidade !== undefined && (!Number.isInteger(intensidade) || intensidade < 25 || intensidade > 200)) ||
              (opacidade !== undefined && (!Number.isInteger(opacidade) || opacidade < 15 || opacidade > 100))) {
              throw Error('A composição contém um mapa de calor inválido ou indisponível.');
            }
            carga.calor = {camada, raio, ponderar_ovos: ponderar};
            if (intensidade !== undefined) carga.calor.intensidade = intensidade;
            if (opacidade !== undefined) carga.calor.opacidade = opacidade;
          }
          const locais = Array.from(projetosAtuais.keys()).filter(chave => chave < 0);
          const proximo = id ? Number(id) : Math.min(0, ...locais) - 1;
          delete carga.atualizada_em;
          const item = {id_composicao: proximo, atualizada_em: new Date().toISOString(),
            camadas_indisponiveis: 0, base_indisponivel: false, configuracao: carga};
          const novos = [...alterados.filter(atual => atual.id_composicao !== proximo), item];
          await gravar(novos);
          alterados = novos;
          return {id_composicao: proximo, titulo: carga.titulo, atualizada_em: item.atualizada_em};
        }
        if (id) {
          if (!anterior) throw Error('A composição não está nesta cópia.');
          return projetoNaCopia(anterior, pacote);
        }
        return [...projetosAtuais.values()].sort((a, b) => b.atualizada_em.localeCompare(a.atualizada_em))
          .map(item => ({...item, titulo: item.configuracao.titulo}));
      }
      default:
        throw Error('Esta consulta precisa de conexão.');
    }
  };
}

function wkt(geo) {
  if (!geo) return '';
  const tupla = p => p.join(' ');
  const grupo = (p, serializar) => '(' + p.map(serializar).join(', ') + ')';
  const linha = p => grupo(p, tupla);
  const area = p => grupo(p, linha);
  const tipos = {Point: p => '(' + tupla(p) + ')', MultiPoint: linha, LineString: linha,
    MultiLineString: area, Polygon: area, MultiPolygon: p => grupo(p, area)};
  return Object.hasOwn(tipos, geo.type) ? geo.type.toUpperCase() + ' ' + tipos[geo.type](geo.coordinates) : '';
}

const valor = item => item == null ? '' : typeof item === 'object' ? JSON.stringify(item) : String(item);
const csv = item => {
  let texto = valor(item);
  if (typeof item !== 'number' && (/^[\t\r\n]/.test(texto) || /^\s*[=+@-]/.test(texto))) texto = "'" + texto;
  return '"' + texto.replaceAll('"', '""') + '"';
};
const xml = item => valor(item).replace(/[^\u0009\u000a\u000d\u0020-\uD7FF\uE000-\uFFFD\u{10000}-\u{10FFFF}]/gu, '')
  .replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
const kmlCoord = pontos => '<coordinates>' + pontos.map(p => p.join(',')).join(' ') + '</coordinates>';

function kmlGeo(geo) {
  if (!geo) return '';
  const {type, coordinates} = geo;
  if (type.startsWith('Multi')) return '<MultiGeometry>' + coordinates.map(p =>
    kmlGeo({type: type.slice(5), coordinates: p})).join('') + '</MultiGeometry>';
  if (type === 'Point') return '<Point>' + kmlCoord([coordinates]) + '</Point>';
  if (type === 'LineString') return '<LineString>' + kmlCoord(coordinates) + '</LineString>';
  if (type === 'Polygon') {
    return '<Polygon>' + coordinates.map((anel, i) => {
      const tipo = i ? 'innerBoundaryIs' : 'outerBoundaryIs';
      const orientado = (areaAssinada(anel) > 0) === (i === 0) ? anel : [...anel].reverse();
      return '<' + tipo + '><LinearRing>' + kmlCoord(orientado) + '</LinearRing></' + tipo + '>';
    }).join('') + '</Polygon>';
  }
  return '';
}

export function exportar(camada, dados, formato) {
  if (formato === 'geojson') return new Blob([JSON.stringify(dados)], {type: 'application/geo+json'});
  if (formato === 'csv') {
    const campos = [...new Set(dados.features.flatMap(f => Object.keys(f.properties || {})))].sort();
    let geometria = 'geometria_wkt_epsg4326';
    while (campos.includes(geometria)) geometria += '_';
    const linhas = [campos.concat(geometria).map(csv).join(';')];
    for (const f of dados.features) linhas.push([...campos.map(campo => f.properties?.[campo]), wkt(f.geometry)].map(csv).join(';'));
    return new Blob(['\uFEFF', linhas.join('\r\n')], {type: 'text/csv;charset=utf-8'});
  }
  const itens = dados.features.map((f, i) => {
    const props = f.properties || {};
    const titulo = nomeDaFeicao(props, camada.estilo?.rotulo) ?? 'Feição ' + (i + 1);
    const atributos = Object.entries(props).filter(([, v]) => v != null)
      .map(([k, v]) => '<Data name="' + xml(k) + '"><value>' + xml(v) + '</value></Data>').join('');
    return '<Placemark><name>' + xml(titulo) + '</name><ExtendedData>' + atributos + '</ExtendedData>'
      + kmlGeo(f.geometry) + '</Placemark>';
  });
  return new Blob(['<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>',
    xml(camada.nome), '</name>', ...itens, '</Document></kml>'], {type: 'application/vnd.google-earth.kml+xml'});
}

export async function lerBaseVetorial(fluxo, limite, progresso, copia) {
  const leitor = fluxo.getReader();
  const decoder = new TextDecoder();
  let trecho = '';
  let recebido = 0;
  let total;
  let base;
  let encerrado = false;
  const recursos = Object.create(null);
  function processar(linha) {
    const item = JSON.parse(linha);
    if (item.erro) throw Error(item.erro);
    if (encerrado) throw Error('O download retornou dados após a confirmação.');
    if (item.reutilizar && !base && copia?.versao === item.reutilizar) {
      base = copia;
      encerrado = true;
    } else if (item.estilo && !base) {
      total = item.total;
      base = {estilo: item.estilo, recorte: item.recorte, recursos, versao: item.versao, total};
      progresso(0, total);
    } else if (item.chave && base) {
      if (typeof item.dados !== 'string' || Object.hasOwn(recursos, item.chave)) {
        throw Error('A base retornou um recurso inválido.');
      }
      recursos[item.chave] = item.dados;
      recebido += 1;
      if (recebido % 5 === 0 || recebido === total) progresso(recebido, total);
    } else if (item.concluido && base && total === recebido) {
      encerrado = true;
    } else if (!item.preparando) {
      throw Error('A base offline retornou um formato desconhecido.');
    }
  }
  try {
    for (;;) {
      const {done, value} = await leitor.read();
      if (done) break;
      limite -= value.byteLength;
      if (limite < 0) throw Error('A base ultrapassou o espaço disponível no pacote.');
      trecho += decoder.decode(value, {stream: true});
      const linhas = trecho.split('\n');
      trecho = linhas.pop();
      for (const linha of linhas) if (linha) processar(linha);
    }
    trecho += decoder.decode();
    if (trecho.trim()) processar(trecho);
    if (!encerrado) throw Error('O download da base foi interrompido. A cópia anterior permanece disponível.');
    return base;
  } finally {
    await leitor.cancel().catch(() => {});
  }
}
