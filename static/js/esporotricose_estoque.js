const ESP_ESTOQUE_URL = '/api/esporotricose/doentes/estoque';
let espExtratoConsulta = 0;
let espExtratoFonte = null;
let espEstoqueConsulta = 0;
let espSaidasConsulta = 0;
let espSaidasPagina = 1;

function estoqueTabela(cabecalho, linhas, vazio) {
  if (!linhas.length) return `<p class="muted">${vazio}</p>`;
  return `<div class="table-scroll"><table><thead><tr>${cabecalho.map(titulo => `<th scope="col">${titulo}</th>`).join('')}</tr></thead>
    <tbody>${linhas.map(linha => `<tr>${linha.map(celula => `<td>${celula}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}

function estoqueAnimal(id, nome, entrega) {
  const texto = escapeHtml(nome || 'Abrir ficha');
  const ancora = entrega ? '#entrega-' + Number(entrega) : '';
  return id ? `<a href="/esporotricose/doentes/${Number(id)}${ancora}">${texto}</a>` : texto;
}

function estoqueAutoria(usuario) {
  return usuario ? escapeHtml(usuario) : '<span class="muted">Sem autoria registrada</span>';
}

function renderizarCoberturaEstoque(cobertura) {
  const {capsulas_necessarias, saldo_disponivel, diferenca, gatos_com_necessidade, gatos_sem_total_definido} = cobertura;
  const capsulas = quantidade => `${fmtNum(quantidade)} ${quantidade === 1 ? 'cápsula' : 'cápsulas'}`;
  const gatos = quantidade => `${fmtNum(quantidade)} ${quantidade === 1 ? 'gato' : 'gatos'}`;
  let resultado = 'Estoque exato';
  if (diferenca < 0) resultado = `${diferenca === -1 ? 'Falta' : 'Faltam'} ${capsulas(-diferenca)}`;
  if (diferenca > 0) resultado = `${diferenca === 1 ? 'Sobra' : 'Sobram'} ${capsulas(diferenca)}`;
  document.getElementById('est-cobertura').innerHTML = `
    <article class="chart-card esporo-stock-card">
      <h3>Necessidade dos gatos em tratamento</h3>
      <p class="esporo-stock-valor">${capsulas(capsulas_necessarias)}</p>
      <p class="esporo-stock-referencia">${gatos_com_necessidade ? `Para concluir as receitas registradas de ${gatos(gatos_com_necessidade)}.` : 'Sem cápsulas a entregar nas receitas com quantidade definida.'}</p>
      ${gatos_sem_total_definido ? `<p class="esporo-stock-referencia">${gatos(gatos_sem_total_definido)} em tratamento sem receita ou com quantidade a definir.</p>` : ''}
    </article>
    <article class="chart-card esporo-stock-card">
      <h3>Cobertura do estoque</h3>
      <p class="esporo-stock-valor ${diferenca < 0 ? 'esporo-stock-negativo' : 'esporo-stock-saldo'}">${resultado}</p>
      <p class="esporo-stock-referencia">Saldo de ${capsulas(saldo_disponivel)} da SESA e do Município para as receitas com quantidade definida.</p>
    </article>`;
}

async function carregarEspEstoque() {
  const consulta = ++espEstoqueConsulta;
  const estado = document.getElementById('est-estado');
  const operacao = document.getElementById('est-operacao');
  try {
    const dados = await apiGet(ESP_ESTOQUE_URL);
    if (consulta !== espEstoqueConsulta) return;
    estado.hidden = dados.aberto;
    estado.textContent = dados.aberto ? '' : 'O estoque aguarda a abertura conferida.';
    operacao.hidden = !dados.aberto;
    if (!dados.aberto) return;
    carregarSaidasEstoque(espSaidasPagina);
    document.getElementById('est-recorte').textContent =
      'Cápsulas de itraconazol · saldo aberto em ' + fmtDate(dados.fontes[0].corte.slice(0, 10));
    const compensacao = dados.compensacao_municipio;
    document.getElementById('est-fontes').innerHTML = dados.fontes.map(item => `
      <article class="chart-card esporo-stock-card">
        <h3>${escapeHtml(item.fonte)}</h3>
        <dl>
          <div><dt>Entradas do período</dt><dd>${fmtNum(item.entradas)}</dd></div>
          <div><dt>Saídas registradas</dt><dd>${fmtNum(item.saidas_registradas)}</dd></div>
          <div><dt>Saldo</dt><dd class="${item.saldo < 0 ? 'esporo-stock-negativo' : 'esporo-stock-saldo'}">${fmtNum(item.saldo)}</dd></div>
        </dl>
        <p class="esporo-stock-referencia">Saídas · ${fmtNum(item.saidas)} no período · ${fmtNum(item.historico_zoomed)} anteriores no ZooMed${item.historico_vsatt ? ` · ${fmtNum(item.historico_vsatt)} anteriores no VSATT` : ''}</p>
        ${item.fonte === 'Município' && compensacao ? `<p class="esporo-stock-referencia">Compensação para a SESA · ${fmtNum(compensacao.aplicada)} de ${fmtNum(compensacao.limite)} cápsulas · <strong>${compensacao.restante ? `Restam ${fmtNum(compensacao.restante)}` : 'Concluída'}</strong></p>` : ''}
        ${item.compensacao > 0 ? `<p class="esporo-stock-referencia">Compensação do Município · +${fmtNum(item.compensacao)} cápsulas</p>` : ''}
        <button class="btn btn-outline btn-sm" type="button" data-est-fonte="${escapeHtml(item.fonte)}">Ver extrato de ${escapeHtml(item.fonte)}</button>
      </article>`).join('');
    renderizarCoberturaEstoque(dados.cobertura_tratamentos);
    const pendentes = document.getElementById('est-pendentes');
    const podeOperar = pendentes.dataset.operar === 'sim';
    const colunas = ['Data', 'Animal', 'Fonte', 'Cápsulas', 'Registrado por'];
    if (podeOperar) colunas.push('Ação');
    pendentes.innerHTML = estoqueTabela(colunas, dados.pendentes.map(item => {
      const linha = [fmtDate(item.data), estoqueAnimal(item.id_animal_doente, item.animal, item.id_entrega),
        escapeHtml(item.fonte), fmtNum(item.quantidade), estoqueAutoria(item.registrado_por)];
      if (podeOperar) linha.push(`<button type="button" class="btn btn-primary btn-sm" data-est-entrega="${Number(item.id_entrega)}">Confirmar baixa</button>`);
      return linha;
    }), 'Nenhuma baixa pendente.');
  } catch (e) {
    if (consulta !== espEstoqueConsulta) return;
    estado.hidden = false;
    estado.textContent = e.message || 'Não foi possível consultar o estoque.';
  }
}

async function carregarSaidasEstoque(pagina = 1) {
  const consulta = ++espSaidasConsulta;
  const conteudo = document.getElementById('est-saidas-registros');
  const navegacao = document.getElementById('est-saidas-paginacao');
  const form = document.getElementById('est-saidas-filtros');
  const filtros = new URLSearchParams(new FormData(form));
  filtros.set('pagina', pagina);
  conteudo.textContent = 'Carregando saídas…';
  navegacao.hidden = true;
  try {
    const dados = await apiGet(ESP_ESTOQUE_URL + '/saidas?' + filtros);
    if (consulta !== espSaidasConsulta) return;
    espSaidasPagina = dados.pagina;
    const colunas = ['Data', 'Animal', 'Fonte', 'Cápsulas', 'Situação', 'Registrado por'];
    conteudo.innerHTML = estoqueTabela(colunas, dados.registros.map(item => {
      const registro = Number(item.estoque_novo)
        ? (item.baixa_zoomed === 'Sim' ? 'Baixa confirmada' : 'Baixa pendente')
        : (item.baixa_zoomed === 'Sim' ? 'Histórico ZooMed' : 'Histórico VSATT');
      const confirmacao = item.baixa_confirmada_por
        ? `<br><small class="muted">Confirmada por ${escapeHtml(item.baixa_confirmada_por)}</small>` : '';
      const compensada = item.compensacao_municipio
        ? `<br><small class="muted">${fmtNum(item.compensacao_municipio)} cápsulas compensadas do Município</small>` : '';
      return [item.data ? fmtDate(item.data) : 'Sem data', estoqueAnimal(item.id_animal_doente, item.animal, item.id_entrega),
        escapeHtml(item.fonte), fmtNum(item.quantidade), registro + confirmacao + compensada, estoqueAutoria(item.registrado_por)];
    }), 'Nenhuma saída encontrada neste recorte.');
    document.getElementById('est-saidas-pagina').textContent =
      dados.pagina + ' / ' + dados.paginas + ' · ' + fmtNum(dados.total) + ' entregas';
    document.getElementById('est-saidas-anterior').disabled = dados.pagina <= 1;
    document.getElementById('est-saidas-proxima').disabled = dados.pagina >= dados.paginas;
    navegacao.hidden = dados.paginas <= 1;
  } catch (e) {
    if (consulta === espSaidasConsulta) conteudo.textContent = e.message || 'Não foi possível consultar as saídas.';
  }
}

async function mostrarExtratoEstoque(fonte, focar = true) {
  const consulta = ++espExtratoConsulta;
  espExtratoFonte = fonte;
  const painel = document.getElementById('est-extrato');
  const titulo = document.getElementById('est-extrato-titulo');
  const conteudo = document.getElementById('est-extrato-conteudo');
  painel.hidden = false;
  titulo.textContent = 'Extrato · ' + fonte;
  conteudo.textContent = 'Carregando extrato…';
  if (focar) {
    painel.scrollIntoView({block:'start'});
    titulo.focus({preventScroll:true});
  }
  try {
    const dados = await apiGet(ESP_ESTOQUE_URL + '/extrato?' + new URLSearchParams({fonte}));
    if (consulta !== espExtratoConsulta) return;
    const ref = dados.abertura;
    conteudo.innerHTML = `<p>Abertura em ${fmtDate(ref.corte.slice(0, 10))} · ${fmtNum(ref.quantidade)} cápsulas · ${escapeHtml(ref.responsavel)}</p>
      ${estoqueTabela(['Data', 'Movimento', 'Cápsulas', 'Referência', 'Baixa ZooMed', 'Registrado por'],
        dados.movimentos.map(item => [fmtDate(item.data), escapeHtml(item.tipo), fmtNum(item.quantidade),
          estoqueAnimal(item.id_animal_doente, item.referencia, item.id_entrega),
          item.baixa_zoomed === 'Sim' ? 'Confirmada' : item.baixa_zoomed ? 'Pendente' : '—',
          item.id_entrega ? estoqueAutoria(item.registrado_por) : '—']), 'Nenhum movimento desde a abertura.')}
      <details open class="esporo-stock-historico"><summary>Saídas anteriores à abertura · ${fmtNum(dados.quantidade_historica)} cápsulas</summary>
        ${estoqueTabela(['Data', 'Animal', 'Cápsulas', 'Registro', 'Registrado por'], dados.historico.map(item =>
          [item.data ? fmtDate(item.data) : 'Sem data', estoqueAnimal(item.id_animal_doente, item.animal, item.id_entrega),
            fmtNum(item.quantidade), item.baixa_zoomed === 'Sim' ? 'ZooMed' : 'VSATT', estoqueAutoria(item.registrado_por)]),
          'Nenhuma entrega histórica nessa fonte.')}
      </details>`;
  } catch (e) {
    if (consulta === espExtratoConsulta) conteudo.textContent = e.message || 'Não foi possível consultar o extrato.';
  }
}

function iniciarEstoque() {
  document.getElementById('est-saidas-filtros').addEventListener('submit', ev => {
    ev.preventDefault();
    carregarSaidasEstoque();
  });
  document.getElementById('est-saidas-anterior').addEventListener('click', () => carregarSaidasEstoque(espSaidasPagina - 1));
  document.getElementById('est-saidas-proxima').addEventListener('click', () => carregarSaidasEstoque(espSaidasPagina + 1));
  document.getElementById('est-registrar-entrega')?.addEventListener('click', () => {
    openEspMain('doentes');
    document.getElementById('doe-busca').focus();
  });
  document.getElementById('est-fontes').addEventListener('click', ev => {
    const botao = ev.target.closest('[data-est-fonte]');
    if (botao) mostrarExtratoEstoque(botao.dataset.estFonte);
  });
  document.getElementById('est-extrato-fechar').addEventListener('click', () => {
    espExtratoConsulta++;
    document.getElementById('est-extrato').hidden = true;
    Array.from(document.querySelectorAll('[data-est-fonte]')).find(b => b.dataset.estFonte === espExtratoFonte)?.focus();
    espExtratoFonte = null;
  });
  document.getElementById('est-pendentes').addEventListener('click', async ev => {
    const botao = ev.target.closest('[data-est-entrega]');
    if (!botao || !confirm('Você já registrou esta entrega no ZooMed?')) return;
    botao.disabled = true;
    try {
      await apiPost(ESP_ESTOQUE_URL + '/entregas/' + botao.dataset.estEntrega + '/confirmar', {});
      await carregarEspEstoque();
      if (espExtratoFonte) await mostrarExtratoEstoque(espExtratoFonte, false);
      toast('Baixa confirmada.');
    } catch (e) {
      toast(e.message, 'error');
    } finally {
      botao.disabled = false;
    }
  });
  const form = document.getElementById('est-form');
  if (!form) return;
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const botao = form.querySelector('[type="submit"]');
    const payload = Object.fromEntries(new FormData(form));
    payload.quantidade = Number(payload.quantidade);
    botao.disabled = true;
    try {
      await apiPost(ESP_ESTOQUE_URL, payload);
      form.reset();
      document.getElementById('est-entrada').open = false;
      await carregarEspEstoque();
      if (espExtratoFonte) await mostrarExtratoEstoque(espExtratoFonte, false);
      toast('Entrada registrada.');
    } catch (e) {
      toast(e.message, 'error');
    } finally {
      botao.disabled = false;
    }
  });
}
