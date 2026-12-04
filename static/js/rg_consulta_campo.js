(() => {
  'use strict';
  const root = document.getElementById('rg-consulta');
  if (!root) return;

  const $ = id => document.getElementById('rg-consulta-' + id);
  const usuario = Number(root.dataset.usuario);
  const api = '/api/formularios/campo/rg';
  const TAMANHO_LISTA = 40;
  let blocos = [];
  let filtroAgendado;
  let animacaoLista;
  let indiceAtual;
  let detalheAtual;
  let limite = TAMANHO_LISTA;
  let ultimoAberto = null;
  let pronto = false;
  let buscaPendente = new URLSearchParams(location.search).has('buscar');
  let bloqueado = false;

  function texto(tag, valor) {
    const node = document.createElement(tag);
    node.textContent = valor;
    return node;
  }

  function codigo(valor) {
    return String(valor || '').toUpperCase().replace(/[^A-Z0-9]/g, '').replace(/^0+(?=\d)/, '');
  }

  function disposicao(params = new URLSearchParams(location.search)) {
    const id = Number(params.get('id'));
    return {id: Number.isSafeInteger(id) && id > 0 ? id : null,
      localidade: params.get('localidade') || '', busca: params.get('busca') || ''};
  }

  function url(id) {
    const params = new URLSearchParams();
    if ($('localidade').value) params.set('localidade', $('localidade').value);
    if ($('numero').value.trim()) params.set('busca', $('numero').value.trim());
    if (id) params.set('id', id);
    return location.pathname + (params.size ? '?' + params : '');
  }

  async function online(caminho, signal) {
    if (!navigator.onLine) return null;
    let response;
    try {
      response = await fetch(caminho, {cache: 'no-store', credentials: 'same-origin', redirect: 'manual', signal});
    } catch (error) {
      if (signal.aborted) throw error;
      return null;
    }
    if (response.status >= 500) return null;
    if (response.type === 'opaqueredirect' || response.status === 401 || response.status === 403) {
      bloquear();
      return null;
    }
    const dados = await response.json().catch(() => null);
    if (!response.ok || !dados) throw Error(dados?.erro || 'Não foi possível consultar o Registro Geográfico.');
    if (dados.usuario !== usuario) {
      bloquear();
      return null;
    }
    return dados;
  }

  if (!$('numero').value) $('numero').value = disposicao().busca;

  function fonte(copia) {
    $('fonte').hidden = !copia;
    $('fonte').textContent = copia
      ? 'Cópia offline · ' + new Date(copia.baixado_em).toLocaleString('pt-BR') : '';
  }

  function candidatos() {
    const termo = codigo($('numero').value);
    const local = $('localidade').value;
    if (!termo && !local) return [];
    const matches = blocos.filter(bloco => (!local || String(bloco.id_localidade) === local)
      && (!termo || codigo(bloco.quarteirao).startsWith(termo)));
    if (!termo) return matches;
    return matches.sort((a, b) => Number(codigo(b.quarteirao) === termo) - Number(codigo(a.quarteirao) === termo));
  }

  function imóveis(n) {
    return n === 1 ? '1 imóvel' : n + ' imóveis';
  }

  function montarCard(bloco) {
    const li = document.createElement('li');
    const btn = texto('button', '');
    btn.type = 'button';
    btn.className = 'rg-consulta-card';
    btn.dataset.bloco = String(bloco.id);
    btn.setAttribute('aria-label', 'Quarteirão ' + bloco.quarteirao + ' · ' + bloco.localidade);
    btn.append(texto('strong', bloco.quarteirao),
      texto('small', [$('localidade').value ? '' : bloco.localidade, imóveis(bloco.imoveis)].filter(Boolean).join(' · ')));
    li.append(btn);
    return li;
  }

  function listar() {
    if (!pronto || bloqueado) return;
    const matches = candidatos();
    $('cards').replaceChildren(...matches.slice(0, limite).map(montarCard));
    animacaoLista?.cancel();
    if (matches.length && $('cards').animate && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
      animacaoLista = $('cards').animate([{opacity:.72, transform:'translateY(4px)'}, {opacity:1, transform:'none'}],
        {duration:160, easing:'ease-out'});
    }
    $('mais').hidden = matches.length <= limite;
    if (!blocos.length) {
      $('status').textContent = 'Nenhum quarteirão cadastrado no RG.';
    } else if (!$('localidade').value && !codigo($('numero').value)) {
      $('status').textContent = 'Busque um quarteirão ou selecione uma localidade.';
    } else {
      $('status').textContent = matches.length === 1 ? '1 quarteirão encontrado.'
        : matches.length ? matches.length + ' quarteirões encontrados.' : 'Nenhum quarteirão encontrado.';
    }
  }

  function mostrarBusca(focar = false) {
    detalheAtual?.abort();
    $('detalhe').hidden = true;
    $('cabecalho').hidden = false;
    $('navegacao').hidden = false;
    $('linhas').replaceChildren();
    listar();
    if (focar) {
      const anterior = $('cards').querySelector('[data-bloco="' + ultimoAberto + '"]');
      (anterior || $('numero')).focus();
    }
  }

  function dataBR(valor) {
    const iso = String(valor || '').slice(0, 10);
    return /^\d{4}-\d{2}-\d{2}$/.test(iso) ? iso.split('-').reverse().join('/') : valor;
  }

  function linhaTabela(linha) {
    const tr = document.createElement('tr');
    const valores = [
      linha.numero, linha.logradouro, linha.lado, linha.sequencia, linha.tipo_label || linha.tipo,
      linha.condominio, linha.observacao, dataBR(linha.data_atualizacao), linha.agentes,
    ];
    tr.append(...valores.map((valor, i) => {
      const celula = texto(i ? 'td' : 'th', valor == null || valor === '' ? '—' : valor);
      if (!i) celula.scope = 'row';
      return celula;
    }));
    return tr;
  }

  async function exibir(id, focar = false) {
    detalheAtual?.abort();
    detalheAtual = new AbortController();
    const {signal} = detalheAtual;
    const bloco = blocos.find(item => item.id === id);
    ultimoAberto = id;
    $('cabecalho').hidden = true;
    $('navegacao').hidden = true;
    $('detalhe').hidden = false;
    $('planilha').hidden = true;
    $('linhas').replaceChildren();
    $('quadra').textContent = bloco ? 'Quarteirão ' + bloco.quarteirao : 'Quarteirão';
    $('local').textContent = bloco?.localidade || '';
    $('tabela-status').textContent = 'Carregando o quarteirão…';
    if (focar) $('quadra').focus();

    try {
      const servidor = await online(api + '/' + id, signal);
      if (signal.aborted || bloqueado) return;
      const copia = servidor ? null : await window.CampoOffline.rgConsulta(usuario);
      const salvo = copia?.blocos.find(item => item.id === id);
      const linhas = salvo ? await window.CampoOffline.rgConsulta(usuario, id) : null;
      if (signal.aborted || bloqueado) return;
      const dados = servidor || (salvo && linhas ? {...salvo, linhas: linhas.linhas} : null);
      fonte(copia);
      if (!dados) throw Error('Este quarteirão não está na cópia do aparelho. Atualize a preparação com internet.');
      $('quadra').textContent = 'Quarteirão ' + dados.quarteirao;
      $('local').textContent = dados.localidade + ' · ' + imóveis(dados.imoveis);
      $('tabela-status').textContent = dados.linhas.length ? '' : 'Quarteirão cadastrado sem imóveis no RG.';
      $('linhas').replaceChildren(...dados.linhas.map(linhaTabela));
      $('planilha').hidden = dados.linhas.length === 0;
      $('planilha').querySelector('.rg-consulta-rolagem').scrollLeft = 0;
    } catch (error) {
      if (!signal.aborted) $('tabela-status').textContent = error.message;
    }
  }

  function abrir(id) {
    history.replaceState(null, '', url());
    history.pushState({rgAberto: true}, '', url(id));
    exibir(id, true);
  }

  function voltar() {
    if (history.state?.rgAberto) {
      history.back();
      return;
    }
    history.replaceState(null, '', url());
    mostrarBusca(true);
  }

  async function iniciar() {
    if (bloqueado) return;
    indiceAtual?.abort();
    indiceAtual = new AbortController();
    const {signal} = indiceAtual;
    const estado = disposicao();
    try {
      const dados = await online(api, signal) || (!bloqueado && await window.CampoOffline.rgConsulta(usuario));
      if (signal.aborted || bloqueado) return;
      if (!dados) throw Error('Prepare a Central com internet para consultar o RG offline.');
      blocos = dados.blocos;
      fonte(dados.baixado_em ? dados : null);
      const localidades = new Map(blocos.map(bloco => [String(bloco.id_localidade), bloco.localidade]));
      $('localidade').replaceChildren(new Option('Todas as localidades', ''),
        ...Array.from(localidades, ([id, nome]) => new Option(nome, id)));
      $('localidade').value = localidades.has(estado.localidade) ? estado.localidade : '';
      pronto = true;
      if (estado.id) await exibir(estado.id);
      else {
        mostrarBusca();
        if (buscaPendente) submeterBusca();
      }
    } catch (error) {
      if (!signal.aborted) $('status').textContent = error.message;
    }
  }

  function bloquear() {
    bloqueado = true;
    pronto = false;
    indiceAtual?.abort();
    detalheAtual?.abort();
    blocos = [];
    $('numero').value = '';
    $('localidade').replaceChildren(new Option('Todas as localidades', ''));
    $('cards').replaceChildren();
    $('mais').hidden = true;
    $('quadra').textContent = '';
    $('local').textContent = '';
    $('planilha').hidden = true;
    fonte(null);
    mostrarBusca();
    $('status').textContent = 'Entre novamente na sua conta para consultar o RG.';
  }

  function submeterBusca() {
    buscaPendente = !pronto;
    if (!pronto) return;
    const termo = codigo($('numero').value);
    limite = TAMANHO_LISTA;
    listar();
    if (!termo) return;
    const matches = candidatos();
    const exatos = matches.filter(bloco => codigo(bloco.quarteirao) === termo);
    const escolha = exatos.length ? exatos : matches;
    if (escolha.length === 1) abrir(escolha[0].id);
  }
  $('form').addEventListener('submit', event => {
    event.preventDefault();
    submeterBusca();
  });
  function atualizarLista() {
    clearTimeout(filtroAgendado);
    limite = TAMANHO_LISTA;
    filtroAgendado = setTimeout(listar, 100);
  }
  $('numero').addEventListener('input', atualizarLista);
  $('localidade').addEventListener('change', () => {
    clearTimeout(filtroAgendado);
    limite = TAMANHO_LISTA;
    listar();
  });
  $('cards').addEventListener('click', event => {
    const item = event.target.closest('[data-bloco]');
    if (item && !bloqueado) abrir(Number(item.dataset.bloco));
  });
  $('mais').addEventListener('click', () => {
    const anterior = limite;
    limite += TAMANHO_LISTA;
    listar();
    $('cards').children[anterior]?.firstElementChild?.focus();
  });
  $('voltar').addEventListener('click', voltar);
  window.addEventListener('popstate', () => {
    if (bloqueado || !pronto) return;
    const {id} = disposicao();
    if (id) exibir(id);
    else mostrarBusca(true);
  });
  window.addEventListener('campo-bloqueado', bloquear);
  window.addEventListener('online', () => { if (!pronto) iniciar(); });
  iniciar();
})();
