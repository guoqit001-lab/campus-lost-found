import {
  $, api, appendDesk, appendFoundAppearance, button, claimStatus, custody, dateText, displayError,
  label, link, node, positiveId, renderPager, show
} from '../results/shared.js';

const params = new URLSearchParams(location.search);
const claimId = positiveId(params.get('claim_id'));
const path = '/claims/' + claimId;
let session;
let currentClaim;
let writing = false;
let messagesRequest = 0;

const actions = {
  request_info: ['要求补证', 'reason', '需要补充什么？'],
  submit_info: ['提交补证', 'evidence_text', '补充的认领特征'],
  approve: ['通过核验'],
  reject: ['拒绝认领', 'reason', '拒绝原因'],
  withdraw: ['撤回认领', 'reason', '撤回原因（可选）'],
  revoke_approval: ['撤销批准', 'reason', '撤销原因'],
  confirm_handed_over: ['确认已交出'],
  confirm_received: ['确认已收到'],
  confirm_desk_handover: ['确认已现场交付']
};

const notificationLabels = {
  claim_created: '收到新的认领', claim_request_info: '认领需要补证',
  claim_submit_info: '认领材料已补充', claim_approve: '认领核验通过',
  claim_reject: '认领核验未通过', claim_withdraw: '认领已撤回',
  claim_revoke_approval: '认领批准已撤销', deposit_received: '招领处已确认交存',
  claim_completed: '物品已归还', claim_closed: '物品已通过其他认领归还',
  claim_message: '认领单有新消息', claim_confirm_desk_handover: '招领处已确认现场交付',
  claim_confirm_received: '失主已确认收到', claim_confirm_handed_over: '拾取者已确认交出'
};

const contactKinds = { phone: '手机号', wechat: '微信号' };
const claimUrl = id => '/claims/index.html?claim_id=' + id;

async function loadList({ endpoint, list, pager, status, render, empty }, page = 1) {
  show(status, '正在读取…');
  try {
    const data = await api(endpoint + '?page=' + page);
    $(list).replaceChildren(...data.items.map(render));
    show(status, data.items.length ? '' : empty);
    renderPager($(pager), data, next => loadList({ endpoint, list, pager, status, render, empty }, next));
  } catch (error) {
    displayError(status, error);
  }
}

function renderClaimItem(claim) {
  const item = node('li', null, 'record');
  const id = positiveId(claim.claim_id);
  const name = claim.item_name || '认领 #' + id;
  item.append(id ? link(name, claimUrl(id)) : node('strong', name),
    node('p', label(claimStatus, claim.status) + ' · ' + label(custody, claim.custody_status), 'record-meta'));
  return item;
}

function renderNotification(notification) {
  const item = node('li', null, 'record');
  const event = Object.hasOwn(notificationLabels, notification.event_type) ? notificationLabels[notification.event_type] : '认领或保管状态有更新';
  item.append(node('p', notification.message || event),
    node('time', dateText(notification.created_at || notification.occurred_at), 'record-meta'));
  const id = positiveId(notification.claim_id);
  const reportId = positiveId(notification.report_id);
  if (id) item.append(link('查看认领单', claimUrl(id)));
  else if (reportId) item.append(link('查看我的登记 · 记录 #' + reportId, '/my-reports.html'));
  return item;
}

async function changeClaim(method, endpoint, body) {
  if (writing) return false;
  writing = true;
  show('action-status', '正在处理…');
  try {
    const response = await api(endpoint, { method, body, session });
    const claim = method === 'PATCH' ? response : await api(path);
    if (claimId !== positiveId(claim.claim_id)) throw new Error('接口未返回当前认领单，请刷新后查看。');
    renderClaim(claim);
    show('action-status', '操作已完成。');
    return true;
  } catch (error) {
    displayError('action-status', error);
    if (error.status === 409) {
      try { renderClaim(await api(path)); } catch { /* Keep the conflict message available. */ }
    }
    return false;
  } finally {
    writing = false;
  }
}

function inputField(text, input) {
  const field = node('label', text);
  field.append(input);
  return field;
}

function actionPanel(claim) {
  const panel = node('div', null, 'stack');
  const controls = node('div', null, 'actions');
  panel.append(controls);
  let editor;
  for (const action of new Set(claim.available_actions || [])) {
    if (!Object.hasOwn(actions, action)) continue;
    const [text, field, guidance] = actions[action];
    controls.append(button(text, () => {
      editor?.remove();
      editor = node('form', null, 'record');
      panel.append(editor);
      let input;
      if (field) {
        input = node('textarea');
        input.rows = 3;
        input.maxLength = field === 'reason' ? 1000 : 3000;
        input.required = action !== 'withdraw';
        editor.append(inputField(guidance, input));
      } else {
        editor.append(node('p', text + '？'));
      }
      const confirm = node('button', '确认操作');
      const row = node('div', null, 'actions');
      row.append(confirm, button('取消', () => editor.remove()));
      editor.append(row);
      editor.addEventListener('submit', async event => {
        event.preventDefault();
        const value = input?.value.trim();
        if (input?.required && !value) return;
        confirm.disabled = true;
        await changeClaim('PATCH', path, { action, ...(value && { [field]: value }) });
        confirm.disabled = false;
      });
      (input || confirm).focus();
    }));
  }
  return panel;
}

function contactPanel(claim) {
  const contacts = Array.isArray(claim.shared_contacts) ? claim.shared_contacts : [];
  const canShare = claim.status === 'approved' && claim.custody_status === 'held_by_finder';
  const owned = contacts.filter(contact => contact.user_id === session.user_id);
  if (!canShare && !contacts.length) return null;
  const section = node('section', null, 'pickup');
  section.append(node('h3', '认领单内的联系方式'));
  for (const contact of contacts) {
    if (Object.hasOwn(contactKinds, contact.kind) && contact.value) {
      section.append(node('p', label(contactKinds, contact.kind) + ' · ' + contact.value));
    }
  }
  if (canShare) {
    const form = node('form', null, 'stack');
    const kind = node('select');
    for (const [value, name] of Object.entries(contactKinds)) kind.add(new Option(name, value));
    const value = node('input');
    value.required = true;
    value.maxLength = 200;
    const submit = node('button', '共享我的联系方式');
    form.append(inputField('联系方式类型', kind), inputField('我的联系方式', value), submit);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (!value.value.trim()) return;
      submit.disabled = true;
      await changeClaim('POST', path + '/contact-share', { action: 'share', kind: kind.value, value: value.value.trim() });
      submit.disabled = false;
    });
    section.append(form);
  }
  const kinds = canShare ? owned.map(contact => contact.kind) : [];
  const controls = node('div', null, 'actions');
  for (const kind of new Set(kinds)) {
    if (!Object.hasOwn(contactKinds, kind)) continue;
    controls.append(button('撤回我的' + label(contactKinds, kind), () => {
      changeClaim('POST', path + '/contact-share', { action: 'revoke', kind });
    }));
  }
  section.append(controls);
  return section;
}

function renderClaim(claim) {
  currentClaim = claim;
  const detail = $('claim-detail');
  $('claim-title').textContent = claim.item_name || '认领 #' + claimId;
  detail.replaceChildren(node('p', label(claimStatus, claim.status) + ' · ' + label(custody, claim.custody_status)));
  if (claim.found_item) {
    detail.append(node('h3', '拾物信息'));
    detail.append(node('p', claim.found_item.item_name || '', 'record-meta'));
    if (claim.found_item.description) {
      detail.append(node('p', claim.found_item.description, 'preserve-lines'));
    }
    if (claim.found_item.photo_url) {
      const img = node('img', null, 'found-photo');
      img.src = claim.found_item.photo_url;
      img.alt = claim.found_item.item_name || '拾物照片';
      img.loading = 'lazy';
      img.addEventListener('error', () => {
        img.replaceWith(node('p', '照片加载失败', 'record-meta'));
      });
      detail.append(img);
    }
  }
  if (claim.found_report_id) detail.append(node('p', '拾物记录 #' + claim.found_report_id, 'record-meta'));
  if (claim.found_item) {
    const item = node('section', null, 'stack');
    item.setAttribute('aria-labelledby', 'claim-found-title');
    const heading = node('h3', '拾物信息');
    heading.id = 'claim-found-title';
    item.append(heading);
    if (claim.found_item.item_name) item.append(node('p', claim.found_item.item_name));
    appendFoundAppearance(item, claim.found_item);
    detail.append(item);
  }
  for (const [heading, value] of [['认领材料', claim.evidence_text], ['核验说明', claim.reason]]) {
    if (value) detail.append(node('h3', heading), node('p', value, 'preserve-lines'));
  }
  const directHandoverPending = claim.status === 'approved' && claim.custody_status === 'held_by_finder';
  const directHandoverCompleted = claim.status === 'completed' && claim.handover?.handed_over && claim.handover.received;
  if (claim.handover && !claim.pickup_desk && (directHandoverPending || directHandoverCompleted)) {
    detail.append(node('p', (claim.handover.handed_over ? '拾取者已确认交出' : '拾取者待确认交出')
      + ' · ' + (claim.handover.received ? '失主已确认收到' : '失主待确认收到'), 'record-meta'));
  }
  appendDesk(detail, claim.pickup_desk);
  if (!claim.pickup_desk && claim.custody_status === 'pending_deposit') {
    const reportId = positiveId(claim.found_report_id);
    if (reportId) api('/found-reports/' + reportId).then(record => {
      if (currentClaim === claim && record.deposit_desk) {
        detail.append(node('p', '待交存至 · ' + (record.deposit_desk.name || '招领处') + '（尚未接收）', 'record-meta'));
      }
    }).catch(() => { /* 读不到公开详情时保持原有展示。 */ });
  }
  if (!claim.pickup_desk && claim.custody_status === 'at_desk') {
    const reportId = positiveId(claim.found_report_id);
    if (reportId) api('/found-reports/' + reportId).then(record => {
      if (currentClaim === claim) appendDesk(detail, record.pickup_desk);
    }).catch(() => { /* Claim actions remain available if the public detail cannot be read. */ });
  }
  $('message-form').hidden = !$('message-form').dataset.allowed || ['completed', 'rejected', 'withdrawn'].includes(claim.status);
  detail.append(actionPanel(claim));
  const contacts = contactPanel(claim);
  if (contacts) detail.append(contacts);
}

async function loadMessages(page = 1) {
  const request = ++messagesRequest;
  show('message-status', '正在读取…');
  try {
    const data = await api(path + '/messages?page=' + page);
    if (request !== messagesRequest) return;
    const messages = data.items.map(message => {
      const item = node('li', null, 'record');
      const mine = message.sender_id === session.user_id;
      item.append(node('p', (mine ? '我' : '对方') + ' · ' + dateText(message.created_at), 'record-meta'),
        node('p', message.text, 'preserve-lines'));
      return item;
    });
    $('messages').replaceChildren(...messages);
    $('message-form').dataset.allowed = 'true';
    $('message-form').hidden = ['completed', 'rejected', 'withdrawn'].includes(currentClaim.status);
    show('message-status', messages.length ? '' : '暂无消息。');
    renderPager($('message-pages'), data, loadMessages);
  } catch (error) {
    if (request !== messagesRequest) return;
    if ([401, 403, 404].includes(error.status)) {
      $('messages').replaceChildren();
      $('message-pages').replaceChildren();
      $('message-form').hidden = true;
      delete $('message-form').dataset.allowed;
    }
    displayError('message-status', error);
  }
}

$('refresh-messages').addEventListener('click', () => loadMessages());
$('message-form').addEventListener('submit', async event => {
  event.preventDefault();
  const input = $('message-text');
  const text = input.value.trim();
  const submit = event.currentTarget.querySelector('button');
  if (!currentClaim || !text || submit.disabled) return;
  submit.disabled = true;
  try {
    await api(path + '/messages', { method: 'POST', body: { text }, session });
    input.value = '';
    await loadMessages();
  } catch (error) {
    displayError('message-status', error);
  } finally {
    submit.disabled = false;
  }
});

async function init() {
  try {
    session = await api('/me');
    $('desk-return').hidden = !session.roles?.includes('desk_staff');
    if (params.has('claim_id') && !claimId) {
      show('page-status', '认领编号无效。').append(' ', link('查看我的认领', '/claims/index.html'));
      return;
    }
    if (claimId) {
      const claim = await api(path);
      if (claimId !== positiveId(claim.claim_id)) throw new Error('无法读取认领单。');
      $('page-title').textContent = '认领单 #' + claimId;
      renderClaim(claim);
      $('claim-view').hidden = false;
      loadMessages();
    } else {
      $('claim-list-view').hidden = false;
      loadList({ endpoint: '/me/claims', list: 'claim-list', status: 'list-status', pager: 'claim-pages',
        render: renderClaimItem, empty: '暂无认领单。' });
      loadList({ endpoint: '/me/notifications', list: 'notifications-list', status: 'notifications-status',
        pager: 'notifications-pages', render: renderNotification, empty: '暂无通知。' });
    }
    show('page-status', '');
  } catch (error) {
    displayError('page-status', error);
  }
}

init();
