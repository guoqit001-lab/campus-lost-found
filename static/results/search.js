import {
  $, api, apiDateTime, appendDesk, appendFoundAppearance, button, categories, custody, dateText, displayError,
  label, localDateTime, node, positiveId, renderPager, safePoint, show
} from './shared.js';
import { setupMap } from './map.js';

const lostId = positiveId(new URLSearchParams(location.search).get('lost_id'));
let lostLocation;
let linkedLost;
let requestNumber = 0;
let detailNumber = 0;
const cards = new Map();
const map = setupMap({ onSelect: selectMapGroup, onChoose: chooseCenter });

for (const [value, text] of Object.entries(categories)) $('category').add(new Option(text, value));

function toggleFields() {
  for (const name of ['time', 'location']) {
    const enabled = $('use-' + name).checked;
    const fields = $(name + '-fields');
    fields.hidden = !enabled;
    fields.querySelectorAll('input').forEach(input => { input.disabled = !enabled; });
  }
}

function formPoint() {
  const values = ['center-lng', 'center-lat', 'radius'].map(id => $(id).valueAsNumber);
  const [lng, lat, radius_m] = values;
  return safePoint({ lng, lat }) && Number.isInteger(radius_m) && radius_m > 0
    ? { lng, lat, radius_m } : null;
}

function chooseCenter(lng, lat) {
  if (!$('use-location').checked) return;
  $('center-lng').value = lng.toFixed(6);
  $('center-lat').value = lat.toFixed(6);
  map.draft(formPoint());
}

function fillFilters(filters = {}) {
  $('category').value = filters.category || '';
  $('q').value = filters.q || '';
  $('found-after').value = localDateTime(filters.found_after);
  $('found-before').value = localDateTime(filters.found_before);
  $('use-time').checked = Boolean(filters.found_after || filters.found_before);
  $('use-location').checked = Boolean(safePoint(filters) && filters.radius_m > 0);
  $('center-lng').value = filters.lng ?? '';
  $('center-lat').value = filters.lat ?? '';
  $('radius').value = filters.radius_m || 300;
  toggleFields();
}

function readFilters() {
  const category = $('category').value;
  const q = $('q').value.trim();
  if (!category && !q) throw new Error('请选择物品类别或填写关键词。');
  const filters = {};
  if (category) filters.category = category;
  if (q) filters.q = q;
  if ($('use-time').checked) {
    const after = apiDateTime($('found-after').value);
    const before = apiDateTime($('found-before').value);
    if (!after) throw new Error('请填写最早拾到时间。');
    if (before && Date.parse(before) < Date.parse(after)) throw new Error('最晚拾到时间须在最早拾到时间之后。');
    filters.found_after = after;
    if (before) filters.found_before = before;
  }
  if ($('use-location').checked) {
    const point = formPoint();
    if (!point) throw new Error('请在地图上选择中心点，或填写有效坐标与搜索半径。');
    Object.assign(filters, point);
  }
  if ($('desk-id').value) filters.desk_id = $('desk-id').value;
  return filters;
}

function showLost(record) {
  linkedLost = lostId;
  const location = record.location;
  const mode = location?.location_precision;
  lostLocation = mode === 'point' || mode === 'area' ? location : null;
  const where = mode === 'unknown' || !mode ? '遗失地点未知'
    : '遗失地点 · ' + (location.name || (mode === 'area' ? '大概范围' : '已填写'));
  show('lost-summary', '我的遗失记录 · ' + (record.item_name || label(categories, record.category)) + ' · ' + where);
}

function title(record) {
  return record.item_name || label(categories, record.category);
}

function foundSummary(container, record, { thumbnail = false } = {}) {
  container.append(node('h3', title(record)));
  appendFoundAppearance(container, record, { thumbnail });
  container.append(node('p', [
    label(categories, record.category), dateText(record.occurred_at), label(custody, record.custody_status)
  ].join(' · '), 'record-meta'));
  const position = record.public_location;
  const place = ['拾到地点 · ' + (position?.label || '未公开')];
  if (position?.radius_m > 0 && !position.label?.includes('约略')) place.push('位置约略');
  if (Number.isFinite(record.distance_m)) place.push('约 ' + record.distance_m + ' 米');
  container.append(node('p', place.join(' · '), 'record-meta'));
  if (record.custody_status === 'at_desk') appendDesk(container, record.pickup_desk);
  if (record.custody_status === 'pending_deposit' && record.deposit_desk) {
    container.append(node('p', '待交存至 · ' + (record.deposit_desk.name || '招领处') + '（尚未接收，等确认后再前往）', 'record-meta'));
  }
  if (record.photo_url) {
    const img = node('img', null, 'found-photo');
    img.src = record.photo_url;
    img.alt = title(record);
    img.loading = 'lazy';
    img.addEventListener('error', () => {
      img.replaceWith(node('p', '照片加载失败', 'record-meta'));
    });
    container.append(img);
  }
}

function selectCard(record) {
  for (const [id, card] of cards) card.classList.toggle('is-selected', id === record.report_id);
  map.focus(record);
}

function selectMapGroup(group, current) {
  const panel = $('map-records');
  panel.replaceChildren(node('span', '此处的候选'));
  for (const record of group) {
    panel.append(button(title(record), () => { selectCard(record); openDetails(record.report_id); }));
  }
  panel.hidden = false;
  selectCard(group.find(record => record.report_id === current) || group[0]);
}

function drawResults(data, filters, changePage) {
  if (!Array.isArray(data.items)) throw new Error('接口未返回候选列表。');
  $('result-list').replaceChildren();
  $('map-records').hidden = true;
  cards.clear();
  for (const record of data.items) {
    const card = node('li', null, 'record');
    foundSummary(card, record, { thumbnail: true });
    const actions = node('div', null, 'actions');
    actions.append(button('查看详情', () => openDetails(record.report_id)));
    if (safePoint(record.public_location)) {
      actions.append(button('在地图定位', () => selectCard(record), 'secondary map-focus'));
    }
    card.append(actions);
    cards.set(record.report_id, card);
    $('result-list').append(card);
  }
  const order = safePoint(filters) ? '按距离' : '按拾到时间';
  show('result-count', (data.total ?? data.items.length) + ' 条 · ' + order);
  const empty = show('empty-results', data.items.length ? '' : '暂无符合条件的拾物。');
  if (!data.items.length) {
    const changes = node('span', null, 'actions');
    if (safePoint(filters)) {
      changes.append(button('取消地点限制', () => adjust('use-location', false)));
      changes.append(button('扩大半径', () => {
        $('radius').value = Math.min(Number($('radius').max), Number($('radius').value) * 2);
        $('search-form').requestSubmit();
      }));
    }
    if (filters.found_after || filters.found_before) {
      changes.append(button('取消时间限制', () => adjust('use-time', false)),
        button('提前起始时间', () => $('found-after').focus()));
    }
    empty.append(changes);
  }
  renderPager($('result-pages'), data, changePage);
  map.render(data.items, lostLocation, filters);
}

function adjust(id, checked) {
  $(id).checked = checked;
  toggleFields();
  $('search-form').requestSubmit();
}

async function runSearch(filters, page = 1) {
  const current = ++requestNumber;
  show('search-status', '正在搜索…');
  try {
    const params = new URLSearchParams({ ...filters, page });
    const data = await api('/found-reports?' + params);
    if (current !== requestNumber) return;
    drawResults(data, filters, requested => runSearch(filters, requested));
    show('search-status', '');
  } catch (error) {
    if (current === requestNumber) displayError('search-status', error);
  }
}

async function loadLost(page = 1) {
  const current = ++requestNumber;
  show('lost-status', '正在读取遗失记录…');
  try {
    await api('/me');
    if (current !== requestNumber) return;
    const data = await api('/reports/' + lostId + '/matches?page=' + page);
    if (current !== requestNumber) return;
    if (!data.lost || !data.applied_filters) throw new Error('接口未返回遗失记录或默认筛选条件。');
    showLost(data.lost);
    const filters = { category: data.lost.category, ...data.applied_filters };
    fillFilters(filters);
    drawResults(data, filters, loadLost);
    show('lost-status', '');
  } catch (error) {
    if (current === requestNumber) displayError('lost-status', error);
  }
}

function claimForm(id) {
  const form = node('form', null, 'stack');
  const field = node('label', '认领说明与未公开特征');
  const input = node('textarea');
  input.required = true;
  input.maxLength = 3000;
  input.rows = 3;
  field.append(input);
  const submit = node('button', '提交认领');
  form.append(field, submit);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const evidence_text = input.value.trim();
    if (!evidence_text || submit.disabled) return;
    submit.disabled = true;
    show('detail-status', '正在提交…');
    try {
      const session = await api('/me');
      const data = await api('/found-reports/' + id + '/claims', {
        method: 'POST', session, body: { evidence_text, ...(linkedLost && { lost_report_id: linkedLost }) }
      });
      const claimId = positiveId(data.claim_id);
      if (!claimId) throw new Error('接口未返回认领编号，请在我的认领中查看。');
      location.assign('/claims/index.html?claim_id=' + claimId);
    } catch (error) {
      displayError('detail-status', error);
      submit.disabled = false;
    }
  });
  return form;
}

async function openDetails(rawId) {
  const id = positiveId(rawId);
  if (!id) return;
  const current = ++detailNumber;
  const dialog = $('found-dialog');
  $('detail-title').textContent = '拾物详情';
  $('found-detail').replaceChildren();
  show('detail-status', '正在读取…');
  if (!dialog.open) dialog.showModal();
  try {
    const record = await api('/found-reports/' + id);
    if (current !== detailNumber || !dialog.open) return;
    const detail = $('found-detail');
    foundSummary(detail, record);
    const startClaim = button('这是我的', () => {
      const form = claimForm(id);
      startClaim.replaceWith(form);
      form.querySelector('textarea').focus();
    }, '');
    if (record.custody_status !== 'returned') detail.append(startClaim);
    show('detail-status', '');
  } catch (error) {
    if (current === detailNumber) displayError('detail-status', error);
  }
}

$('search-form').addEventListener('submit', event => {
  event.preventDefault();
  try {
    const filters = readFilters();
    if (!linkedLost) show('lost-status', '');
    runSearch(filters);
  } catch (error) {
    displayError('search-status', error);
  }
});
for (const id of ['use-time', 'use-location']) $(id).addEventListener('change', () => {
  toggleFields();
  if (id === 'use-location') map.draft($(id).checked ? formPoint() : null);
});
for (const id of ['center-lng', 'center-lat', 'radius']) $(id).addEventListener('change', () => map.draft(formPoint()));
toggleFields();
if (lostId) loadLost();
else if (new URLSearchParams(location.search).has('lost_id')) show('lost-status', '遗失记录编号无效，可直接搜索公开拾物。');

api('/desks').then(data => {
  for (const desk of data.items) {
    const id = positiveId(desk.desk_id);
    if (id) $('desk-id').add(new Option(desk.name || '招领处 ' + id, id));
  }
}).catch(() => {
  $('desk-id').options[0].textContent = '招领处暂不可用';
  $('desk-id').disabled = true;
});
