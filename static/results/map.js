import { $, api, button, safePoint, show } from './shared.js';

async function loadSdk() {
  const { key, service_host: path } = await api('/map-config');
  if (typeof key !== 'string' || !key.trim() || typeof path !== 'string') throw new Error('地图配置不可用');
  const proxy = new URL(path, location.origin);
  if (proxy.origin !== location.origin || proxy.username || proxy.password
      || proxy.search || proxy.hash || proxy.pathname.replace(/\/$/, '') !== '/_AMapService') {
    throw new Error('地图代理配置不可用');
  }
  window._AMapSecurityConfig = { serviceHost: proxy.href.replace(/\/$/, '') };
  const script = document.createElement('script');
  const url = new URL('https://webapi.amap.com/maps');
  url.search = new URLSearchParams({ v: '2.0', key: key.trim() });
  script.src = url.href;
  await new Promise((resolve, reject) => {
    const timer = setTimeout(() => finish(false), 10000);
    function finish(loaded) {
      clearTimeout(timer);
      script.onload = null;
      script.onerror = null;
      if (loaded) resolve();
      else {
        script.remove();
        reject(new Error('加载高德 SDK 失败'));
      }
    }
    script.onload = () => finish(true);
    script.onerror = () => finish(false);
    document.head.append(script);
  });
  if (!window.AMap?.Map || !window.AMap?.Marker || !window.AMap?.Circle) throw new Error('地图 SDK 不可用');
  return window.AMap;
}

function waitForMap(map) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      map.off('complete', complete);
      reject(new Error('底图暂时不可用'));
    }, 10000);
    function complete() {
      clearTimeout(timer);
      map.off('complete', complete);
      resolve();
    }
    map.on('complete', complete);
  });
}

export function setupMap({ onSelect, onChoose }) {
  let sdk;
  let map;
  let ready = false;
  let records = [];
  let lost;
  let area;
  let selected;
  let overlays = [];
  const pins = new Map();

  function circle(center, radius, search) {
    if (!center || !Number.isFinite(radius) || radius <= 0 || radius > 50000) return;
    overlays.push(new sdk.Circle({
      center, radius, strokeStyle: 'dashed', strokeColor: search ? '#334b41' : '#58645e',
      fillColor: '#739087', fillOpacity: search ? .12 : .08, bubble: true
    }));
  }

  function pin(center, text, name, select) {
    const control = button(text, event => {
      event.stopPropagation();
      select();
    }, 'map-pin secondary');
    control.setAttribute('aria-label', name);
    overlays.push(new sdk.Marker({ position: center, anchor: 'bottom-center', content: control }));
    return control;
  }

  function draw(fit) {
    if (!ready) return;
    if (overlays.length) map.remove(overlays);
    overlays = [];
    pins.clear();
    const lostPoint = safePoint(lost);
    const lostKey = lostPoint?.join(',');
    if (lostPoint) circle(lostPoint, lost.radius_m, false);
    circle(safePoint(area), area?.radius_m, true);

    const groups = new Map();
    for (const record of records) {
      const point = safePoint(record.public_location);
      if (!point) continue;
      const key = point.join(',');
      const group = groups.get(key) || { point, records: [], radii: new Set() };
      group.records.push(record);
      group.radii.add(record.public_location.radius_m);
      groups.set(key, group);
    }
    if (lostPoint && !groups.has(lostKey)) {
      pin(lostPoint, '失', '遗失位置', () => map.setCenter(lostPoint));
    }
    for (const [key, group] of groups) {
      for (const radius of group.radii) circle(group.point, radius, false);
      const count = group.records.length;
      const combined = key === lostKey;
      const marker = combined ? '失 / 拾' : '拾';
      const kind = combined ? '遗失与拾到地点' : '拾到地点';
      const control = pin(group.point, count === 1 ? marker : marker + ' ' + count,
        kind + ' · ' + (group.records[0].public_location.label || '公开位置') + ' · ' + count + ' 条', () => {
          onSelect(group.records, selected);
        });
      for (const record of group.records) pins.set(record.report_id, control);
    }
    if (overlays.length) {
      map.add(overlays);
      if (fit) map.setFitView(overlays, true, [42, 42, 42, 42], 17);
    }
    markSelected();
  }

  function markSelected() {
    for (const control of new Set(pins.values())) {
      control.classList.toggle('is-selected', pins.get(selected) === control);
    }
  }

  async function init() {
    try {
      const [sdkResult, campus] = await Promise.all([
        loadSdk(),
        fetch('/data/campus.json', { signal: AbortSignal.timeout(3500) })
          .then(response => response.ok ? response.json() : null).catch(() => null)
      ]);
      sdk = sdkResult;
      const campusCenter = campus?.center;
      const center = safePoint(Array.isArray(campusCenter)
        ? { lng: campusCenter[0], lat: campusCenter[1] } : campusCenter || campus);
      const zoom = Number.isFinite(campus?.zoom) ? campus.zoom : 16;
      map = new sdk.Map('campus-map', { viewMode: '2D', zoom: center ? zoom : 5, ...(center && { center }) });
      await waitForMap(map);
      ready = true;
      map.on('click', event => onChoose(event.lnglat.getLng(), event.lnglat.getLat()));
      show('map-status', '');
      draw(true);
    } catch {
      ready = false;
      map?.destroy();
      $('map-frame').classList.add('is-unavailable');
      show('map-status', '高德地图暂时无法加载。可继续查看列表或手动填写搜索坐标。');
    }
  }

  init();
  return {
    render(data, lostLocation, searchArea) {
      records = data;
      lost = lostLocation;
      area = searchArea;
      selected = null;
      draw(true);
    },
    draft(searchArea) {
      area = searchArea;
      draw(false);
    },
    focus(record) {
      selected = record.report_id;
      markSelected();
      const point = safePoint(record.public_location);
      if (ready && point) {
        map.setZoomAndCenter(Math.max(16, map.getZoom()), point);
        const frame = $('map-frame').getBoundingClientRect();
        if (frame.bottom <= 0 || frame.top >= innerHeight) $('map-title').scrollIntoView();
      }
    }
  };
}
