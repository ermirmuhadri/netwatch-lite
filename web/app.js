const state = { devices: [], events: [], status: null };

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

function showError(message) {
  const banner = document.getElementById('error-banner');
  banner.textContent = message;
  banner.hidden = false;
}

function clearError() {
  document.getElementById('error-banner').hidden = true;
}

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    throw new Error(`${response.status} ${response.statusText}`);
  }
  return response.json();
}

function formatTimestamp(value) {
  if (!value) return 'never';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function renderStatus() {
  const status = state.status;
  if (!status) return;

  document.getElementById('subnet-badge').textContent = status.subnet || 'Unknown subnet';
  document.getElementById('last-scan').textContent = `Last scan: ${formatTimestamp(status.last_scan)}`;
  document.getElementById('online-count').textContent = status.device_counts?.online ?? 0;
  document.getElementById('total-count').textContent = status.device_counts?.total ?? 0;

  const unknown = state.devices.filter(device => Number(device.is_known) === 0).length;
  document.getElementById('unknown-count').textContent = unknown;
  document.getElementById('scan-button').disabled = Boolean(status.scanning);
}

function renderDevices() {
  const body = document.getElementById('devices-body');
  document.getElementById('device-count-label').textContent = `${state.devices.length} device${state.devices.length === 1 ? '' : 's'}`;

  if (!state.devices.length) {
    body.innerHTML = '<tr><td colspan="6" class="empty">No devices discovered yet.</td></tr>';
    return;
  }

  body.innerHTML = state.devices.map(device => {
    const mac = escapeHtml(device.mac);
    const ip = escapeHtml(device.ip || '—');
    const known = Number(device.is_known) === 1;
    const label = device.label || '';
    const hostname = device.hostname || '';
    const displayName = label || hostname || 'Untitled device';
    const ports = device.open_ports;
    let parsedPorts = [];

    try {
      parsedPorts = Array.isArray(ports) ? ports : JSON.parse(ports || '[]');
    } catch (_) {
      parsedPorts = [];
    }

    const portHtml = parsedPorts.length
      ? `<div class="port-pills">${parsedPorts.map(port => `<span class="port-pill">${escapeHtml(port)}</span>`).join('')}</div>`
      : '<span class="no-ports">None</span>';

    return `
      <tr class="${known ? '' : 'unknown-row'}">
        <td><span class="status"><span class="status-dot ${device.status === 'online' ? 'online' : ''}"></span>${escapeHtml(device.status || 'unknown')}</span></td>
        <td>${ip}</td>
        <td><span class="muted">${mac}</span></td>
        <td>
          <button class="label-button" type="button" data-mac="${mac}" title="Edit label">
            ${escapeHtml(displayName)}${known ? '' : '<span class="unknown-badge">UNKNOWN</span>'}
          </button>
        </td>
        <td>${portHtml}</td>
        <td><button class="toggle ${known ? 'known' : ''}" type="button" data-mac="${mac}" data-known="${known ? '1' : '0'}">${known ? 'Known' : 'Mark known'}</button></td>
      </tr>`;
  }).join('');
}

function renderEvents() {
  const list = document.getElementById('events-list');
  if (!state.events.length) {
    list.innerHTML = '<p class="empty">No recent events.</p>';
    return;
  }

  list.innerHTML = state.events.map(event => `
    <article class="event ${escapeHtml(event.event_type || '')}">
      <span class="event-mark"></span>
      <div>
        <div class="event-message">${escapeHtml(event.message || event.event_type || 'Device event')}</div>
        <div class="event-meta">${escapeHtml(event.mac || 'Network')} · ${escapeHtml(formatTimestamp(event.created_at))}</div>
      </div>
    </article>`).join('');
}

async function updateDevice(mac, fields) {
  try {
    await fetchJson(`/api/devices/${encodeURIComponent(mac)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(fields),
    });
    clearError();
    await refreshDevices();
  } catch (error) {
    showError(`Could not update device: ${error.message}`);
  }
}

async function refreshStatus() {
  state.status = await fetchJson('/api/status');
  renderStatus();
}

async function refreshDevices() {
  state.devices = await fetchJson('/api/devices');
  renderDevices();
  renderStatus();
}

async function refreshEvents() {
  state.events = await fetchJson('/api/events');
  renderEvents();
}

async function refreshAll() {
  try {
    await Promise.all([refreshStatus(), refreshDevices(), refreshEvents()]);
    clearError();
  } catch (error) {
    showError(`Could not reach the NetWatch-Lite API: ${error.message}`);
  }
}

document.getElementById('scan-button').addEventListener('click', async event => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await fetchJson('/api/scan', { method: 'POST' });
    clearError();
  } catch (error) {
    showError(`Could not start scan: ${error.message}`);
  } finally {
    setTimeout(refreshAll, 500);
  }
});

document.getElementById('devices-body').addEventListener('click', async event => {
  const labelButton = event.target.closest('.label-button');
  const toggle = event.target.closest('.toggle');

  if (labelButton) {
    const device = state.devices.find(item => item.mac === labelButton.dataset.mac);
    if (!device) return;
    const nextLabel = window.prompt('Device label', device.label || device.hostname || '');
    if (nextLabel !== null) {
      await updateDevice(device.mac, {
        label: nextLabel.trim(),
        is_known: device.is_known,
      });
    }
  }

  if (toggle) {
    const device = state.devices.find(item => item.mac === toggle.dataset.mac);
    if (!device) return;
    await updateDevice(device.mac, {
      label: device.label || '',
      is_known: Number(device.is_known) === 1 ? 0 : 1,
    });
  }
});

refreshAll();
setInterval(refreshAll, 10000);
