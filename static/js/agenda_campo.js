(() => {
  'use strict';
  const root = document.getElementById('campo-agenda');
  const owner = Number(root.dataset.usuario);
  const $ = id => document.getElementById('agenda-' + id);
  let mes = new Date();
  mes = new Date(mes.getFullYear(), mes.getMonth(), 1);
  let sequencia = 0;
  let bloqueado = false;

  function elemento(tag, texto, classe) {
    const item = document.createElement(tag);
    if (texto != null) item.textContent = texto;
    if (classe) item.className = classe;
    return item;
  }

  async function carregar() {
    const pedido = ++sequencia;
    const ano = mes.getFullYear();
    $('mes').textContent = mes.toLocaleDateString('pt-BR', {month: 'long', year: 'numeric'});
    $('status').textContent = 'Carregando agenda…';
    $('grade').replaceChildren();
    $('legenda').replaceChildren();
    $('eventos').replaceChildren();
    $('detalhes').hidden = true;
    let dados, offline = false;
    if (navigator.onLine) {
      const resposta = await fetch('/api/formularios/campo/agenda?ano=' + ano,
        {cache: 'no-store', redirect: 'manual'}).catch(() => null);
      if (resposta && (resposta.type === 'opaqueredirect' || [401, 403].includes(resposta.status))) {
        if (pedido === sequencia) $('status').textContent = 'Entre novamente na sua conta para consultar a agenda.';
        return;
      }
      if (resposta?.ok) dados = await resposta.json();
    }
    if (!dados) {
      const pacote = await window.CampoOffline.pacote(owner).catch(() => null);
      dados = pacote?.agenda?.find(item => item.ano === ano);
      offline = true;
    }
    if (pedido !== sequencia || bloqueado) return;
    if (!dados || dados.usuario !== owner || !Array.isArray(dados.eventos)) {
      $('status').textContent = offline ? 'Ano indisponível offline. Conecte-se e prepare a Central novamente.' : 'Agenda indisponível.';
      return;
    }
    $('status').textContent = offline ? 'Cópia offline · atualizada na preparação da Central.' : 'Calendário de ovitrampas e feriados.';
    const prefixo = ano + '-' + String(mes.getMonth() + 1).padStart(2, '0') + '-';
    const eventos = dados.eventos.filter(item => String(item.data).startsWith(prefixo));
    const porDia = new Map();
    for (const item of eventos) {
      const dia = Number(String(item.data).slice(8, 10));
      if (!porDia.has(dia)) porDia.set(dia, []);
      porDia.get(dia).push(item);
    }
    for (const nome of ['Dom', 'Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb'])
      $('grade').append(elemento('span', nome, 'campo-agenda-semana'));
    for (let i = 0; i < mes.getDay(); i++) $('grade').append(elemento('span', '', 'campo-agenda-vazio'));
    const ultimo = new Date(ano, mes.getMonth() + 1, 0).getDate();
    function corDo(item) {
      return /^#[0-9a-f]{6}$/i.test(item.grupo_cor || '') ? item.grupo_cor :
        (item.movimento === 'feriado' ? '#64748b' : '#0f766e');
    }
    function mostrarDia(dia, itens) {
      $('eventos').replaceChildren();
      $('eventos-titulo').textContent = String(dia).padStart(2, '0') + ' de ' +
        mes.toLocaleDateString('pt-BR', {month: 'long'});
      for (const item of itens) {
        const card = elemento('article', null, 'campo-agenda-evento');
        card.style.borderLeftColor = corDo(item);
        card.append(elemento('strong', item.movimento === 'feriado' ? item.grupo_nome || 'Feriado' :
          item.movimento_label + ' · ' + (item.grupo_nome || 'Ovitrampas')));
        for (const [label, valor] of [['Localidades', item.grupo_localidades], ['Agentes', item.agentes_nomes],
          ['Ciclo', item.ciclo], ['Observações', item.observacoes]]) {
          if (valor) card.append(elemento('p', label + ': ' + valor));
        }
        $('eventos').append(card);
      }
      $('detalhes').hidden = false;
    }
    for (let dia = 1; dia <= ultimo; dia++) {
      const itens = porDia.get(dia) || [];
      const celula = elemento(itens.length ? 'button' : 'span', String(dia), 'campo-agenda-dia');
      const data = new Date(ano, mes.getMonth(), dia);
      if ([0, 6].includes(data.getDay())) celula.classList.add('fim-semana');
      const hoje = new Date();
      if (dia === hoje.getDate() && mes.getMonth() === hoje.getMonth() && ano === hoje.getFullYear())
        celula.classList.add('hoje');
      if (itens.length) {
        celula.type = 'button';
        celula.classList.add('tem-evento');
        const cor = corDo(itens[0]);
        const rgb = [1, 3, 5].map(i => parseInt(cor.slice(i, i + 2), 16));
        celula.style.backgroundColor = cor;
        celula.style.color = (rgb[0] * 299 + rgb[1] * 587 + rgb[2] * 114) / 1000 >= 150 ? '#111827' : '#fff';
        celula.setAttribute('aria-label', dia + ' · ' + itens.map(item => item.grupo_nome || item.movimento_label).join(', '));
        celula.onclick = () => mostrarDia(dia, itens);
      }
      $('grade').append(celula);
    }
    const legenda = new Map();
    for (const item of eventos) {
      const nome = item.grupo_nome || (item.movimento === 'feriado' ? 'Feriado' : 'Grupo');
      legenda.set(item.movimento === 'feriado' ? 'feriado:' + nome : 'grupo:' + nome, {nome, cor: corDo(item)});
    }
    for (const item of legenda.values()) {
      const linha = elemento('div', null, 'campo-agenda-legenda-item');
      const amostra = elemento('span', null, 'campo-agenda-cor');
      amostra.style.backgroundColor = item.cor;
      linha.append(amostra, elemento('span', item.nome));
      $('legenda').append(linha);
    }
    if (!legenda.size) $('legenda').append(elemento('p', 'Sem movimentos no mês.'));

  }
  function mudar(delta) { mes = new Date(mes.getFullYear(), mes.getMonth() + delta, 1); carregar(); }
  $('anterior').onclick = () => mudar(-1);
  $('proximo').onclick = () => mudar(1);
  $('hoje').onclick = () => { const hoje = new Date(); mes = new Date(hoje.getFullYear(), hoje.getMonth(), 1); carregar(); };
  addEventListener('online', carregar);
  addEventListener('offline', carregar);
  addEventListener('campo-bloqueado', () => {
    bloqueado = true; sequencia++; $('grade').replaceChildren(); $('legenda').replaceChildren();
    $('eventos').replaceChildren(); $('detalhes').hidden = true;
    $('status').textContent = 'Entre novamente na sua conta para consultar a agenda.';
  });
  carregar();
})();
