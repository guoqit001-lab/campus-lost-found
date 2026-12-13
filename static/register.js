(function () {
  'use strict';

  // 后端不在本机时填这里，例如 'http://223.4.248.132:8000'；留空表示同源
  var API_BASE = '';

  var CSRF = '';
  var currentUser = null;
  var campusCenter = [114.3602, 30.5275];
  var campusZoom = 17;

  var form = document.getElementById('report-form');
  var typeInput = document.getElementById('type');
  var itemName = document.getElementById('item_name');
  var descInput = document.getElementById('description');
  var lastSeen = document.getElementById('last_seen_at');
  var noticedMissing = document.getElementById('noticed_missing_at');
  var occurredAt = document.getElementById('occurred_at');
  var locationName = document.getElementById('location_name');
  var locationNote = document.getElementById('location_note');
  var statusBox = document.getElementById('status');
  var submitBtn = document.getElementById('submit-btn');
  var tabs = document.querySelectorAll('.tab');
  var modes = document.querySelectorAll('.mode');
  var mapMask = document.getElementById('map-mask');
  var mapHint = document.getElementById('map-hint');
  var mapField = document.getElementById('map-field');
  var radiusField = document.getElementById('radius-field');
  var nameField = document.getElementById('name-field');
  var textField = document.getElementById('text-field');
  var unknownHint = document.getElementById('unknown-hint');
  var timeLost = document.getElementById('time-lost');
  var timeFound = document.getElementById('time-found');

  var currentType = 'lost';
  var currentMode = 'point';
  var coords = null;           // {lng, lat}
  var map = null;
  var marker = null;
  var circle = null;
  var mapReady = false;

  /* ---------- 工具 ---------- */

  function pad2(n) {
    return n < 10 ? '0' + n : String(n);
  }

  function toBeijingISO(value) {
    if (!value) { return ''; }
    if (value.length === 16) { return value + ':00+08:00'; }
    if (value.length === 19) { return value + '+08:00'; }
    return value;
  }

  function beijingNowValue() {
    var now = new Date();
    var utcMs = now.getTime() + now.getTimezoneOffset() * 60000;
    var bj = new Date(utcMs + 8 * 3600000);
    return bj.getUTCFullYear() + '-' + pad2(bj.getUTCMonth() + 1) + '-' +
      pad2(bj.getUTCDate()) + 'T' + pad2(bj.getUTCHours()) + ':' + pad2(bj.getUTCMinutes());
  }

  function showStatus(text, kind) {
    statusBox.textContent = text;
    statusBox.className = 'status show ' + kind;
  }

  function errorText(data, fallback) {
    if (data && data.error && data.error.message) { return data.error.message; }
    return fallback;
  }

  function statusMessage(status) {
    if (status === 422) { return '请检查必填项：物品名称、类别、时间和地点。'; }
    if (status === 403) { return '没有权限执行这个操作，请确认登录状态。'; }
    if (status === 409) { return '记录状态已变化，请刷新后重试。'; }
    if (status === 404) { return '记录不存在。'; }
    if (status >= 500) { return '服务暂时不可用，请稍后重试。'; }
    return '提交失败（HTTP ' + status + '），请稍后重试。';
  }

  function bootAuth() {
    fetch(API_BASE + '/api/me')
      .then(function (res) {
        if (!res.ok) { throw new Error('unauthorized'); }
        return res.json();
      })
      .then(function (data) {
        currentUser = data;
        CSRF = data.csrf_token || '';
        var link = document.getElementById('auth-link');
        if (link) { link.textContent = '我的账号'; }
      })
      .catch(function () {
        var banner = document.getElementById('auth-banner');
        if (banner) { banner.className = 'banner'; }
      });
  }

  function hideStatus() {
    statusBox.textContent = '';
    statusBox.className = 'status';
  }

  function selectedCategory() {
    var checked = form.querySelector('input[name="category"]:checked');
    return checked ? checked.value : '';
  }

  function selectedRadius() {
    var checked = form.querySelector('input[name="radius"]:checked');
    return checked ? parseInt(checked.value, 10) : 150;
  }

  /* ---------- 类型与模式 ---------- */

  function setType(type) {
    currentType = type;
    typeInput.value = type;

    for (var i = 0; i < tabs.length; i++) {
      var active = tabs[i].getAttribute('data-type') === type;
      tabs[i].className = active ? 'tab is-active' : 'tab';
    }

    timeLost.className = type === 'lost' ? '' : 'hidden';
    timeFound.className = type === 'found' ? '' : 'hidden';
    document.getElementById('mode-unknown').style.display = type === 'lost' ? '' : 'none';

    if (type === 'found' && currentMode === 'unknown') {
      setMode('point');
    }

    submitBtn.textContent = type === 'lost' ? '提交遗失登记' : '提交拾物登记';
  }

  function setMode(mode) {
    currentMode = mode;

    for (var i = 0; i < modes.length; i++) {
      var active = modes[i].getAttribute('data-mode') === mode;
      modes[i].className = active ? 'mode is-active' : 'mode';
    }

    var needsMap = (mode === 'point' || mode === 'area');

    mapField.className = needsMap ? 'field' : 'field hidden';
    radiusField.className = mode === 'area' ? 'field' : 'field hidden';
    nameField.className = (mode === 'point' || mode === 'area') ? 'field' : 'field hidden';
    textField.className = mode === 'text' ? 'field' : 'field hidden';
    unknownHint.className = mode === 'unknown' ? 'hint' : 'hint hidden';

    if (needsMap && !mapReady) {
      showStatus('地图还没加载好。可以先用「只记得文字」登记，或者稍后再试。', 'warn');
    } else {
      hideStatus();
    }
  }

  /* ---------- 地图 ---------- */

  function loadAmap(key) {
    return new Promise(function (resolve, reject) {
      window.__onAMapReady = function () {
        resolve();
      };
      var script = document.createElement('script');
      script.src = 'https://webapi.amap.com/maps?v=2.0&key=' + encodeURIComponent(key) + '&callback=__onAMapReady';
      script.onerror = function () { reject(new Error('sdk load failed')); };
      document.head.appendChild(script);
      setTimeout(function () { reject(new Error('sdk timeout')); }, 10000);
    });
  }

  function drawOverlay() {
    if (!map || !coords) { return; }

    var position = [coords.lng, coords.lat];

    if (!marker) {
      marker = new AMap.Marker({ position: position });
      map.add(marker);
    } else {
      marker.setPosition(position);
    }

    if (currentMode === 'area') {
      var radius = selectedRadius();
      if (!circle) {
        circle = new AMap.Circle({
          center: position,
          radius: radius,
          strokeColor: '#1a6fe0',
          strokeWeight: 2,
          fillColor: '#1a6fe0',
          fillOpacity: 0.12
        });
        map.add(circle);
      } else {
        circle.setCenter(position);
        circle.setRadius(radius);
      }
    } else if (circle) {
      circle.setMap(null);
      circle = null;
    }
  }

  function initMap() {
    mapReady = true;
    mapMask.style.display = 'none';
    map = new AMap.Map('map', {
      zoom: campusZoom,
      center: campusCenter,
      resizeEnable: true
    });

    map.on('click', function (e) {
      coords = {
        lng: Number(e.lnglat.getLng().toFixed(6)),
        lat: Number(e.lnglat.getLat().toFixed(6))
      };
      drawOverlay();
      mapHint.textContent = '已选点：' + coords.lng + ', ' + coords.lat + '（可以再点一次调整）';
    });
  }

  function noMapMode(reason) {
    mapReady = false;
    mapMask.textContent = '地图不可用，已切换为文字方式';
    mapMask.style.display = 'flex';
    setMode('text');
    showStatus('地图加载失败，已切到「只记得文字」，照常可以登记。', 'warn');
  }

  function loadCampus() {
    return fetch('data/campus.json')
      .then(function (res) { return res.ok ? res.json() : null; })
      .then(function (campus) {
        if (campus && campus.center && campus.center.length === 2) {
          campusCenter = campus.center;
          campusZoom = campus.zoom || 17;
        }
      })
      .catch(function () {});
  }

  function bootMap() {
    loadCampus().then(function () {
      fetch(API_BASE + '/api/map-config')
      .then(function (res) {
        if (!res.ok) { throw new Error('HTTP ' + res.status); }
        return res.json();
      })
      .then(function (cfg) {
        if (!cfg || !cfg.key) { throw new Error('no key'); }
        window._AMapSecurityConfig = {
          serviceHost: location.origin + (cfg.service_host || '/_AMapService')
        };
        return loadAmap(cfg.key);
      })
        .then(initMap)
        .catch(noMapMode);
    });
  }

  /* ---------- 提交 ---------- */

  function buildLocation() {
    if (currentMode === 'unknown') {
      return { location_precision: 'unknown' };
    }
    if (currentMode === 'text') {
      return {
        location_precision: 'text',
        location_note: locationNote.value.trim()
      };
    }
    var loc = {
      name: locationName.value.trim(),
      lng: coords.lng,
      lat: coords.lat,
      location_precision: currentMode
    };
    if (currentMode === 'area') {
      loc.radius_m = selectedRadius();
    }
    return loc;
  }

  function validate() {
    if (!itemName.value.trim()) {
      showStatus('请填写物品名称。', 'error');
      itemName.focus();
      return false;
    }
    if (!selectedCategory()) {
      showStatus('请选择物品类别。', 'error');
      return false;
    }
    if (currentType === 'found' && !occurredAt.value) {
      showStatus('拾物登记需要填写拾到时间。', 'error');
      occurredAt.focus();
      return false;
    }
    if (currentMode === 'point' || currentMode === 'area') {
      if (!coords) {
        showStatus('请在地图上点一下，标出位置。', 'error');
        return false;
      }
    }
    if (currentMode === 'text' && !locationNote.value.trim()) {
      showStatus('请用文字描述一下地点。', 'error');
      locationNote.focus();
      return false;
    }
    return true;
  }

  function buildPayload() {
    var payload = {
      type: currentType,
      item_name: itemName.value.trim(),
      category: selectedCategory(),
      description: descInput.value.trim(),
      location: buildLocation()
    };

    if (currentType === 'lost') {
      var seen = toBeijingISO(lastSeen.value);
      var missed = toBeijingISO(noticedMissing.value);
      if (seen) { payload.last_seen_at = seen; }
      if (missed) { payload.noticed_missing_at = missed; }
    } else {
      payload.occurred_at = toBeijingISO(occurredAt.value);
    }

    return payload;
  }

  function setBusy(busy) {
    submitBtn.disabled = busy;
    submitBtn.textContent = busy ? '提交中…' : (currentType === 'lost' ? '提交遗失登记' : '提交拾物登记');
  }

  function handleSuccess(reportId) {
    if (currentType === 'lost') {
      window.location.href = '/results.html?lost_id=' + reportId;
      return;
    }

    var savedName = itemName.value.trim();
    form.reset();
    coords = null;
    if (marker) { marker.setMap(null); marker = null; }
    if (circle) { circle.setMap(null); circle = null; }
    setType('found');
    showStatus('提交成功：' + (savedName || '拾物记录') + '（编号 ' + reportId + '）。可在「我的登记」里查看或交到招领处。', 'success');
  }

  function submitReport(payload) {
    setBusy(true);
    fetch(API_BASE + '/api/reports', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRF-Token': CSRF
      },
      body: JSON.stringify(payload)
    })
      .then(function (res) {
        return res.text().then(function (text) {
          var data = null;
          try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
          return { ok: res.ok, status: res.status, data: data };
        });
      })
      .then(function (result) {
        if (result.ok && result.data && result.data.report_id) {
          handleSuccess(result.data.report_id);
        } else if (result.status === 401) {
          window.location.href = '/login.html?next=' + encodeURIComponent(location.pathname);
        } else {
          showStatus(errorText(result.data, statusMessage(result.status)), 'error');
        }
      })
      .catch(function () {
        showStatus('无法连接服务，请确认后端已启动。', 'error');
      })
      .then(function () { setBusy(false); });
  }

  /* ---------- 事件 ---------- */

  form.addEventListener('submit', function (event) {
    event.preventDefault();
    hideStatus();
    if (!validate()) { return; }
    submitReport(buildPayload());
  });

  for (var i = 0; i < tabs.length; i++) {
    tabs[i].addEventListener('click', function () {
      hideStatus();
      setType(this.getAttribute('data-type'));
    });
  }

  for (var j = 0; j < modes.length; j++) {
    modes[j].addEventListener('click', function () {
      setMode(this.getAttribute('data-mode'));
    });
  }

  var radiusInputs = document.querySelectorAll('input[name="radius"]');
  for (var k = 0; k < radiusInputs.length; k++) {
    radiusInputs[k].addEventListener('change', drawOverlay);
  }

  /* ---------- 启动 ---------- */

  setType('lost');
  setMode('point');
  if (occurredAt) { occurredAt.value = beijingNowValue(); }
  bootAuth();
  bootMap();
})();
