/* ═══════════════════════════
   SIDEBAR MOBILE
═══════════════════════════ */
function openSidebar()  { document.getElementById('sidebar-mobile').classList.add('open'); document.getElementById('overlay').classList.add('open'); }
function closeSidebar() { document.getElementById('sidebar-mobile').classList.remove('open'); document.getElementById('overlay').classList.remove('open'); }

function setDesktopNav(open) {
  const shell = document.getElementById('app-shell');
  const btn = document.getElementById('sidebarToggle');
  if (!shell || !btn) return;
  shell.classList.toggle('sidebar-open', open);
  if (btn) {
    btn.classList.toggle('active', open);
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    btn.setAttribute('aria-label', open ? 'Ocultar navegacao' : 'Mostrar navegacao');
    btn.setAttribute('title', open ? 'Ocultar navegacao' : 'Mostrar navegacao');
  }
}

function toggleDesktopNav() {
  const shell = document.getElementById('app-shell');
  const open = !(shell && shell.classList.contains('sidebar-open'));
  setDesktopNav(open);
  localStorage.setItem('desktop_nav_open', open ? '1' : '0');
}
window.toggleDesktopNav = toggleDesktopNav;

function escapeAttr(value) {
  return String(value ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[c]));
}

function selectedMultiOptions(select) {
  return Array.from(select?.selectedOptions || []).filter(opt => opt.value);
}

function updateMultiPickerLabel(select) {
  const picker = select.nextElementSibling?.classList?.contains('multi-picker') ? select.nextElementSibling : null;
  if (!picker) return;
  const labels = selectedMultiOptions(select).map(opt => opt.textContent.trim());
  const text = labels.length ? (labels.length <= 2 ? labels.join(', ') : `${labels.length} selecionados`) : (select.dataset.placeholder || 'Todos');
  picker.querySelector('.multi-picker-label').textContent = text;
}

function closeMultiPickers(except=null) {
  document.querySelectorAll('.multi-picker.open').forEach(picker => {
    if (picker !== except) {
      picker.classList.remove('open');
      picker.querySelector('.multi-picker-trigger')?.setAttribute('aria-expanded', 'false');
    }
  });
}

function initMultiPickers() {
  document.querySelectorAll('select[data-multi-picker][multiple]').forEach(select => {
    if (select.dataset.multiEnhanced === '1') return;
    select.dataset.multiEnhanced = '1';
    select.dataset.placeholder = select.dataset.placeholder || select.querySelector('option[value=""]')?.textContent?.trim() || 'Todos';
    const picker = document.createElement('div');
    picker.className = 'multi-picker';
    const options = Array.from(select.options).filter(opt => opt.value).map(opt => `
      <label class="multi-picker-option">
        <input type="checkbox" value="${escapeAttr(opt.value)}" ${opt.selected ? 'checked' : ''}>
        <span>${escapeAttr(opt.textContent.trim())}</span>
      </label>
    `).join('');
    const searchPlaceholder = select.dataset.searchPlaceholder;
    const search = searchPlaceholder ? `
      <input class="multi-picker-search" type="search" autocomplete="off"
             placeholder="${escapeAttr(searchPlaceholder)}" aria-label="${escapeAttr(searchPlaceholder)}">
    ` : '';
    const selectVisible = select.hasAttribute('data-select-visible')
      ? '<button class="btn btn-ghost btn-sm multi-picker-select-visible" type="button">Selecionar visíveis</button>'
      : '';
    picker.innerHTML = `
      <button class="multi-picker-trigger" type="button" aria-haspopup="listbox" aria-expanded="false" ${select.disabled ? 'disabled' : ''}>
        <span class="multi-picker-label"></span>
      </button>
      <div class="multi-picker-menu" role="listbox" aria-multiselectable="true">
        ${search}
        ${options}
        <span class="multi-picker-empty" hidden>Nenhuma opção encontrada.</span>
        <div class="multi-picker-actions">
          ${selectVisible}
          <button class="btn btn-ghost btn-sm multi-picker-clear" type="button">Limpar</button>
        </div>
      </div>`;
    select.insertAdjacentElement('afterend', picker);

    picker.querySelector('.multi-picker-trigger').addEventListener('click', ev => {
      ev.stopPropagation();
      const abrir = !picker.classList.contains('open');
      closeMultiPickers(picker);
      picker.classList.toggle('open', abrir);
      picker.querySelector('.multi-picker-trigger').setAttribute('aria-expanded', abrir ? 'true' : 'false');
    });
    picker.querySelectorAll('input[type="checkbox"]').forEach(check => {
      check.addEventListener('change', () => {
        const opt = Array.from(select.options).find(item => item.value === check.value);
        if (opt) opt.selected = check.checked;
        updateMultiPickerLabel(select);
        select.dispatchEvent(new Event('change', {bubbles:true}));
      });
    });
    picker.querySelector('.multi-picker-search')?.addEventListener('input', ev => {
      const termo = ev.currentTarget.value.trim().toLocaleLowerCase('pt-BR');
      let visiveis = 0;
      picker.querySelectorAll('.multi-picker-option').forEach(label => {
        const visivel = !termo || label.textContent.trim().toLocaleLowerCase('pt-BR').includes(termo);
        label.hidden = !visivel;
        if (visivel) visiveis += 1;
      });
      picker.querySelector('.multi-picker-empty').hidden = visiveis > 0;
    });
    picker.querySelector('.multi-picker-select-visible')?.addEventListener('click', ev => {
      ev.stopPropagation();
      picker.querySelectorAll('.multi-picker-option:not([hidden]) input[type="checkbox"]').forEach(check => {
        check.checked = true;
        const opt = Array.from(select.options).find(item => item.value === check.value);
        if (opt) opt.selected = true;
      });
      updateMultiPickerLabel(select);
      select.dispatchEvent(new Event('change', {bubbles:true}));
    });
    picker.querySelector('.multi-picker-clear').addEventListener('click', ev => {
      ev.stopPropagation();
      Array.from(select.options).forEach(opt => opt.selected = false);
      picker.querySelectorAll('input[type="checkbox"]').forEach(check => check.checked = false);
      updateMultiPickerLabel(select);
      select.dispatchEvent(new Event('change', {bubbles:true}));
    });
    updateMultiPickerLabel(select);
  });
}

function refreshMultiPicker(selectOrId) {
  const select = typeof selectOrId === 'string' ? document.getElementById(selectOrId) : selectOrId;
  if (!select?.matches('select[data-multi-picker][multiple]')) return;
  if (select.nextElementSibling?.classList?.contains('multi-picker')) {
    select.nextElementSibling.remove();
  }
  delete select.dataset.multiEnhanced;
  initMultiPickers();
}
window.refreshMultiPicker = refreshMultiPicker;

/* Ordenação acessível e reutilizável para tabelas carregadas no navegador. */
const tableSortCollator = new Intl.Collator('pt-BR', {
  sensitivity: 'base',
  numeric: true,
});

function tableSortValue(cell, type) {
  const raw = String(cell?.dataset?.sortValue ?? cell?.textContent ?? '').trim();
  if (!raw || raw === '-') return {empty:true, value:null};
  if (type === 'number') {
    const parsed = Number(raw.replace(',', '.'));
    return {empty:Number.isNaN(parsed), value:parsed};
  }
  if (type === 'date') {
    const iso = raw.match(/^(\d{4})-(\d{2})-(\d{2})/);
    const br = raw.match(/^(\d{2})\/(\d{2})\/(\d{4})/);
    const value = iso
      ? Number(`${iso[1]}${iso[2]}${iso[3]}`)
      : br ? Number(`${br[3]}${br[2]}${br[1]}`) : Number.NaN;
    return {empty:Number.isNaN(value), value};
  }
  return {empty:false, value:raw};
}

function tableSortGroups(tbody) {
  const groups = [];
  Array.from(tbody?.children || []).forEach(row => {
    if (row.matches('[data-sort-detail]') && groups.length) {
      groups[groups.length - 1].rows.push(row);
    } else {
      groups.push({rows:[row], originalIndex:groups.length});
    }
  });
  return groups;
}

function applySortableTable(table) {
  const column = Number(table?.dataset?.sortColumn);
  const direction = table?.dataset?.sortDirection;
  const tbody = table?.tBodies?.[0];
  const header = table?.tHead?.rows?.[0]?.cells?.[column];
  if (!tbody || !header || !['asc', 'desc'].includes(direction)) return;
  const type = header.dataset.sortType || 'text';
  const groups = tableSortGroups(tbody);
  groups.sort((a, b) => {
    const av = tableSortValue(a.rows[0]?.cells?.[column], type);
    const bv = tableSortValue(b.rows[0]?.cells?.[column], type);
    if (av.empty !== bv.empty) return av.empty ? 1 : -1;
    if (av.empty && bv.empty) return a.originalIndex - b.originalIndex;
    const compared = type === 'text'
      ? tableSortCollator.compare(av.value, bv.value)
      : av.value - bv.value;
    return (direction === 'desc' ? -compared : compared) || (a.originalIndex - b.originalIndex);
  });
  const fragment = document.createDocumentFragment();
  groups.forEach(group => group.rows.forEach(row => fragment.appendChild(row)));
  tbody.appendChild(fragment);
}

function updateSortableHeaders(table) {
  const activeColumn = Number(table.dataset.sortColumn);
  const direction = table.dataset.sortDirection;
  table.querySelectorAll('thead th[data-sort-type]').forEach(th => {
    const active = th.cellIndex === activeColumn && ['asc', 'desc'].includes(direction);
    th.setAttribute('aria-sort', active ? (direction === 'asc' ? 'ascending' : 'descending') : 'none');
  });
}

function activateSortableHeader(header) {
  const table = header.closest('table[data-sortable-table]');
  if (!table) return;
  const sameColumn = Number(table.dataset.sortColumn) === header.cellIndex;
  const defaultDirection = header.dataset.sortDefault || (header.dataset.sortType === 'text' ? 'asc' : 'desc');
  table.dataset.sortColumn = String(header.cellIndex);
  table.dataset.sortDirection = sameColumn
    ? (table.dataset.sortDirection === 'asc' ? 'desc' : 'asc')
    : defaultDirection;
  updateSortableHeaders(table);
  applySortableTable(table);
}

function initSortableTables(root=document) {
  const tables = [];
  if (root.matches?.('table[data-sortable-table]')) tables.push(root);
  tables.push(...(root.querySelectorAll?.('table[data-sortable-table]') || []));
  tables.forEach(table => {
    table.querySelectorAll('thead th[data-sort-type]').forEach(header => {
      if (header.dataset.sortReady === '1') return;
      header.dataset.sortReady = '1';
      header.classList.add('sort');
      header.tabIndex = 0;
      header.setAttribute('aria-sort', 'none');
      const label = header.dataset.sortLabel || header.textContent.trim();
      header.title = `Ordenar por ${label}`;
      header.addEventListener('click', () => activateSortableHeader(header));
      header.addEventListener('keydown', event => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          activateSortableHeader(header);
        }
      });
    });
    updateSortableHeaders(table);
  });
}

function refreshSortableTable(tableOrId) {
  const table = typeof tableOrId === 'string' ? document.getElementById(tableOrId) : tableOrId;
  if (!table) return;
  initSortableTables(table);
  applySortableTable(table);
}
window.refreshSortableTable = refreshSortableTable;

function atualizarContadorOvitrampas(total) {
  document.querySelectorAll('[data-ovi-menu-badge]').forEach(badge => {
    badge.hidden = total < 1;
    badge.textContent = String(total);
    badge.setAttribute('aria-label', total + (total === 1 ? ' armadilha com pendência' : ' armadilhas com pendências'));
    const link = badge.closest('a');
    if (link) link.href = total ? '/ovitrampas?aba=risco' : '/ovitrampas';
  });
}

async function consultarContadorOvitrampas() {
  if (!document.querySelector('[data-ovi-menu-badge]')) return;
  try {
    const resposta = await fetch('/api/ovitrampas/risco?contador=1');
    if (resposta.ok && !resposta.redirected) atualizarContadorOvitrampas((await resposta.json()).pendentes);
  } catch {
    // Mantém o último valor conhecido enquanto a rede estiver indisponível.
  }
}

document.addEventListener('DOMContentLoaded', () => {
  setDesktopNav(localStorage.getItem('desktop_nav_open') === '1');
  initMultiPickers();
  initSortableTables();

  const overlay = document.getElementById('overlay');
  const mobileClose = document.getElementById('sidebarMobileClose');
  const mobileOpen = document.getElementById('sidebarMobileOpen');
  const desktopToggle = document.getElementById('sidebarToggle');
  const userToggle = document.getElementById('userMenuToggle');
  const themeToggle = document.getElementById('btnDark');

  if (overlay) overlay.addEventListener('click', closeSidebar);
  if (mobileClose) mobileClose.addEventListener('click', closeSidebar);
  if (mobileOpen) mobileOpen.addEventListener('click', openSidebar);
  if (desktopToggle) desktopToggle.addEventListener('click', toggleDesktopNav);
  if (userToggle) userToggle.addEventListener('click', toggleUserMenu);
  if (themeToggle) themeToggle.addEventListener('click', toggleDark);
  consultarContadorOvitrampas();
  if (mobileOpen) mobileOpen.addEventListener('click', consultarContadorOvitrampas);
  if (desktopToggle) desktopToggle.addEventListener('click', consultarContadorOvitrampas);

  document.querySelectorAll('form[data-confirm]').forEach(form => {
    form.addEventListener('submit', event => {
      const message = form.getAttribute('data-confirm');
      if (message && !window.confirm(message)) event.preventDefault();
    });
  });
});

document.addEventListener('click', () => closeMultiPickers());

function toggleUserMenu() {
  const m = document.getElementById('user-menu');
  if (!m) return;
  m.style.display = getComputedStyle(m).display === 'none' ? 'block' : 'none';
}
document.addEventListener('click', e => {
  const wrap = document.getElementById('user-menu-wrap');
  if (wrap && !wrap.contains(e.target)) {
    const m = document.getElementById('user-menu');
    if (m) m.style.display = 'none';
  }
});

/* ═══════════════════════════
   RELÓGIO
═══════════════════════════ */
function epidemiologicalYearStart(year) {
  const jan4 = new Date(year, 0, 4);
  const start = new Date(year, 0, 4 - jan4.getDay());
  start.setHours(0, 0, 0, 0);
  return start;
}

function epidemiologicalWeek(date) {
  const day = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  let year = day.getFullYear();
  let start = epidemiologicalYearStart(year);
  const nextStart = epidemiologicalYearStart(year + 1);
  if (day < start) {
    year -= 1;
    start = epidemiologicalYearStart(year);
  } else if (day >= nextStart) {
    year += 1;
    start = nextStart;
  }
  return {
    year,
    week: Math.floor((day - start) / (7 * 24 * 60 * 60 * 1000)) + 1,
  };
}

function tick() {
  const n = new Date();
  const d = n.toLocaleDateString('pt-BR',{weekday:'short',day:'2-digit',month:'short'});
  const t = n.toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'});
  const epi = epidemiologicalWeek(n);
  const clock = document.getElementById('clock');
  if (!clock) return;
  clock.textContent = d + ' · ' + t + ' · SE ' + String(epi.week).padStart(2, '0') + '/' + epi.year;
  clock.title = 'Semana epidemiológica ' + String(epi.week).padStart(2, '0') + ' de ' + epi.year;
}
tick(); setInterval(tick, 30000);

/* ═══════════════════════════
   TEMA ESCURO
═══════════════════════════ */
function getSavedTheme() {
  const theme = localStorage.getItem('theme');
  if (theme === 'light' || theme === 'dark') return theme;
  return localStorage.getItem('dark') === '1' ? 'dark' : 'light';
}

let currentTheme = getSavedTheme();
let darkMode = currentTheme === 'dark';
function applyTheme() {
  darkMode = currentTheme === 'dark';
  document.documentElement.setAttribute('data-theme', currentTheme);
  localStorage.setItem('theme', currentTheme);
  localStorage.setItem('dark', darkMode ? '1' : '0');
  document.getElementById('btnDark').innerHTML = darkMode ? '<img src="/static/icons/sol.svg" alt="☀" class="icon-svg">️' : '<img src="/static/icons/lua.svg" alt="🌙" class="icon-svg">';
  // Atualiza Chart.js existente
  refreshChartsTheme();
}
function toggleDark() {
  currentTheme = currentTheme === 'dark' ? 'light' : 'dark';
  applyTheme();
}
window.toggleDark = toggleDark;
applyTheme();

function refreshChartsTheme() {
  const gridColor = darkMode ? '#253552' : '#dde4f5';
  const textColor = darkMode ? '#8a9fc0' : '#4a5878';
  document.querySelectorAll('canvas').forEach(el => {
    if(el._chart) {
      const c = el._chart;
      if(c.options.scales) {
        Object.values(c.options.scales).forEach(s => {
          if(s.ticks) s.ticks.color = textColor;
          if(s.grid)  s.grid.color  = gridColor;
        });
      }
      if(c.options.plugins?.legend?.labels) {
        c.options.plugins.legend.labels.color = textColor;
      }
      c.update('none');
    }
  });
}

/* ═══════════════════════════
   FILTROS COLLAPSIBLE
═══════════════════════════ */
function toggleFilter(id) {
  const body = document.getElementById(id);
  const tog  = document.querySelector(`[data-target="${id}"] .filter-toggle`);
  if(!body) return;
  const open = body.classList.toggle('open');
  if(tog) tog.classList.toggle('open', open);
  localStorage.setItem('filter_' + id, open ? '1' : '0');
}
document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.filter-body').forEach(b => {
    const saved = localStorage.getItem('filter_' + b.id);
    if(saved !== '0') { // default aberto
      b.classList.add('open');
      const tog = document.querySelector(`[data-target="${b.id}"] .filter-toggle`);
      if(tog) tog.classList.add('open');
    }
  });
});

/* ═══════════════════════════
   TABS
═══════════════════════════ */
function openTab(id, btn) {
  document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById(id).classList.add('active');
  btn.classList.add('active');
}

/* ═══════════════════════════
   TOAST
═══════════════════════════ */
function toast(msg, type='info', dur=3000) {
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  const icon = type==='success'?'<img src="/static/icons/check.svg" alt="✓" class="icon-svg">':type==='error'?'<img src="/static/icons/fechar.svg" alt="✕" class="icon-svg">':'ℹ';
  const iconEl = document.createElement('span');
  iconEl.innerHTML = icon;
  const messageEl = document.createElement('span');
  messageEl.textContent = String(msg);
  el.append(iconEl, messageEl);
  document.getElementById('toast-area').appendChild(el);
  setTimeout(() => el.style.opacity='0', dur - 300);
  setTimeout(() => el.remove(), dur);
}

/* ═══════════════════════════
   CHART.JS DEFAULTS
═══════════════════════════ */
Chart.defaults.font.family = "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif";
Chart.defaults.font.size   = 11;
Chart.defaults.color       = '#4a5878';
Chart.defaults.plugins.legend.labels.boxWidth = 10;
Chart.defaults.plugins.legend.labels.padding  = 12;
Chart.defaults.plugins.tooltip.padding        = 10;
Chart.defaults.plugins.tooltip.cornerRadius   = 6;
Chart.defaults.plugins.tooltip.boxPadding     = 4;

const PAL = ['#1a4fba','#22c55e','#f59e0b','#ef4444','#8b5cf6','#06b6d4','#10b981','#f97316','#e11d48','#7c3aed'];
const PAL2 = ['#3b82f6','#a3e635','#fbbf24','#f87171','#a78bfa','#38bdf8','#34d399','#fb923c','#fb7185','#c084fc'];

function mkChart(id, cfg) {
  const el = document.getElementById(id);
  if(!el) return null;
  if(el._chart) el._chart.destroy();
  cfg.options = cfg.options || {};
  cfg.options.responsive = true;
  cfg.options.maintainAspectRatio = false;

  // O Chart.js desenha na resolucao da tela (quase sempre 1x). Na impressao a
  // impressora amplia esse bitmap e o grafico sai serrilhado, junto com as
  // etiquetas. Gerar em 3x deixa traco e texto nitidos no papel, sem mudar o
  // tamanho aparente na tela.
  if (cfg.options.devicePixelRatio === undefined) {
    cfg.options.devicePixelRatio = Math.max(window.devicePixelRatio || 1, 3);
  }

  // ── Datalabels automáticos por tipo ──────────────────────────────────
  const tipo = cfg.type;
  const tc = darkMode ? '#c8d8f0' : '#1a2540';
  const tcLight = darkMode ? '#8a9fc0' : '#64748b';

  cfg.options.plugins = cfg.options.plugins || {};
  const dl = cfg.options.plugins.datalabels || {};

  if (tipo === 'bar' || tipo === 'horizontalBar') {
    cfg.options.plugins.datalabels = Object.assign({
      anchor: 'end', align: 'end', offset: 2,
      color: tc, font: { size: 10, weight: '600' },
      formatter: v => v > 0 ? fmtNum(v) : '',
      clip: false,
    }, dl);
  } else if (tipo === 'doughnut' || tipo === 'pie') {
    cfg.options.plugins.datalabels = Object.assign({
      color: '#fff', font: { size: 11, weight: '700' },
      formatter: (v, ctx) => {
        const total = ctx.chart.data.datasets[0].data.reduce((a,b)=>a+b,0);
        const pct = total > 0 ? Math.round(v/total*100) : 0;
        return pct >= 5 ? `${fmtNum(v)}\n${pct}%` : '';
      },
      textAlign: 'center',
    }, dl);
  } else if (tipo === 'line') {
    cfg.options.plugins.datalabels = Object.assign({
      anchor: 'top', align: 'top', offset: 3,
      color: tc, font: { size: 9, weight: '600' },
      formatter: v => v > 0 ? fmtNum(v) : '',
      backgroundColor: darkMode ? 'rgba(20,40,80,.6)' : 'rgba(255,255,255,.75)',
      borderRadius: 3, padding: { left: 3, right: 3, top: 1, bottom: 1 },
      display: ctx => ctx.dataset.data.length <= 24,  // só mostra se não for muito denso
    }, dl);
  } else {
    cfg.options.plugins.datalabels = Object.assign({ display: false }, dl);
  }

  Chart.register(ChartDataLabels);
  const c = new Chart(el, cfg);
  el._chart = c;
  return c;
}

function eixos(opts={}) {
  const gc = darkMode ? '#253552' : '#dde4f5';
  const tc = darkMode ? '#8a9fc0' : '#4a5878';
  return {
    x: { grid:{color:gc,drawBorder:false}, ticks:{color:tc,maxRotation:30}, ...(opts.x||{}) },
    y: { grid:{color:gc,drawBorder:false}, ticks:{color:tc}, beginAtZero:true, ...(opts.y||{}) },
  };
}

/* ═══════════════════════════
   UTILITÁRIOS GERAIS
═══════════════════════════ */
/* ═══════════════════════════
   FILTROS PERSISTENTES
═══════════════════════════ */
const _FILTROS_KEY = 'end_filtros_v3';
function salvarFiltros(pagina, dados) {
  try {
    const all = JSON.parse(sessionStorage.getItem(_FILTROS_KEY) || '{}');
    all[pagina] = dados;
    sessionStorage.setItem(_FILTROS_KEY, JSON.stringify(all));
  } catch(e) {}
}
function carregarFiltros(pagina) {
  try {
    const all = JSON.parse(sessionStorage.getItem(_FILTROS_KEY) || '{}');
    return all[pagina] || null;
  } catch(e) { return null; }
}
function limparFiltrosPagina(pagina) {
  try {
    const all = JSON.parse(sessionStorage.getItem(_FILTROS_KEY) || '{}');
    delete all[pagina];
    sessionStorage.setItem(_FILTROS_KEY, JSON.stringify(all));
  } catch(e) {}
}

function fmtNum(n) {
  if(n===null||n===undefined) return '—';
  return Number(n).toLocaleString('pt-BR');
}
function fmtDate(d) {
  if(!d) return '—';
  const p = String(d).substring(0,10).split('-');
  if(p.length<3) return d;
  return `${p[2]}/${p[1]}/${p[0]}`;
}
function fmtPct(v) { return (v||0).toFixed(1) + '%'; }

function badgeStatus(st) {
  const map = {
    'pendente':               ['badge-pendente',  '⏳ pendente'],
    'impressa':               ['badge-impressa',  '<img src="/static/icons/imprimir.svg" alt="🖨" class="icon-svg">️ impressa'],
    'entregue':               ['badge-entregue',  '<img src="/static/icons/check.svg" alt="✓" class="icon-svg"> entregue'],
    'morador não localizado': ['badge-naoloc',    '<img src="/static/icons/alerta.svg" alt="⚠" class="icon-svg"> não localizado'],
    'dados inconsistentes':   ['badge-inconsist', '<img src="/static/icons/alerta.svg" alt="⚠" class="icon-svg"> inconsistente'],
    'arquivada':              ['badge-arquivada', '— arquivada'],
  };
  const [cls, txt] = map[st] || ['badge-sc', st || 'sem status'];
  return `<span class="badge ${cls}">${txt}</span>`;
}

function tagTipo(tipo) {
  const c = WORK_TYPE_COLORS[tipo] || '#64748b';
  return `<span class="tag-tipo" style="background:${c}20;color:${c}">${escapeAttr(tipo)}</span>`;
}

function paginarListaOperacional(id, dados, carregar) {
  const area = document.getElementById(id);
  area.replaceChildren();
  const pagina = Number(dados.pagina || 1), paginas = Number(dados.paginas || 1);
  if (paginas <= 1) return;
  for (const [texto, destino, desabilitado] of [['Anterior', pagina - 1, pagina <= 1], ['Próxima', pagina + 1, pagina >= paginas]]) {
    const botao = document.createElement('button');
    botao.type = 'button'; botao.className = 'btn btn-outline';
    botao.textContent = texto; botao.disabled = desabilitado;
    botao.addEventListener('click', () => carregar(destino));
    area.append(botao);
    if (texto === 'Anterior') area.append(document.createTextNode(` Página ${pagina} de ${paginas} `));
  }
}

function detalhesRegistroOperacional(registro, campos) {
  return '<button type="button" class="btn btn-outline" data-detalhes-operacionais>Detalhes</button><template><dl style="display:grid;grid-template-columns:minmax(100px,1fr) minmax(140px,2fr);gap:10px 16px;overflow-wrap:anywhere;">' + campos.map(([chave, titulo]) => {
    const valor = registro[chave];
    const texto = typeof valor === 'number' ? valor.toLocaleString('pt-BR') : (valor ?? 'Não informado');
    return `<dt style="font-weight:600;">${escapeAttr(titulo)}</dt><dd style="margin:0;">${escapeAttr(texto)}</dd>`;
  }).join('') + '</dl></template>';
}

document.addEventListener('click', event => {
  const botao = event.target.closest('[data-detalhes-operacionais]');
  if (!botao) return;
  const dialogo = document.createElement('dialog');
  dialogo.style.cssText = 'position:fixed;inset:0;margin:auto;max-width:min(640px,90vw);max-height:85vh;overflow:auto;border:1px solid var(--border);border-radius:10px;padding:24px;background:var(--surface);color:var(--text);';
  const titulo = document.createElement('h2'); titulo.textContent = 'Detalhes do registro';
  const fechar = document.createElement('button'); fechar.type = 'button';
  fechar.className = 'btn btn-primary'; fechar.textContent = 'Fechar';
  fechar.addEventListener('click', () => dialogo.close());
  dialogo.addEventListener('close', () => dialogo.remove());
  dialogo.append(titulo, botao.nextElementSibling.content.cloneNode(true), fechar);
  document.body.append(dialogo); dialogo.showModal();
});

function buildQS(form) {
  const fd = new FormData(form);
  const p  = new URLSearchParams();
  for(const [k,v] of fd.entries()) { if(v) p.append(k,v); }
  return p.toString();
}

/* API helper */
async function apiGet(url) {
  const r = await fetch(url);
  if(!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}

/* SEC-03: helper para obter token CSRF da meta tag */
if (!window.confirmacaoDupla) {
  window.confirmacaoDupla = mensagem =>
    window.confirm(mensagem) && window.confirm('Confirmar esta ação?');
}

function getCsrf() {
  return document.querySelector('meta[name="csrf-token"]')?.content || '';
}

/* Helper para fetch POST com CSRF automático */
async function apiPost(url, body, isJson=true) {
  const headers = { 'X-CSRFToken': getCsrf() };
  let fetchBody;
  if (isJson) {
    headers['Content-Type'] = 'application/json';
    fetchBody = JSON.stringify(body);
  } else {
    fetchBody = body; // FormData — não setar Content-Type
  }
  const r = await fetch(url, { method: 'POST', headers, body: fetchBody });
  if (!r.ok) {
    const err = await r.json().catch(() => ({ erro: `HTTP ${r.status}` }));
    throw new Error(err.erro || `HTTP ${r.status}`);
  }
  return r.json();
}

async function apiDelete(url) {
  const r = await fetch(url, {method: 'DELETE', headers: {'X-CSRFToken': getCsrf()}});
  if (!r.ok) {
    const err = await r.json().catch(() => ({ erro: `HTTP ${r.status}` }));
    throw new Error(err.erro || `HTTP ${r.status}`);
  }
  return r.json();
}

// ── Lembretes de agenda ──────────────────────────────────────────────────────
(function() {
  if (document.body.hasAttribute('data-central-campo')) return;
  const STORAGE_KEY = 'agenda_notif_visto';

  function padZero(n){ return String(n).padStart(2,'0'); }
  function fmtDT(iso){
    if (!iso) return '';
    const d = new Date(iso);
    return `${padZero(d.getDate())}/${padZero(d.getMonth()+1)} ${padZero(d.getHours())}:${padZero(d.getMinutes())}`;
  }

  async function verificarLembretes() {
    try {
      const r = await fetch('/api/agenda/lembretes');
      const eventos = await r.json();
      if (!eventos.length) return;

      // Badge na nav
      const badges = [document.getElementById('badge-agenda'), document.getElementById('badge-agenda-mobile')];
      badges.forEach(b => { if(b){ b.textContent = eventos.length; b.style.display = 'inline'; }});

      // Notificação do browser (só uma vez por sessão por conjunto)
      const vistoKey = eventos.map(e=>e.id_evento).join(',');
      if (localStorage.getItem(STORAGE_KEY) === vistoKey) return;

      if ('Notification' in window) {
        const perm = await Notification.requestPermission();
        if (perm === 'granted') {
          eventos.forEach(ev => {
            const n = new Notification('📅 Agenda — ' + ev.titulo, {
              body: (AGENDA_TYPE_LABELS[ev.tipo]||ev.tipo) + ' · ' + fmtDT(ev.data_inicio),
              icon: '/static/img/logo_endemias.png',
              tag:  'agenda_' + ev.id_evento,
            });
            n.onclick = () => { window.focus(); window.location.href = '/agenda'; n.close(); };
            setTimeout(() => n.close(), 10000);
          });
          localStorage.setItem(STORAGE_KEY, vistoKey);
        }
      }
    } catch(e) { /* silencioso */ }
  }

  // Verificar após 2s (aguarda page load) e depois a cada 15min
  setTimeout(verificarLembretes, 2000);
  setInterval(verificarLembretes, 15 * 60 * 1000);
})();
