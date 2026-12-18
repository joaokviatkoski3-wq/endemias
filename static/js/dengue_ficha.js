(() => {
  const localidade = document.getElementById('ficha-localidade');
  const ubs = document.getElementById('ficha-unidade');
  if (!localidade || !ubs) return;
  const confirmar = document.getElementById('dengue-confirmar-ubs');
  const confirmada = confirmar.querySelector('input');
  const mensagem = document.getElementById('dengue-ubs-sugestao');
  let sugeridaAnterior = localidade.selectedOptions[0]?.dataset.ubs || '';
  if (!ubs.value && sugeridaAnterior) ubs.value = sugeridaAnterior;
  function atualizar() {
    const sugerida = localidade.selectedOptions[0]?.dataset.ubs || '';
    confirmar.hidden = !sugerida || !ubs.value || sugerida === ubs.value;
    mensagem.textContent = sugerida ? `UBS da localidade: ${sugerida}.` : '';
  }
  localidade.addEventListener('change', () => {
    const sugerida = localidade.selectedOptions[0]?.dataset.ubs || '';
    if (!ubs.value || ubs.value === sugeridaAnterior) ubs.value = sugerida;
    sugeridaAnterior = sugerida;
    confirmada.checked = false;
    atualizar();
  });
  ubs.addEventListener('change', () => {
    confirmada.checked = false;
    atualizar();
  });
  atualizar();
})();
