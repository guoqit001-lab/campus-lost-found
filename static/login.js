(function () {
  'use strict';

  var API_BASE = '';

  var emailInput = document.getElementById('email');
  var codeInput = document.getElementById('code');
  var sendBtn = document.getElementById('send-btn');
  var loginBtn = document.getElementById('login-btn');
  var statusBox = document.getElementById('status');

  var countdown = 0;
  var timer = null;

  function showStatus(text, kind) {
    statusBox.textContent = text;
    statusBox.className = 'status show ' + kind;
  }

  function errorText(data, fallback) {
    if (data && data.error && data.error.message) { return data.error.message; }
    return fallback;
  }

  function nextUrl() {
    var params = new URLSearchParams(window.location.search);
    var next = params.get('next');
    if (next && next.charAt(0) === '/') { return next; }
    return '/';
  }

  function post(url, body) {
    return fetch(API_BASE + url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    }).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
        return { ok: res.ok, status: res.status, data: data };
      });
    });
  }

  function startCountdown() {
    countdown = 60;
    sendBtn.disabled = true;
    sendBtn.textContent = countdown + ' 秒后重发';
    timer = setInterval(function () {
      countdown -= 1;
      if (countdown <= 0) {
        clearInterval(timer);
        sendBtn.disabled = false;
        sendBtn.textContent = '重新发送';
        return;
      }
      sendBtn.textContent = countdown + ' 秒后重发';
    }, 1000);
  }

  function sendCode() {
    var email = emailInput.value.trim();
    if (!email) {
      showStatus('请先填写校园邮箱。', 'error');
      emailInput.focus();
      return;
    }

    sendBtn.disabled = true;

    post('/api/auth/email/request-code', { email: email })
      .then(function (result) {
        if (result.ok) {
          var demoCode = result.data && result.data.demo_code;
          if (demoCode) {
            codeInput.value = demoCode;
            showStatus('演示模式：验证码 ' + demoCode + ' 已自动填入。', 'success');
          } else {
            showStatus('验证码已发送，请查收邮件。', 'success');
          }
          startCountdown();
          codeInput.focus();
        } else if (result.status === 429) {
          sendBtn.disabled = false;
          showStatus('请求太频繁，请稍后再试。', 'error');
        } else {
          sendBtn.disabled = false;
          var msg = errorText(result.data, '');
          if (msg.indexOf('domain') >= 0) {
            showStatus('该邮箱域名不在允许范围内，请使用学校指定的邮箱。', 'error');
          } else if (result.status === 422) {
            showStatus('邮箱格式或域名不被接受，请检查后重试。', 'error');
          } else {
            showStatus(msg || '发送失败，请稍后重试。', 'error');
          }
        }
      })
      .catch(function () {
        sendBtn.disabled = false;
        showStatus('无法连接服务，请确认后端已启动。', 'error');
      });
  }

  function login() {
    var email = emailInput.value.trim();
    var code = codeInput.value.trim();

    if (!email) {
      showStatus('请填写校园邮箱。', 'error');
      return;
    }
    if (!/^\d{4,6}$/.test(code)) {
      showStatus('请填写收到的验证码。', 'error');
      codeInput.focus();
      return;
    }

    loginBtn.disabled = true;
    loginBtn.textContent = '登录中…';

    post('/api/auth/email/verify', { email: email, code: code })
      .then(function (result) {
        if (result.ok) {
          window.location.href = nextUrl();
          return;
        }
        loginBtn.disabled = false;
        loginBtn.textContent = '登录';
        showStatus(errorText(result.data, '验证码无效或已过期。'), 'error');
      })
      .catch(function () {
        loginBtn.disabled = false;
        loginBtn.textContent = '登录';
        showStatus('无法连接服务，请确认后端已启动。', 'error');
      });
  }

  sendBtn.addEventListener('click', sendCode);
  loginBtn.addEventListener('click', login);

  codeInput.addEventListener('keydown', function (event) {
    if (event.key === 'Enter') { login(); }
  });
})();
