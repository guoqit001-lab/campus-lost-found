import { $, api, button, custody, displayError, label, link, node, positiveId, renderPager, show } from '../results/shared.js';

let session;
let requestNumber = 0;
let accepting = false;

function depositControls(id) {
  const open = button('确认接收', () => {
    controls.replaceChildren(node('p', '确认工作人员已收到实物。'),
      submit, button('取消', () => controls.replaceChildren(open)));
    submit.focus();
  });
  const submit = button('已收到实物，确认接收', async () => {
    if (accepting) return;
    accepting = true;
    submit.disabled = true;
    show('deposit-status', '正在确认接收…');
    try {
      const data = await api('/reports/' + id + '/accept-deposit', { method: 'POST', session });
      if (data.custody_status !== 'at_desk') throw new Error('暂未确认入库，请刷新队列查看。');
      show('deposit-status', '已接收实物，记录 #' + id + ' 已交存。');
      await loadQueue();
    } catch (error) {
      displayError('deposit-status', error);
      if (error.status === 409) await loadQueue();
    } finally {
      accepting = false;
      submit.disabled = false;
    }
  }, '');
  const controls = node('div', null, 'actions');
  controls.append(open);
  return controls;
}

function renderQueueItem(record, stage) {
  const item = node('li', null, 'record');
  const id = positiveId(record.report_id);
  const claim = positiveId(record.claim_id);
  item.append(node('h3', record.item_name || '拾物 #' + id),
    node('p', '记录 #' + id + ' · ' + label(custody, record.custody_status), 'record-meta'));
  if (stage === 'pending_deposit' && id && record.custody_status === 'pending_deposit') {
    item.append(depositControls(id));
  } else if (claim) {
    item.append(link('查看认领 #' + claim, '/claims/index.html?claim_id=' + claim));
  }
  return item;
}

async function loadQueue(page = 1) {
  const current = ++requestNumber;
  const deskId = $('desk-select').value;
  const stage = $('queue-stage').value;
  $('queue-items').replaceChildren();
  $('queue-pages').replaceChildren();
  show('queue-status', '正在读取队列…');
  try {
    const data = await api('/desks/' + deskId + '/queue?' + new URLSearchParams({ stage, page }));
    if (current !== requestNumber) return;
    $('queue-items').replaceChildren(...data.items.map(record => renderQueueItem(record, stage)));
    show('queue-status', data.items.length ? '' : '当前队列没有待处理记录。');
    renderPager($('queue-pages'), data, loadQueue);
  } catch (error) {
    if (current === requestNumber) displayError('queue-status', error);
  }
}

async function init() {
  try {
    session = await api('/me');
    const deskIds = Array.isArray(session.desk_ids) ? session.desk_ids.map(positiveId).filter(Boolean) : [];
    if (!session.roles?.includes('desk_staff') || !deskIds.length) {
      show('access-status', '当前账号没有招领处值班权限。');
      return;
    }
    const { items: desks } = await api('/desks').catch(() => ({ items: [] }));
    for (const id of deskIds) {
      const desk = desks.find(entry => entry.desk_id === id);
      $('desk-select').add(new Option(desk?.name || '招领处 ' + id, id));
    }
    $('desk-view').hidden = false;
    show('access-status', '');
    loadQueue();
  } catch (error) {
    displayError('access-status', error);
  }
}

for (const id of ['desk-select', 'queue-stage', 'refresh-queue']) {
  $(id).addEventListener(id === 'refresh-queue' ? 'click' : 'change', () => {
    show('deposit-status', '');
    loadQueue();
  });
}

init();
