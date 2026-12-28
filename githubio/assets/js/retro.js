/* 茉莉小屋 · 一点点 90 年代的小把戏（无依赖） */
(function () {
  'use strict';

  /* ---------- 访客计数器：存在浏览器本地，数字每次 +1 ---------- */
  var counter = document.getElementById('visitor-counter');
  if (counter) {
    var key = 'jasmine_visits';
    var n = 1028;
    try {
      var saved = parseInt(localStorage.getItem(key), 10);
      n = isNaN(saved) ? n : saved + 1;
      localStorage.setItem(key, String(n));
    } catch (e) {
      /* 隐私模式下 localStorage 不可用，就用默认数字 */
    }
    var digits = String(n).padStart(6, '0').split('');
    counter.innerHTML = digits
      .map(function (d) {
        return '<span>' + d + '</span>';
      })
      .join('');
  }

  /* ---------- 侧边栏的小时钟 ---------- */
  var clock = document.getElementById('clock');
  if (clock) {
    var tick = function () {
      var d = new Date();
      var p = function (x) {
        return String(x).padStart(2, '0');
      };
      clock.textContent = p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
    };
    tick();
    setInterval(tick, 1000);
  }

  /* ---------- 鼠标经过时掉几片茉莉花瓣 ---------- */
  var reduce =
    window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var fine = window.matchMedia && window.matchMedia('(pointer: fine)').matches;
  if (reduce || !fine) return;

  var petals = ['✿', '❀', '✾', '·'];
  var colors = ['#eb507e', '#f7a8c0', '#d94c7a', '#c9a24b'];
  var last = 0;

  document.addEventListener('mousemove', function (e) {
    var now = Date.now();
    if (now - last < 75) return;
    last = now;

    var s = document.createElement('span');
    s.className = 'petal-trail';
    s.textContent = petals[Math.floor(Math.random() * petals.length)];
    s.style.left = e.clientX + 'px';
    s.style.top = e.clientY + 'px';
    s.style.color = colors[Math.floor(Math.random() * colors.length)];
    s.style.fontSize = 12 + Math.random() * 10 + 'px';
    s.style.setProperty('--dx', Math.random() * 44 - 22 + 'px');
    s.style.setProperty('--rot', Math.random() * 120 - 60 + 'deg');
    document.body.appendChild(s);

    setTimeout(function () {
      s.remove();
    }, 900);
  });
})();
