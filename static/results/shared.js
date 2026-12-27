export const categories = {
  bottle: '水杯', card: '证件', electronics: '电子产品',
  umbrella: '雨伞', bag: '包', other: '其他'
};

export const custody = {
  held_by_finder: '拾取者保管', pending_deposit: '待交存',
  at_desk: '已交存', returned: '已归还'
};

export const claimStatus = {
  pending_review: '待核验', needs_info: '待补证', approved: '待交付',
  rejected: '已拒绝', withdrawn: '已撤回', completed: '已完成'
};

const dateFormat = new Intl.DateTimeFormat('zh-CN', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Shanghai', hourCycle: 'h23'
});

export const $ = id => document.getElementById(id);
export const label = (labels, key) => Object.hasOwn(labels, key) ? labels[key] : '—';
export const dateText = value => value && Number.isFinite(Date.parse(value)) ? dateFormat.format(new Date(value)) : '时间未知';
export const positiveId = value => /^[1-9]\d*$/.test(String(value)) && Number.isSafeInteger(Number(value)) ? Number(value) : null;

export function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (className) element.className = className;
  return element;
}

export function link(text, href) {
  const element = node('a', text);
  element.href = href;
  return element;
}

export function button(text, click, className = 'secondary') {
  const element = node('button', text, className);
  element.type = 'button';
  element.addEventListener('click', click);
  return element;
}

export function show(id, text) {
  const element = $(id);
  element.textContent = text;
  element.hidden = !text;
  return element;
}

export function signInLink() {
  const next = window.location.pathname + window.location.search;
  return link('前往登录', '/login.html?' + new URLSearchParams({ next }));
}

export async function api(path, { method = 'GET', body, session, signal } = {}) {
  const headers = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (method !== 'GET') {
    if (!session?.csrf_token) throw Object.assign(new Error('请登录后重试。'), { status: 401 });
    headers['X-CSRF-Token'] = session.csrf_token;
  }
  const response = await fetch('/api' + path, {
    method, headers, signal: signal || AbortSignal.timeout(12000),
    credentials: 'same-origin',
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const details = {
      401: '请先登录。', 403: '当前账号无权执行此操作。',
      404: '记录不存在。', 409: '记录状态已变化，请刷新后重试。', 422: '请检查填写内容。'
    };
    const serverMessage = data?.error?.message;
    const message = typeof serverMessage === 'string' && /[\p{Script=Han}]/u.test(serverMessage)
      ? serverMessage : details[response.status] || '操作失败，请稍后重试。';
    throw Object.assign(new Error(message), { status: response.status });
  }
  if (data === null) throw new Error('服务返回的数据无法读取。');
  return data;
}

export function displayError(id, error) {
  const message = error instanceof TypeError || error.name === 'TimeoutError'
    ? '暂时无法连接服务，请稍后重试。' : error.message;
  const target = show(id, message);
  if (error.status === 401) target.append(' ', signInLink());
}

export function localDateTime(iso) {
  if (!iso || !Number.isFinite(Date.parse(iso))) return '';
  return new Date(Date.parse(iso) + 8 * 3600000).toISOString().slice(0, 16);
}

export function apiDateTime(value) {
  return value ? value + (value.length === 16 ? ':00+08:00' : '+08:00') : '';
}

export function safePoint(location) {
  if (!location || !Number.isFinite(location.lng) || !Number.isFinite(location.lat)
      || Math.abs(location.lng) > 180 || Math.abs(location.lat) > 90) return null;
  return [location.lng, location.lat];
}

export function appendFoundAppearance(container, record, { thumbnail = false } = {}) {
  const description = typeof record.description === 'string' ? record.description.trim() : '';
  const photoUrl = record.photo_url;
  const hasPhoto = typeof photoUrl === 'string' && /^\/api\/(?:found-reports|claims)\/[1-9]\d*\/photo$/.test(photoUrl);
  if (thumbnail && !description && !hasPhoto) return;

  const appearance = node('div', null, 'found-appearance');
  if (hasPhoto) {
    const image = node('img', null, thumbnail ? 'found-thumbnail' : 'found-photo');
    image.alt = record.item_name ? record.item_name + '的拾物照片' : '拾物照片';
    image.decoding = 'async';
    if (thumbnail) {
      image.loading = 'lazy';
      image.addEventListener('error', () => image.remove(), { once: true });
      appearance.append(image);
    } else {
      const view = link(null, photoUrl);
      view.className = 'found-photo-link';
      view.target = '_blank';
      view.rel = 'noopener noreferrer';
      view.append(image, node('span', '查看大图'));
      image.addEventListener('error', () => {
        view.replaceWith(node('p', '照片暂时无法显示。', 'hint'));
      }, { once: true });
      appearance.append(view);
    }
    image.src = photoUrl;
  } else if (!thumbnail) {
    appearance.append(node('p', '未上传照片。', 'hint'));
  }
  if (description) {
    appearance.append(node('p', description, thumbnail ? 'preserve-lines found-description-preview' : 'preserve-lines'));
  } else if (!thumbnail) {
    appearance.append(node('p', '未填写公开描述。', 'hint'));
  }
  container.append(appearance);
}

export function appendDesk(container, desk) {
  if (!desk) return;
  const section = node('div', null, 'pickup');
  section.append(node('strong', '领取地点 · ' + (desk.name || '招领处')));
  for (const value of [desk.address, desk.entrance_note, desk.opening_hours]) {
    if (value) section.append(node('p', value));
  }
  container.append(section);
}

export function renderPager(container, data, changePage) {
  container.replaceChildren();
  const size = data.page_size || 20;
  const current = data.page || 1;
  const pages = Math.max(1, Math.ceil((data.total || 0) / size));
  if (pages <= 1) return;
  const prev = button('上一页', () => changePage(current - 1));
  const next = button('下一页', () => changePage(current + 1));
  prev.disabled = current <= 1;
  next.disabled = current >= pages;
  container.append(prev, node('span', current + ' / ' + pages + ' 页'), next);
}
