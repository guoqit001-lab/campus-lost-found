(function () {
  'use strict';

  var API_REPORTS = 'api/reports';
  var API_PLACES = 'api/places';
  var PLACES_URL = 'data/places.json';

  var form = document.getElementById('report-form');
  var typeInput = document.getElementById('type');
  var placeSelect = document.getElementById('place_id');
  var timeInput = document.getElementById('occurred_at');
  var descInput = document.getElementById('description');
  var statusBox = document.getElementById('status');
  var submitBtn = document.getElementById('submit-btn');
  var tabs = document.querySelectorAll('.tab');

  var currentType = 'lost';

  function pad2(value) {
    return value < 10 ? '0' + value : String(value);
  }

  function beijingNowValue() {
    var now = new Date();
    var utcMs = now.getTime() + now.getTimezoneOffset() * 60000;
    var bj = new Date(utcMs + 8 * 3600000);
    return bj.getUTCFullYear() + '-' +
      pad2(bj.getUTCMonth() + 1) + '-' +
      pad2(bj.getUTCDate()) + 'T' +
      pad2(bj.getUTCHours()) + ':' +
      pad2(bj.getUTCMinutes());
  }

  function toBeijingISO(value) {
    if (!value) {
      return '';
    }
    if (value.length === 16) {
      return value + ':00+08:00';
    }
    if (value.length === 19) {
      return value + '+08:00';
    }
    return value;
  }

  function showStatus(text, kind) {
    statusBox.textContent = text;
    statusBox.className = 'status show ' + kind;
  }

  function hideStatus() {
    statusBox.textContent = '';
    statusBox.className = 'status';
  }

  function setType(type) {
    currentType = type;
    typeInput.value = type;

    for (var i = 0; i < tabs.length; i++) {
      var tab = tabs[i];
      var active = tab.getAttribute('data-type') === type;
      tab.className = active ? 'tab is-active' : 'tab';
      tab.setAttribute('aria-selected', active ? 'true' : 'false');
    }

    submitBtn.textContent = type === 'lost' ? '提交遗失登记' : '提交拾物登记';
  }

  function fillPlaces(places) {
    placeSelect.innerHTML = '';

    var first = document.createElement('option');
    first.value = '';
    first.textContent = '请选择地点';
    placeSelect.appendChild(first);

    for (var i = 0; i < places.length; i++) {
      if (places[i].active === false) {
        continue;
      }
      var option = document.createElement('option');
      option.value = places[i].id;
      option.textContent = places[i].name;
      placeSelect.appendChild(option);
    }
  }

  function showPlaceError() {
    placeSelect.innerHTML = '';
    var failed = document.createElement('option');
    failed.value = '';
    failed.textContent = '地点加载失败，请刷新页面';
    placeSelect.appendChild(failed);
  }

  function loadPlaces() {
    // 优先走接口；后端没起来时回退到静态文件，方便单独调页面
    fetch(API_PLACES)
      .then(function (response) {
        if (!response.ok) {
          throw new Error('HTTP ' + response.status);
        }
        return response.json();
      })
      .then(fillPlaces)
      .catch(function () {
        fetch(PLACES_URL)
          .then(function (response) {
            if (!response.ok) {
              throw new Error('HTTP ' + response.status);
            }
            return response.json();
          })
          .then(fillPlaces)
          .catch(showPlaceError);
      });
  }

  function selectedCategory() {
    var checked = form.querySelector('input[name="category"]:checked');
    return checked ? checked.value : '';
  }

  function validate() {
    if (!selectedCategory()) {
      showStatus('请选择物品类别。', 'error');
      return false;
    }
    if (!timeInput.value) {
      showStatus('请填写时间。', 'error');
      timeInput.focus();
      return false;
    }
    if (!placeSelect.value) {
      showStatus('请选择地点。', 'error');
      placeSelect.focus();
      return false;
    }
    return true;
  }

  function setBusy(busy) {
    submitBtn.disabled = busy;
    if (busy) {
      submitBtn.textContent = '提交中…';
    } else {
      submitBtn.textContent = currentType === 'lost' ? '提交遗失登记' : '提交拾物登记';
    }
  }

  function handleSuccess(reportId) {
    if (currentType === 'lost') {
      window.location.href = '/results.html?lost_id=' + reportId;
      return;
    }

    showStatus('拾物登记成功，编号 ' + reportId + '，感谢你。', 'success');
    form.reset();
    setType('found');
    timeInput.value = beijingNowValue();
  }

  function submitReport(payload) {
    setBusy(true);

    fetch(API_REPORTS, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    })
      .then(function (response) {
        return response.text().then(function (text) {
          var data = null;
          try {
            data = text ? JSON.parse(text) : null;
          } catch (error) {
            data = null;
          }
          return { ok: response.ok, status: response.status, data: data };
        });
      })
      .then(function (result) {
        if (result.ok && result.data && result.data.report_id) {
          handleSuccess(result.data.report_id);
        } else if (result.status === 422) {
          showStatus('提交失败：请检查类别、时间和地点是否填写正确。', 'error');
        } else if (result.status >= 500) {
          showStatus('服务暂时不可用（HTTP ' + result.status + '），请稍后重试。', 'error');
        } else {
          showStatus('提交失败（HTTP ' + result.status + '），请稍后重试。', 'error');
        }
      })
      .catch(function () {
        showStatus('无法连接服务，请确认后端已启动后重试。', 'error');
      })
      .then(function () {
        setBusy(false);
      });
  }

  form.addEventListener('submit', function (event) {
    event.preventDefault();
    hideStatus();

    if (!validate()) {
      return;
    }

    submitReport({
      type: currentType,
      category: selectedCategory(),
      occurred_at: toBeijingISO(timeInput.value),
      place_id: placeSelect.value,
      description: descInput.value.trim()
    });
  });

  for (var i = 0; i < tabs.length; i++) {
    tabs[i].addEventListener('click', function () {
      hideStatus();
      setType(this.getAttribute('data-type'));
    });
  }

  setType('lost');
  timeInput.value = beijingNowValue();
  loadPlaces();
})();
