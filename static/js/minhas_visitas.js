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
  const inicio = new URLSearchParams(location.search);
  const chavePosicao = 'campo-minhas-visitas-posicao-' + owner;
  const areasRolagem = [document.scrollingElement, root.closest('.app'), root.closest('.page')].filter(Boolean);
  let restaurarPosicao = inicio.get('reenviado') === '1';
  $('confirmacao').hidden = !restaurarPosicao;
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
    const expansivel = Boolean(item.motivo || item.id != null || item.href || endereco || item.situacao_imovel);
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
      const label = item.tipo === rg ? 'Abrir envios de RG'
        : item.status === 'devolvido' ? 'Corrigir diário'
        : item.status === 'rascunho' || item.status === 'corrigir' ? 'Continuar diário' : 'Abrir diário';
      const link = elemento('a', label, 'campo-visita-editar');
      link.href = item.href;
      if (item.status === 'devolvido' && item.id != null) {
        const destino = new URL(item.href, location.origin);
        const origem = location.pathname + location.search;
        destino.searchParams.set('envio', item.id);
        destino.searchParams.set('retorno', origem);
        link.href = destino.pathname + destino.search;
        link.addEventListener('click', () => {
          try {
            const posicoes = areasRolagem.map(area => area.scrollTop);
            sessionStorage.setItem(chavePosicao, JSON.stringify({origem, posicoes}));
          } catch { /* Os filtros e a página continuam preservados pela URL. */ }
        });
      }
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
    const busca = normalizar(filtrosAtuais.busca.slice(0, 120));
    const params = new URLSearchParams(Object.entries(filtrosAtuais).filter(([, valor]) => valor));
    if (pagina > 1) params.set('pagina', pagina);
    const url = new URLSearchParams(params);
    privados.forEach(key => url.delete(key));
    history.replaceState(null, '', location.pathname + (url.size ? '?' + url : ''));
    $('devolvidos').setAttribute('aria-pressed', String(status === 'devolvido'));
    const ativos = Object.values(filtrosAtuais).filter(Boolean).length;
    $('filtros-rotulo').textContent = ativos ? 'Filtros (' + ativos + ')' : 'Filtros';
    limparResultados();
    $('status').textContent = 'Carregando suas visitas…';
    if (inicio && fim && inicio > fim) {
      $('status').textContent = 'A data inicial deve ser anterior ou igual à data final.';
      return;
    }
    const corresponde = (item, ignorarSituacao = false) => atividades.has(item.tipo)
      && (!tipo || item.tipo === tipo) && (ignorarSituacao || !status || item.status === status)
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
      const copia = pacote?.minhas_visitas;
      const idsBaixados = new Set((copia?.itens || []).filter(item => !item.origem).map(item => item.id));
      const noAparelho = await locais(pacote, Boolean(servidor), idsBaixados, corresponde);
      if (signal.aborted) return;

      const baixados = (copia?.itens || []).filter(item => corresponde(item));
      const devolvidos = servidor?.devolvidos ?? (copia?.itens || []).filter(item =>
        item.status === 'devolvido' && corresponde(item, true)).length;
      const contador = $('devolvidos-total');
      contador.hidden = !devolvidos;
      contador.textContent = devolvidos ? String(devolvidos) : '';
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
      const totais = servidor?.totais || {
        visitas: baixados.filter(item => item.status === 'oficializado' && ![rg, 'kobo_PE_CADASTRO'].includes(item.tipo)).length,
        revisao: baixados.filter(item => ['enviado','em_revisao','devolvido','aprovado'].includes(item.status)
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
      if (restaurarPosicao) {
        restaurarPosicao = false;
        try {
          const posicao = JSON.parse(sessionStorage.getItem(chavePosicao) || 'null');
          sessionStorage.removeItem(chavePosicao);
          if (posicao?.origem === location.pathname + location.search && Array.isArray(posicao.posicoes)) {
            requestAnimationFrame(() => areasRolagem.forEach((area, indice) => {
              area.scrollTo({top: posicao.posicoes[indice], behavior: 'instant'});
            }));
          }
        } catch { /* A lista continua acessível na página preservada. */ }
      }
    } catch (error) {
      if (!signal.aborted) {
        $('devolvidos-total').hidden = true;
        $('status').textContent = error.message || 'Não foi possível consultar as visitas.';
      }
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
  form.querySelectorAll('[data-periodo]').forEach(botao => botao.addEventListener('click', () => {
    const fim = new Date();
    const dia = new Date(fim);
    if (botao.dataset.periodo === 'semana') dia.setDate(dia.getDate() - (dia.getDay() + 6) % 7);
    if (botao.dataset.periodo === 'mes') dia.setDate(1);
    form.elements.inicio.value = dataLocal(dia);
    form.elements.fim.value = dataLocal(fim);
    form.requestSubmit();
  }));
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
    $('devolvidos-total').hidden = true;
    $('confirmacao').hidden = true;
    $('status').textContent = 'Entre novamente na sua conta para consultar as visitas.';
  });
  carregar();
})();
