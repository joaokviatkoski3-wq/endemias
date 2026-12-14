(() => {
  const form = document.querySelector('#ep-selecao, #ep-confirmar');
  const submit = form?.querySelector('.btn-primary');
  if (!submit) return;
  const search = form.querySelector('#ep-busca');
  const quantities = [...form.querySelectorAll('input[type=number]')];
  const summary = form.querySelector('#ep-total');
  let sending = false;
  function update() {
    const n = quantities.filter(input => input.valueAsNumber > 0).length;
    if (summary) summary.textContent = n === 1 ? '1 material selecionado' : n + ' materiais selecionados';
    submit.disabled = sending || !navigator.onLine || (search ? !n : !form.elements.aceite.checked);
    if (!navigator.onLine) submit.textContent = 'Conecte-se à internet';
    else submit.textContent = sending ? 'Enviando…' : search ? 'Revisar retirada' : 'Confirmar recebimento';
  }
  function filter() {
    const clean = s => s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
    const rows = [...form.querySelectorAll('.ep-material')];
    for (const row of rows) row.hidden = !clean(row.textContent).includes(clean(search.value));
    document.querySelector('#ep-vazio').hidden = rows.some(row => !row.hidden);
  }
  search?.addEventListener('input', filter);
  form.addEventListener('input', update);
  form.addEventListener('click', e => {
    if (e.target.dataset.step) {
      const q = e.target.parentElement.querySelector('input[type=number]');
      q.value = Math.max(0, (q.valueAsNumber || 0) + Number(e.target.dataset.step));
      update();
    }
    if (e.target.id === 'ep-voltar') history.back();
  });
  form.addEventListener('submit', e => {
    if (sending || !navigator.onLine) e.preventDefault();
    else sending = true;
    update();
  });
  addEventListener('pageshow', () => {
    sending = false;
    if (search) filter();
    else form.elements.aceite.checked = false;
    update();
  });
  addEventListener('online', update);
  addEventListener('offline', update);
  update();
})();
