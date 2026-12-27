(() => {
  'use strict';
  const root = document.getElementById('campo-minhas-visitas');
  if (!root) return;
  const owner = Number(root.dataset.usuario);
  const $ = id => document.getElementById('campo-visitas-' + id);
  const form = $('filtros');
  const filtros = ['inicio', 'fim', 'tipo', 'status', 'busca', 'localidade', 'equipe',
    'imovel', 'situacao_imovel', 'coleta', 'tubo', 'morador'];
  const privados = ['morador', 'tubo', 'situacao_imovel'];
  const atividades = new Map(Array.from(form.elements.tipo.options, o => [o.value, o.text]));
  const situacoes = new Map(Array.from(form.elements.status.options, o => [o.value, o.text]));
  const rg = 'rg_atualizacao';
  const emAndamento = ['enviado','em_revisao','aprovado'];
  const atalhos = [...root.querySelectorAll('[data-situacao]')];
  const inicio = new URLSearchParams(location.search);
  for (const campo of filtros) form.elements[campo].value = (privados.includes(campo) ? null : inicio.get(campo)) || '';
  let pagina = Math.max(Number.parseInt(inicio.get('pagina'), 10) || 1, 1);
  let controle;
  let bloqueado = false;

  function dataLocal(valor) {
    const data = new Date(valor);
    return String(data.getFullYear()) + '-' + String(data.getMonth() + 1).padStart(2, '0')
      + '-' + String(data.getDate()).padStart(2, '0');
  }

  const normalizar = valor => String(valor ?? '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '')
    .toLowerCase().replace(/[^a-z0-9]/g, '');

  function correspondeBusca(item, busca) {
    if (!busca) return true;
    const numero = busca.match(/^(quarteirao|quadra|envio)?([0-9]+)$/);
    if (numero) {
      const [, categoria, valor] = numero;
      const campos = [];
      if (categoria !== 'envio') campos.push(item.quarteirao);
      if (categoria !== 'quarteirao' && categoria !== 'quadra' && !item.origem) campos.push(item.id);
      return campos.some(campo => /^\d+$/.test(String(campo)) &&
        String(campo).replace(/^0+/, '') === valor.replace(/^0+/, ''));
    }
    return [item.logradouro, item.endereco, item.localidade, item.id].some(campo => normalizar(campo).includes(busca));
  }

  function resumoLocal(row, pacote) {
    const payload = row.payload || {};
    const valores = Object.entries(payload.values || {});
    const obter = re => valores.find(([campo, valor]) =>
      valor && re.test(normalizar(campo.split('/').at(-1))))?.[1];
    if (row.tipo === rg) {
      return { id: row.servidor_id, tipo: rg, data: payload.data_atualizacao || dataLocal(row.atualizado_em),
        status: row.pendente_envio ? (row.erro ? 'corrigir' : row.status === 'enviado' ? 'fila' : 'rascunho')
          : row.servidor_status || row.status, localidade: payload.localidade, quarteirao: payload.quarteirao,
        logradouro: [...new Set((payload.linhas || []).map(linha => linha.logradouro).filter(Boolean))].join(' · '),
        href: row.pendente_envio && (row.status==='rascunho'||row.erro)
          ? '/formularios/rg-campo?local='+encodeURIComponent(row.uuid) : '/formularios/rg-campo?aba=envios' };
    }

    const cache = pacote?.esquemas?.[row.tipo];
    function achatar(nodes) {
      return (nodes || []).flatMap(node => node.children ? achatar(node.children) : [node]);
    }
    const dia = acharData(achatar(cache?.nodes), payload.values) ||
      obter(/^(data|digiteadata|datavisita|datadavisita|datadacoleta)$/);
    return { id: row.id, tipo: 'kobo_' + row.tipo, data: String(dia || dataLocal(row.atualizado)).slice(0, 10),
      status: row.status === 'recebido' ? 'enviado' : row.status,
      localidade: payload.referencia_campo?.localidade || obter(/^(vsatt)?localidade/),
      quarteirao: payload.referencia_campo?.quarteirao || obter(/^(vsatt)?quarteir/),
      logradouro: payload.referencia_campo?.logradouro || obter(/^(vsatt)?logradouro/),
      href: row.status === 'recebido' ? null : '/formularios/kobo/' + encodeURIComponent(row.tipo)
        + '?local=' + encodeURIComponent(row.uuid) };
  }

  function acharData(nodes, values) {
    return nodes.filter(node => node.kind === 'date').map(node => values?.[node.path]).find(Boolean);
  }

  function elemento(tag, texto, classe) {
    const node = document.createElement(tag);
    node.textContent = texto;
    if (classe) node.className = classe;
    return node;
  }

  function card(item) {
    const li = elemento('li', '', 'campo-visita');
    li.dataset.status = item.status;
    const endereco = item.tipo === rg ? '' : item.endereco || item.logradouro;
    const detalhes=document.createElement('details');
    detalhes.setAttribute('name','campo-minhas-visitas-detalhes');
    li.append(detalhes);
    const resumo=elemento('summary','','campo-visita-resumo');
    const dia = item.data ? item.data.split('-').reverse().join('/') : 'Data não informada';
    const dados = elemento('span', '', 'campo-visita-dados');
    dados.append(elemento('strong', atividades.get(item.tipo)),
      elemento('span', [dia, item.localidade, item.quarteirao ? 'Quarteirão ' + item.quarteirao : '']
        .filter(Boolean).join(' · '), 'campo-visita-meta'),
      elemento('span', situacoes.get(item.status), 'campo-visita-situacao'));
    resumo.append(dados);
    const seta=elemento('span','','campo-central-chevron');
    seta.setAttribute('aria-hidden','true');
    resumo.append(seta);
    detalhes.append(resumo);
    const corpo = elemento('div', '', 'campo-visita-conteudo');
    detalhes.append(corpo);
    const passos = elemento('ol', '', 'campo-visita-passos');
    passos.setAttribute('aria-label', 'Andamento do registro');
    const locais = {
      rascunho: ['Rascunho salvo'],
      fila: ['Rascunho salvo', 'Aguardando conexão para enviar'],
      corrigir: ['Rascunho salvo', 'Falha no envio']
    };
    let etapas = locais[item.status];
    if (!etapas) {
      etapas = item.origem ? ['Registrado oficialmente'] : ['Recebido pelo sistema'];
      if (!item.origem && item.status !== 'enviado')
        etapas.push(item.status==='em_revisao'?'Em revisão':'Revisado pela administração');
      if (!item.origem && item.status==='aprovado') etapas.push('Aguardando registro oficial');
      if (!item.origem && item.status==='oficializado') etapas.push('Registrado oficialmente');
    }
    for(const [i, etapa] of etapas.entries()){
      const passo=elemento('li',etapa);
      if(i===etapas.length-1)passo.setAttribute('aria-current','step');
      passos.append(passo);
    }
    corpo.append(passos);
    if (item.motivo) corpo.append(elemento('p', item.motivo, 'campo-visita-motivo'));
    const campos = [
      ['Endereço', endereco],
      ['Morador', item.morador],
      ['Agentes da equipe', item.equipe?.join(', ')],
      ['Hora', [item.hora_inicio, item.hora_fim].filter(Boolean).map(h => String(h).slice(0, 5)).join(' – ')],
      ['Tipo de imóvel', item.tipo_imovel],
      ['Situação do imóvel', item.situacao_imovel],
      ['Lado / sequência', [item.lado, item.sequencia].filter(Boolean).join(' / ')],
      ['Ciclo', item.ciclo],
      ['Observações', item.observacoes],
      ['Local do tratamento', [item.destino_tratamento, item.local_tratamento].filter(Boolean).join(' · ')],
      ['Carga usada', item.quantidade_carga == null ? '' : String(item.quantidade_carga)],
      ['Ovitrampa', item.numero_ovitrampa],
      ['Materiais recolhidos', item.total_materiais == null ? '' : String(item.total_materiais)],
      ['Itens recolhidos', [['pneu', 'Pneus'], ['louca_sanitaria', 'Louças sanitárias'],
        ['tv', 'TVs'], ['parachoque', 'Para-choques'], ['outros', 'Outros']]
        .filter(([campo]) => item[campo] > 0).map(([campo, nome]) => nome + ': ' + item[campo]).join(' · ')],
      ['Coletas', item.quantidade_coletas == null ? '' : String(item.quantidade_coletas)],
      ['Tubos e depósitos', item.coletas?.map(c => [c.num_tubo ? 'Tubo ' + c.num_tubo : 'Tubo sem número',
        [c.codigo_deposito, c.tipo_deposito].filter(Boolean).join(' '),
        c.deposito_eliminado === 1 ? 'eliminado' : ''].filter(Boolean).join(' · ')).join('\n')],
      ['Registro oficial', item.id_visita],
      [item.origem === 'cadastro' ? 'Visita' : 'Número do envio', item.id],
    ];
    const ficha = elemento('dl', '', 'campo-visita-ficha');
    for (const [rotulo, valor] of campos) {
      if (!valor) continue;
      const linha = document.createElement('div');
      linha.append(elemento('dt', rotulo), elemento('dd', valor));
      ficha.append(linha);
    }
    if (ficha.childElementCount) corpo.append(ficha);
    if (item.href) {
      const label = item.tipo === rg ? (item.href.includes('?local=')?'Continuar RG':'Abrir envios de RG')
        : item.status === 'rascunho' || item.status === 'corrigir' ? 'Continuar diário' : 'Abrir diário';
      const link = elemento('a', label, 'campo-visita-editar');
      link.href = item.href;
      corpo.append(link);
    }
    return li;
  }

  function limparResultados() {
    $('itens').replaceChildren();
    $('totais').replaceChildren();
    $('aparelho').replaceChildren();
    $('aparelho-area').hidden = true;
    $('paginacao').hidden = true;
  }

  async function buscarServidor(params, signal) {
    if (!navigator.onLine) return null;
    let resposta;
    try {
      const temDadosPessoais = params.has('morador');
      const auth = temDadosPessoais ? {
        method: 'POST',
        headers: {'X-CSRFToken': form.dataset.csrf},
        body: params,
      } : {};
      resposta = await fetch('/api/formularios/campo/minhas-visitas' + (temDadosPessoais ? '' : '?' + params), {
        cache: 'no-store', redirect: 'manual', signal, ...auth,
      });
    } catch (error) {
      if (signal.aborted) throw error;
      return null;
    }
    if (resposta.status >= 500) return null;
    if (resposta.type === 'opaqueredirect' || resposta.status === 401 || resposta.status === 403) {
      throw Error('Entre novamente na sua conta para consultar as visitas.');
    }
    const dados = await resposta.json();
    if (!resposta.ok) throw Error(dados.erro || 'Não foi possível consultar as visitas.');
    if (dados.usuario !== owner) throw Error('A conta mudou. Reabra a Central de campo.');
    return dados;
  }

  async function locais(pacote, online, idsBaixados, corresponde) {
    const filaDiarios = window.CampoOffline.listar(owner).catch(() => []);
    const filaRg = window.RGCampoOffline?.disponivel()
      ? window.RGCampoOffline.listarFormularios().catch(() => []) : [];
    const [diarios, registros] = await Promise.all([filaDiarios, filaRg]);
    return [...diarios.filter(row => row.status !== 'recebido' || !online && !idsBaixados.has(row.id)),
      ...registros.filter(row => row.pendente_envio || !online && !idsBaixados.has(row.servidor_id))]
      .map(row => resumoLocal(row, pacote)).filter(item => corresponde(item))
      .sort((a, b) => b.data.localeCompare(a.data));
  }

  async function carregar() {
    controle?.abort();
    controle = new AbortController();
    const {signal} = controle;
    if (bloqueado) return;
    const filtrosAtuais = Object.fromEntries(filtros.map(key => [key, form.elements[key].value]));
    const {inicio, fim, tipo, status} = filtrosAtuais;
    for(const botao of atalhos)botao.setAttribute('aria-pressed',String(botao.dataset.situacao===status));
    const busca = normalizar(filtrosAtuais.busca.slice(0, 120));
    const params = new URLSearchParams(Object.entries(filtrosAtuais).filter(([, valor]) => valor));
    if (pagina > 1) params.set('pagina', pagina);
    const url = new URLSearchParams(params);
    privados.forEach(key => url.delete(key));
    history.replaceState(null, '', location.pathname + (url.size ? '?' + url : ''));
    const ativos = Object.values(filtrosAtuais).filter(Boolean).length;
    $('filtros-rotulo').textContent = ativos ? 'Filtros (' + ativos + ')' : 'Filtros';
    limparResultados();
    $('status').textContent = 'Carregando suas visitas…';
    if (inicio && fim && inicio > fim) {
      $('status').textContent = 'A data inicial deve ser anterior ou igual à data final.';
      return;
    }
    const corresponde = (item) => atividades.has(item.tipo)
      && (!tipo || item.tipo === tipo) && (!status || (status==='revisao'?emAndamento.includes(item.status):item.status===status))
      && (!inicio || item.data >= inicio) && (!fim || item.data <= fim) && correspondeBusca(item, busca)
      && normalizar(item.localidade).includes(normalizar(filtrosAtuais.localidade))
      && normalizar(item.tipo_imovel).includes(normalizar(filtrosAtuais.imovel))
      && (!filtrosAtuais.equipe || item.equipe?.some(nome => normalizar(nome).includes(normalizar(filtrosAtuais.equipe))))
      && (!filtrosAtuais.coleta || (item.quantidade_coletas != null &&
        Boolean(item.quantidade_coletas) === (filtrosAtuais.coleta === 'com')))
      && (!filtrosAtuais.morador || normalizar(item.morador).includes(normalizar(filtrosAtuais.morador)))
      && (!filtrosAtuais.situacao_imovel || normalizar(item.situacao_imovel) === normalizar(filtrosAtuais.situacao_imovel))
      && (!filtrosAtuais.tubo || item.coletas?.some(c => normalizar(c.num_tubo) === normalizar(filtrosAtuais.tubo)));
    try {
      const servidor = await buscarServidor(params, signal);
      const pacote = await window.CampoOffline.pacote(owner).catch(() => null);
      if (!servidor && !pacote) {
        throw Error('Conecte-se e prepare a Central neste aparelho para consultar sem internet.');
      }
      if (!servidor && privados.some(key => filtrosAtuais[key])) {
        throw Error('Conecte-se para filtrar por morador, número do tubo ou situação do imóvel.');
      }
      const guardado = pacote?.minhas_visitas;
      const copia = guardado && {...guardado, itens:guardado.itens.map(item =>
        item.status==='devolvido'?{...item,status:'em_revisao'}:item)};
      const idsBaixados = new Set((copia?.itens || []).filter(item => !item.origem).map(item => item.id));
      const noAparelho = await locais(pacote, Boolean(servidor), idsBaixados, corresponde);
      if (signal.aborted) return;

      const baixados = (copia?.itens || []).filter(item => corresponde(item));
      const porPagina = servidor?.por_pagina || 20;
      const total = servidor?.total ?? baixados.length;
      const ultima = Math.max(1, Math.ceil(total / porPagina));
      if (pagina > ultima) {
        pagina = ultima;
        return carregar();
      }
      const exibidos = servidor?.itens ?? baixados.slice((pagina - 1) * porPagina, pagina * porPagina);
      $('aparelho').replaceChildren(...noAparelho.map(card));
      $('aparelho-area').hidden = !noAparelho.length;
      if(['rascunho','fila','corrigir'].includes(status))$('aparelho-area').open=true;
      $('aparelho-contagem').textContent = '(' + noAparelho.length + ')';
      $('itens').replaceChildren(...exibidos.map(card));
      const totais = servidor?.totais || {
        visitas: baixados.filter(item => item.status === 'oficializado' && ![rg, 'kobo_PE_CADASTRO'].includes(item.tipo)).length,
        revisao: baixados.filter(item => ['enviado','em_revisao','aprovado'].includes(item.status)
          && ![rg, 'kobo_PE_CADASTRO'].includes(item.tipo)).length,
        coletas: baixados.filter(item => item.status === 'oficializado').reduce((soma, item) => soma + (item.quantidade_coletas || 0), 0),
      };
      if (servidor || copia) $('totais').replaceChildren(...[
        [totais.visitas, 'visita registrada', 'visitas registradas'],
        [totais.revisao, 'pendente de conclusão', 'pendentes de conclusão'],
        [totais.coletas, 'coleta registrada', 'coletas registradas'],
      ].map(([valor, singular, plural]) => {
        const p = elemento('p', '');
        p.append(elemento('strong', String(valor)), ' ' + (valor === 1 ? singular : plural));
        return p;
      }));
      const resumo = total ? total + (total === 1 ? ' registro encontrado.' : ' registros encontrados.')
        : 'Nenhum registro encontrado com esses filtros.';
      $('status').textContent = servidor ? resumo : copia
        ? 'Sem conexão. Resumos baixados em ' + new Date(copia.baixado_em).toLocaleString('pt-BR')
          + (copia.total > copia.itens.length ? ' · até ' + copia.itens.length + ' registros recentes. ' : '. ') + resumo
        : 'Atualize a preparação da Central com internet para baixar o histórico.';
      $('paginacao').hidden = ultima === 1;
      $('pagina').textContent = 'Página ' + pagina + ' de ' + ultima;
      $('anterior').disabled = pagina <= 1;
      $('proxima').disabled = pagina >= ultima;
    } catch (error) {
      if (!signal.aborted) {
        $('status').textContent = error.message || 'Não foi possível consultar as visitas.';
      }
    }
  }

  function mostrarFiltros(aberto) {
    form.hidden = !aberto;
    $('filtros-toggle').setAttribute('aria-expanded', String(aberto));
  }

  for(const botao of atalhos)botao.addEventListener('click',()=>{
    form.elements.status.value=botao.dataset.situacao;
    pagina=1;
    carregar();
  });
  $('filtros-toggle').addEventListener('click', () => mostrarFiltros(form.hidden));
  form.addEventListener('submit', event => {
    event.preventDefault();
    pagina = 1;
    if (!form.elements.inicio.value || !form.elements.fim.value ||
        form.elements.inicio.value <= form.elements.fim.value) {
      mostrarFiltros(false);
      $('filtros-toggle').focus();
    }
    carregar();
  });
  form.querySelectorAll('[data-periodo]').forEach(botao => botao.addEventListener('click', () => {
    const fim = new Date();
    const dia = new Date(fim);
    if (botao.dataset.periodo === 'semana') dia.setDate(dia.getDate() - (dia.getDay() + 6) % 7);
    if (botao.dataset.periodo === 'mes') dia.setDate(1);
    form.elements.inicio.value = dataLocal(dia);
    form.elements.fim.value = dataLocal(fim);
    form.requestSubmit();
  }));
  $('limpar').addEventListener('click', () => {
    form.reset();
    pagina = 1;
    mostrarFiltros(false);
    $('filtros-toggle').focus();
    carregar();
  });
  $('anterior').addEventListener('click', () => { pagina = Math.max(1, pagina - 1); carregar(); });
  $('proxima').addEventListener('click', () => { pagina++; carregar(); });
  window.addEventListener('online', carregar);
  window.addEventListener('offline', carregar);
  window.addEventListener('pageshow', event => { if (event.persisted) carregar(); });
  window.addEventListener('campo-bloqueado', () => {
    bloqueado = true;
    controle?.abort();
    limparResultados();
    $('status').textContent = 'Entre novamente na sua conta para consultar as visitas.';
  });
  carregar();
})();
