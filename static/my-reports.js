(function () {
  'use strict';

  // 后端不在本机时填这里，例如 'http://223.4.248.132:8000'；留空表示同源
  var API_BASE = '';

  var listBox = document.getElementById('list');
  var summary = document.getElementById('summary');
  var CSRF = '';
  var withdrawnIds = {};

  var CATEGORY_NAME = {
    bottle: '水杯', card: '证件', electronics: '电子产品',
    umbrella: '雨伞', bag: '包', other: '其他'
  };

  var REPORT_STATUS = {
    active: '进行中', withdrawn: '已撤回', closed: '已找回'
  };

  var CUSTODY_STATUS = {
    held_by_finder: '拾取者保管',
    pending_deposit: '待交存',
    at_desk: '已交存',
    returned: '已归还'
  };

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (text) { node.textContent = text; }
    return node;
  }

  function fmtTime(value) {
    if (!value) { return '时间未知'; }
    var d = new Date(value);
    if (isNaN(d.getTime())) { return value; }
    var pad = function (n) { return n < 10 ? '0' + n : String(n); };
    return (d.getMonth() + 1) + '-' + pad(d.getDate()) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes());
  }

  function placeText(item) {
    // 遗失记录返回 location，拾物记录返回 public_location（已做公开投影）
    var loc = item.location || item.public_location;
    if (!loc) { return '地点未知'; }
    if (loc.location_precision === 'unknown') { return '地点未知'; }
    if (loc.location_precision === 'text') { return loc.location_note || loc.name || '文字地点'; }
    return loc.name || loc.label || '未命名地点';
  }

  function errorText(data, fallback) {
    if (data && data.error && data.error.message) { return data.error.message; }
    return fallback;
  }

  // 遗失记录直接带编号进候选页；拾物记录进通用搜索页
  function searchUrl(item) {
    if (item.type === 'lost') {
      return '/results.html?lost_id=' + item.report_id;
    }
    return '/results.html';
  }

  function request(method, url, body) {
    var options = { method: method, headers: {} };
    if (body) {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(body);
    }
    if (method !== 'GET') {
      options.headers['X-CSRF-Token'] = CSRF;
    }
    return fetch(API_BASE + url, options).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
        if (!res.ok) {
          var err = new Error('HTTP ' + res.status);
          err.status = res.status;
          err.data = data;
          throw err;
        }
        return data;
      });
    });
  }

  function goLogin() {
    window.location.href = '/login.html?next=' + encodeURIComponent('/my-reports.html');
  }

  function uploadPhoto(reportId, file) {
    var fd = new FormData();
    fd.append('file', file);
    return fetch(API_BASE + '/api/reports/' + reportId + '/photo', {
      method: 'PUT',
      headers: { 'X-CSRF-Token': CSRF },
      body: fd
    }).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
        if (!res.ok) {
          var err = new Error('HTTP ' + res.status);
          err.status = res.status;
          err.data = data;
          throw err;
        }
        return data;
      });
    });
  }

  function photoErrorText(status) {
    if (status === 413) { return '照片太大，超过 5MB。'; }
    if (status === 415) { return '不支持该图片格式，请用 JPG/PNG/WebP。'; }
    if (status === 409) { return '记录已交存或已归还，不能再改照片。'; }
    return '照片操作失败，请稍后重试。';
  }

  function renderEmpty(text) {
    listBox.innerHTML = '';
    listBox.appendChild(el('div', 'empty', text));
  }

  function actionButton(label, handler, ghost) {
    var btn = el('button', ghost ? 'btn ghost' : 'btn', label);
    btn.addEventListener('click', handler);
    return btn;
  }

  function renderList(items) {
    listBox.innerHTML = '';

    if (!items || items.length === 0) {
      renderEmpty('还没有登记记录。去登记页发一条试试。');
      summary.textContent = '共 0 条';
      return;
    }

    summary.textContent = '共 ' + items.length + ' 条';

    items.forEach(function (item) {
      var card = el('div', 'report-card');

      var head = el('div', 'report-head');
      var titleLink = document.createElement('a');
      titleLink.className = 'report-link';
      titleLink.href = searchUrl(item);
      titleLink.textContent = item.item_name || CATEGORY_NAME[item.category] || '未命名物品';
      head.appendChild(titleLink);
      head.appendChild(el('span', 'badge ' + item.type, item.type === 'lost' ? '遗失' : '拾物'));
      card.appendChild(head);

      card.appendChild(el('p', 'meta', [
        CATEGORY_NAME[item.category] || item.category || '',
        fmtTime(item.occurred_at || item.noticed_missing_at || item.last_seen_at),
        placeText(item)
      ].filter(Boolean).join(' · ')));

      var closed = item.report_status === 'closed';
      var withdrawn = withdrawnIds[item.report_id] || item.report_status === 'withdrawn';
      var deskName = item.desk && item.desk.name ? item.desk.name : '';
      var stateText = item.type === 'found'
        ? (item.custody_status === 'pending_deposit' && deskName
            ? '待交存至 ' + deskName
            : (item.custody_status === 'at_desk' && deskName
                ? '已交存 · ' + deskName
                : (CUSTODY_STATUS[item.custody_status] || item.custody_status || '拾取者保管')))
        : (closed ? '已找回' : (withdrawn ? '已撤回' : '进行中'));
      card.appendChild(el('p', 'meta', '状态：' + stateText));

      if (item.type === 'found' && item.photo_url) {
        var photo = document.createElement('img');
        photo.className = 'report-photo';
        photo.src = item.photo_url + '?t=' + Date.now();
        photo.alt = item.item_name || '物品照片';
        card.appendChild(photo);
      }

      var actions = el('div', 'report-actions');

      // 点词条或按钮跳到拾物搜索页：遗失带记录编号看候选，拾物进通用搜索
      actions.appendChild(actionButton(item.type === 'lost' ? '查看候选' : '去搜拾物', function () {
        window.location.href = searchUrl(item);
      }));

      var photoEditable = item.type === 'found' && item.report_status === 'active'
        && item.custody_status !== 'at_desk' && item.custody_status !== 'returned' && !withdrawn;
      if (photoEditable) {
        actions.appendChild(actionButton(item.photo_url ? '替换照片' : '上传照片', function () {
          var input = document.createElement('input');
          input.type = 'file';
          input.accept = 'image/jpeg,image/png,image/webp';
          input.addEventListener('change', function () {
            var file = input.files && input.files[0];
            if (!file) { return; }
            uploadPhoto(item.report_id, file).then(load).catch(function (err) {
              if (err.status === 401) { goLogin(); return; }
              window.alert(photoErrorText(err.status));
            });
          });
          input.click();
        }));
        if (item.photo_url) {
          actions.appendChild(actionButton('移除照片', function () {
            request('DELETE', '/api/reports/' + item.report_id + '/photo').then(load).catch(function (err) {
              if (err.status === 401) { goLogin(); return; }
              window.alert(photoErrorText(err.status));
            });
          }, true));
        }
      }

      if (item.type === 'lost' && item.report_status === 'active') {
        actions.appendChild(actionButton('已找回', function () {
          patchReport(item.report_id, 'closed');
        }));
      }

      var canWithdraw = !closed && !withdrawn && item.custody_status !== 'at_desk'
        && (item.type === 'lost' || item.custody_status === 'held_by_finder');
      if (canWithdraw) {
        actions.appendChild(actionButton('撤回', function () {
          patchReport(item.report_id, 'withdrawn');
        }, true));
      }

      if (item.type === 'found' && item.custody_status === 'held_by_finder' && !withdrawn) {
        actions.appendChild(actionButton('交到招领处', function () {
          openDeskPicker(card, item.report_id);
        }));
      }

      if (item.type === 'found' && item.custody_status === 'pending_deposit') {
        actions.appendChild(actionButton('撤销交存', function () {
          cancelDeposit(item.report_id);
        }, true));
      }

      card.appendChild(actions);
      listBox.appendChild(card);
    });
  }

  function statusMessage(status) {
    if (status === 409) { return '记录状态已变化，请刷新后重试。'; }
    if (status === 403) { return '没有权限执行这个操作。'; }
    if (status === 404) { return '记录不存在。'; }
    if (status === 422) { return '当前状态不允许这个操作。'; }
    return '操作失败，请稍后重试。';
  }

  function patchReport(id, status) {
    var label = status === 'closed' ? '已找回' : '撤回';
    if (!window.confirm('确认标记为「' + label + '」？')) { return; }

    request('PATCH', '/api/reports/' + id, { report_status: status })
      .then(function () {
        if (status === 'withdrawn') {
          withdrawnIds[id] = true;
        }
        load();
      })
      .catch(function (err) {
        if (err.status === 401) { goLogin(); return; }
        if (err.status === 422 && status === 'closed') {
          window.alert('后端暂未支持「已找回」，需要 B 应用补丁；可先用「撤回」。');
          return;
        }
        if (err.status === 409) {
          window.alert(errorText(err.data, statusMessage(err.status)));
          load();
          return;
        }
        window.alert(errorText(err.data, statusMessage(err.status)));
      });
  }

  function cancelDeposit(id) {
    if (!window.confirm('确认撤销交存申请？物品会回到「拾取者保管」。')) { return; }

    request('POST', '/api/reports/' + id + '/cancel-deposit', {})
      .then(load)
      .catch(function (err) {
        if (err.status === 401) { goLogin(); return; }
        window.alert(errorText(err.data, '撤销失败，请稍后重试。'));
      });
  }

  function openDeskPicker(card, reportId) {
    var old = card.querySelector('.desk-pick');
    if (old) { old.parentNode.removeChild(old); }

    var box = el('div', 'desk-pick');
    var input = document.createElement('input');
    input.type = 'text';
    input.maxLength = 40;
    input.placeholder = '填写值班处名称，如：东门保卫处';
    box.appendChild(input);

    var ok = actionButton('确认交存', function () {
      var name = input.value.trim();
      if (!name) { input.focus(); return; }
      ok.disabled = true;
      request('POST', '/api/reports/' + reportId + '/deposit-request', { desk_name: name })
        .then(load)
        .catch(function (err) {
          ok.disabled = false;
          if (err.status === 401) { goLogin(); return; }
          window.alert(errorText(err.data, '提交失败，请稍后重试。'));
        });
    });

    var cancel = actionButton('取消', function () {
      box.parentNode.removeChild(box);
    }, true);

    box.appendChild(ok);
    box.appendChild(cancel);
    card.appendChild(box);
    input.focus();
  }
  function load() {
    request('GET', '/api/me')
      .then(function (data) {
        CSRF = data.csrf_token || '';
        return request('GET', '/api/me/reports');
      })
      .then(function (data) {
        renderList((data && data.items) || []);
      })
      .catch(function (err) {
        if (err.status === 401) { goLogin(); return; }
        renderEmpty('加载失败，请稍后重试。');
        summary.textContent = '加载失败';
      });
  }

  load();
})();
