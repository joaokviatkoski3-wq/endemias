(() => {
  'use strict';
  const root = document.getElementById('campo-minhas-visitas');
  if (!root) return;
  const owner = Number(root.dataset.usuario);
  const $ = id => document.getElementById('campo-visitas-' + id);
  const form = $('filtros');
  const filtros = ['inicio', 'fim', 'tipo', 'status'];
  const atividades = new Map(Array.from(form.elements.tipo.options, o => [o.value, o.text]));
  const situacoes = new Map(Array.from(form.elements.status.options, o => [o.value, o.text]));
  const rg = 'rg_atualizacao';
  const inicio = new URLSearchParams(location.search);
  for (const campo of filtros) form.elements[campo].value = inicio.get(campo) || '';
  let pagina = Math.max(Number.parseInt(inicio.get('pagina'), 10) || 1, 1);
  let controle;
  let bloqueado = false;

  function dataLocal(valor) {
    const data = new Date(valor);
    return String(data.getFullYear()) + '-' + String(data.getMonth() + 1).padStart(2, '0')
      + '-' + String(data.getDate()).padStart(2, '0');
  }

  function resumoLocal(row, pacote) {
    const payload = row.payload || {};
    const normalizar = campo => campo.normalize('NFD').replace(/[\u0300-\u036f]/g, '')
      .toLowerCase().replace(/[^a-z0-9]/g, '');
    const valores = Object.entries(payload.values || {});
    const obter = re => valores.find(([campo, valor]) =>
      valor && re.test(normalizar(campo.split('/').at(-1))))?.[1];
    if (row.tipo === rg) {
      return { id: row.servidor_id, tipo: rg, data: payload.data_atualizacao || dataLocal(row.atualizado_em),
        status: row.pendente_envio ? (row.erro ? 'corrigir' : row.status === 'enviado' ? 'fila' : 'rascunho')
          : row.servidor_status || row.status, localidade: payload.localidade, quarteirao: payload.quarteirao,
        href: '/formularios/rg-campo?aba=envios' };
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
    const expansivel = Boolean(item.motivo || item.id != null || item.href);
    const detalhes = expansivel ? document.createElement('details') : li;
    if (expansivel) {
      detalhes.setAttribute('name', 'campo-minhas-visitas-detalhes');
      li.append(detalhes);
    }
    const resumo = elemento(expansivel ? 'summary' : 'div', '', 'campo-visita-resumo');
    const dia = item.data ? item.data.split('-').reverse().join('/') : 'Data não informada';
    const dados = elemento('span', '', 'campo-visita-dados');
    dados.append(elemento('strong', atividades.get(item.tipo)),
      elemento('span', [dia, item.localidade, item.quarteirao ? 'Quarteirão ' + item.quarteirao : '']
        .filter(Boolean).join(' · '), 'campo-visita-meta'),
      elemento('span', situacoes.get(item.status), 'campo-visita-situacao'));
    resumo.append(dados);
    if (expansivel) {
      const seta = elemento('span', '', 'campo-central-chevron');
      seta.setAttribute('aria-hidden', 'true');
      resumo.append(seta);
    }
    detalhes.append(resumo);
    if (!expansivel) return li;
    const corpo = elemento('div', '', 'campo-visita-conteudo');
    detalhes.append(corpo);
    if (item.motivo) corpo.append(elemento('p', 'Motivo da devolução — ' + item.motivo));
    if (item.id != null) corpo.append(elemento('p', (item.origem === 'cadastro' ? 'Visita ' : 'Envio #') + item.id));
    if (item.href) {
      const label = item.tipo === rg ? 'Abrir envios de RG'
        : item.status === 'devolvido' ? 'Corrigir diário'
        : item.status === 'rascunho' || item.status === 'corrigir' ? 'Continuar diário' : 'Abrir diário';
      const link = elemento('a', label, 'campo-visita-editar');
      link.href = item.href;
      corpo.append(link);
    }
    return li;
  }

  function limparResultados() {
    $('itens').replaceChildren();
    $('aparelho').replaceChildren();
    $('aparelho-area').hidden = true;
    $('paginacao').hidden = true;
  }

  async function buscarServidor(params, signal) {
    if (!navigator.onLine) return null;
    let resposta;
    try {
      resposta = await fetch('/api/formularios/campo/minhas-visitas?' + params, {
        cache: 'no-store', redirect: 'manual', signal,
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
      .map(row => resumoLocal(row, pacote)).filter(corresponde)
      .sort((a, b) => b.data.localeCompare(a.data));
  }

  async function carregar() {
    controle?.abort();
    controle = new AbortController();
    const {signal} = controle;
    if (bloqueado) return;
    const filtrosAtuais = Object.fromEntries(filtros.map(key => [key, form.elements[key].value]));
    const {inicio, fim, tipo, status} = filtrosAtuais;
    const params = new URLSearchParams(Object.entries(filtrosAtuais).filter(([, valor]) => valor));
    if (pagina > 1) params.set('pagina', pagina);
    history.replaceState(null, '', location.pathname + (params.size ? '?' + params : ''));
    $('devolvidos').setAttribute('aria-pressed', String(status === 'devolvido'));
    const ativos = Object.values(filtrosAtuais).filter(Boolean).length;
    $('filtros-rotulo').textContent = ativos ? 'Filtros (' + ativos + ')' : 'Filtros';
    limparResultados();
    $('status').textContent = 'Carregando suas visitas…';
    if (inicio && fim && inicio > fim) {
      $('status').textContent = 'A data inicial deve ser anterior ou igual à data final.';
      return;
    }
    const corresponde = item => atividades.has(item.tipo)
      && (!tipo || item.tipo === tipo) && (!status || item.status === status)
      && (!inicio || item.data >= inicio) && (!fim || item.data <= fim);
    try {
      const servidor = await buscarServidor(params, signal);
      const pacote = await window.CampoOffline.pacote(owner).catch(() => null);
      if (!servidor && !pacote) {
        throw Error('Conecte-se e prepare a Central neste aparelho para consultar sem internet.');
      }
      const copia = pacote?.minhas_visitas;
      const idsBaixados = new Set((copia?.itens || []).filter(item => !item.origem).map(item => item.id));
      const noAparelho = await locais(pacote, Boolean(servidor), idsBaixados, corresponde);
      if (signal.aborted) return;

      const baixados = (copia?.itens || []).filter(corresponde);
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
      $('aparelho-contagem').textContent = '(' + noAparelho.length + ')';
      $('itens').replaceChildren(...exibidos.map(card));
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
      if (!signal.aborted) $('status').textContent = error.message || 'Não foi possível consultar as visitas.';
    }
  }

  function mostrarFiltros(aberto) {
    form.hidden = !aberto;
    $('filtros-toggle').setAttribute('aria-expanded', String(aberto));
  }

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
  $('devolvidos').addEventListener('click', () => {
    form.elements.status.value = form.elements.status.value === 'devolvido' ? '' : 'devolvido';
    pagina = 1;
    carregar();
  });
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
