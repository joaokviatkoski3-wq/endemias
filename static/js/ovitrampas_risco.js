const carregarRiscoOvitrampas = (() => {
  const lista = document.getElementById('ovi-risco-lista');
  const estado = document.getElementById('ovi-risco-estado');
  const filtroSituacao = document.getElementById('ovi-risco-situacao');
  const filtroFaixa = document.getElementById('ovi-risco-faixa');
  const filtroLocalidade = document.getElementById('ovi-risco-localidade');
  const ordemPrioridade = document.getElementById('ovi-risco-ordem');
  const contador = document.getElementById('ovi-risco-total');
  const atualizar = document.getElementById('ovi-risco-atualizar');
  const situacoes = {pendente: 'Pendente', em_andamento: 'Em andamento', concluida: 'Concluída', arquivada: 'Arquivada'};
  const cores = {amarelo: 'Amarelo', laranja: 'Laranja', vermelho: 'Vermelho', verde: 'Verde', roxo: 'Roxo'};
  let armadilhas = [];
  let carregando = false;

  function elemento(tag, texto, classe) {
    const no = document.createElement(tag);
    no.textContent = texto || '';
    if (classe) no.className = classe;
    return no;
  }

  function dataBR(data) {
    return data ? data.substring(0, 10).split('-').reverse().join('/') : '—';
  }

  function leitura(ovos, data) {
    if (!data) return 'Sem registro';
    return (ovos == null ? 'Sem contagem' : ovos + ' ovos') + ' · ' + dataBR(data);
  }

  function linkMapa(acao, texto = 'Abrir mapa') {
    const link = elemento('a', texto, 'btn btn-outline btn-sm');
    link.href = acao.mapa;
    return link;
  }

  function botaoSituacao(linha, situacao, texto) {
    const botao = elemento('button', texto, 'btn btn-outline btn-sm');
    botao.type = 'button';
    botao.addEventListener('click', async () => {
      if (situacao === 'concluida' && !window.confirm('Registrar como concluídas as ações pendentes desta área?')) return;
      const botoes = botao.parentElement.querySelectorAll('button');
      botoes.forEach(item => { item.disabled = true; });
      try {
        await oviFetchJson('/api/ovitrampas/risco/' + encodeURIComponent(linha.ovitrampa_id), {
          method: 'PUT',
          headers: {'Content-Type': 'application/json', 'X-CSRFToken': getCsrf()},
          body: JSON.stringify({situacao, versao: linha.versao}),
        });
        await carregar();
      } catch (erro) {
        estado.textContent = erro.message;
      } finally {
        botoes.forEach(item => { item.disabled = false; });
      }
    });
    return botao;
  }

  function historico(registros) {
    const detalhes = elemento('details', '', 'ovi-risco-historico');
    detalhes.append(elemento('summary', 'Histórico de ações'));
    const eventos = elemento('ul');
    for (const acao of registros) {
      const item = elemento('li', [dataBR(acao.data), acao.ovos + ' ovos', acao.descricao].join(' · '));
      const registro = [situacoes[acao.situacao], acao.responsavel, dataBR(acao.atualizado_em)].filter(Boolean);
      if (acao.revisar) registro.push('Leitura corrigida');
      item.append(elemento('span', registro.join(' · '), 'ovi-risco-sub'));
      if (acao.mapa) item.append(linkMapa(acao));
      eventos.append(item);
    }
    detalhes.append(eventos);
    return detalhes;
  }

  function linhaDaArmadilha(linha, mostrandoArquivo) {
    const tr = elemento('tr');
    const contagem = elemento('td');
    const nomeFaixa = [cores[linha.faixa], linha.faixa_label].filter(Boolean).join(' · ');
    contagem.append(elemento('span', nomeFaixa, 'ovi-risco-faixa ' + linha.faixa));
    contagem.append(elemento('span', leitura(linha.ovos, linha.data), 'ovi-risco-sub'));
    if (linha.ciclo) contagem.append(elemento('span', linha.ciclo, 'ovi-risco-sub'));
    if (linha.ocorrencia_label) contagem.append(elemento('span', linha.ocorrencia_label, 'ovi-risco-sub'));

    const acao = mostrandoArquivo ? null : linha.acao;
    const celulaAcao = elemento('td');
    const acoes = elemento('div', '', 'ovi-risco-acoes');
    if (acao) {
      celulaAcao.append(elemento('strong', acao.descricao, 'ovi-risco-andamento'));
      celulaAcao.append(elemento('span', [
        situacoes[acao.situacao], 'Coleta de ' + dataBR(acao.data), acao.ovos + ' ovos',
      ].join(' · '), 'ovi-risco-sub'));
      if (acao.pendencia_mapa) celulaAcao.append(elemento('span', acao.pendencia_mapa, 'ovi-risco-sub'));
      const reforco = linha.reforco;
      if (reforco) {
        celulaAcao.append(elemento('span', [
          reforco.descricao, situacoes[reforco.situacao], 'Coleta de ' + dataBR(reforco.data),
        ].join(' · '), 'ovi-risco-sub'));
        if (reforco.pendencia_mapa) celulaAcao.append(elemento('span', reforco.pendencia_mapa, 'ovi-risco-sub'));
      }
      if (acao.mapa) {
        const texto = acao.raio ? 'Abrir mapa de ' + acao.raio + ' m' : 'Abrir mapa do quarteirão';
        acoes.append(linkMapa(acao, reforco ? texto : undefined));
      }
      if (reforco?.mapa) acoes.append(linkMapa(reforco, 'Abrir mapa de ' + reforco.raio + ' m'));
      if (acao.situacao === 'pendente') acoes.append(botaoSituacao(linha, 'em_andamento', 'Em andamento'));
      acoes.append(botaoSituacao(linha, 'concluida', 'Concluir'));
    } else if (!mostrandoArquivo && linha.faixa === 'verde') {
      celulaAcao.append(elemento('span', 'Manter rotina de vigilância e troca da palheta'));
    } else if (!mostrandoArquivo && linha.faixa === 'sem_leitura') {
      celulaAcao.append(elemento('span', 'Conferir a próxima leitura no Laboratório'));
    } else if (!linha.historico.length) {
      celulaAcao.append(elemento('span', 'Sem ação pendente'));
    }
    if (!mostrandoArquivo && (linha.revisar || acao?.revisar)) {
      celulaAcao.append(elemento('span', 'Leitura corrigida. Confira a ação registrada.', 'ovi-risco-sub'));
    }
    if (!mostrandoArquivo && linha.pode_confirmar_revisao) {
      acoes.append(botaoSituacao(linha, 'revisada', 'Confirmar revisão'));
    }
    if (acoes.childElementCount) celulaAcao.append(acoes);
    const registros = mostrandoArquivo ? linha.historico.filter(item => item.situacao === 'arquivada') : linha.historico;
    if (registros.length) {
      const detalhes = historico(registros);
      detalhes.open = mostrandoArquivo;
      celulaAcao.append(detalhes);
    }

    const territorio = [linha.localidade, linha.quarteirao && 'Q. ' + linha.quarteirao].filter(Boolean).join(' · ');
    tr.append(elemento('td', linha.ovitrampa_id), elemento('td', territorio || '—'), contagem,
      elemento('td', leitura(linha.ovos_anteriores, linha.data_anterior)), celulaAcao);
    return tr;
  }

  function situacaoConfere(linha) {
    switch (filtroSituacao.value) {
      case 'pendencias': return linha.acao || linha.revisar;
      case 'sem_leitura': return linha.faixa === 'sem_leitura';
      case 'concluida': return linha.historico.some(item => item.situacao === 'concluida');
      case 'arquivada': return linha.historico.some(item => item.situacao === 'arquivada');
      case '': return true;
      default: return linha.acao?.situacao === filtroSituacao.value;
    }
  }

  function renderizar() {
    const filtradas = armadilhas.filter(linha => situacaoConfere(linha)
      && (!filtroFaixa.value || linha.faixa === filtroFaixa.value)
      && (!filtroLocalidade.value || linha.localidade === filtroLocalidade.value));
    const mostrandoArquivo = filtroSituacao.value === 'arquivada';
    const prioridade = linha => {
      if (['concluida', 'arquivada'].includes(filtroSituacao.value)) {
        const acoes = linha.historico.filter(item => item.situacao === filtroSituacao.value);
        return acoes.length ? Math.max(...acoes.map(item => item.prioridade)) : null;
      }
      return linha.acao?.prioridade ?? null;
    };
    const direcao = ordemPrioridade.value === 'menor' ? 1 : -1;
    filtradas.sort((a, b) => {
      const primeira = prioridade(a), segunda = prioridade(b);
      if (primeira == null || segunda == null) return (primeira == null) - (segunda == null);
      if (primeira !== segunda) return direcao * (primeira - segunda);
      if (a.ovos == null || b.ovos == null) return (a.ovos == null) - (b.ovos == null);
      return direcao * (a.ovos - b.ovos);
    });
    lista.replaceChildren(...filtradas.map(linha => linhaDaArmadilha(linha, mostrandoArquivo)));
    estado.textContent = filtradas.length === 1 ? '1 armadilha exibida'
      : filtradas.length ? filtradas.length + ' armadilhas exibidas' : 'Nenhuma armadilha para os filtros selecionados.';
  }

  async function carregar() {
    if (carregando) return;
    carregando = true;
    atualizar.disabled = true;
    estado.textContent = 'Carregando prioridades…';
    try {
      const dados = await oviGet('/api/ovitrampas/risco');
      armadilhas = dados.armadilhas;
      const selecionada = filtroLocalidade.value;
      const localidades = [...new Set(armadilhas.map(linha => linha.localidade).filter(Boolean))];
      localidades.sort((a, b) => a.localeCompare(b, 'pt-BR'));
      filtroLocalidade.replaceChildren(new Option('Todas', ''), ...localidades.map(nome => new Option(nome, nome)));
      filtroLocalidade.value = localidades.includes(selecionada) ? selecionada : '';
      contador.hidden = dados.pendentes === 0;
      contador.textContent = dados.pendentes;
      atualizarContadorOvitrampas(dados.pendentes);
      renderizar();
    } catch (erro) {
      estado.textContent = 'Não foi possível carregar as prioridades. ' + erro.message;
    } finally {
      carregando = false;
      atualizar.disabled = false;
    }
  }

  atualizar.addEventListener('click', carregar);
  for (const filtro of [filtroSituacao, filtroFaixa, filtroLocalidade, ordemPrioridade]) {
    filtro.addEventListener('change', renderizar);
  }
  return carregar;
})();
