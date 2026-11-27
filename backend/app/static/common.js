const 投递台 = {
  async getJSON(url, opt) {
    const r = await fetch(url, opt);
    if (r.status === 401) { location.href = '/login'; throw new Error('未登录'); }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.错误 || data.error || r.statusText);
    return data;
  },
  async postJSON(url, body) {
    return this.getJSON(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
  },
  安全文本(s) {
    const d = document.createElement('div');
    d.textContent = s == null ? '' : String(s);
    return d.innerHTML;
  },
  徽章(状态, tone) {
    const span = document.createElement('span');
    const cls = tone || 状态 || '';
    span.className = '徽章 ' + cls;
    span.setAttribute('data-status', 状态 || '');
    span.textContent = 状态 || '—';
    return span;
  },
  灯相(row) {
    const color = row.灯色 || (row.灯红 ? '红' : (row.灯亮 || row.启用 ? '绿' : '灰'));
    const span = document.createElement('span');
    span.className = '灯相 ' + color;
    span.setAttribute('data-lamp', row.灯列 ?? row.启用 ?? '');
    span.setAttribute('data-lamp-red', row.灯红 ? 'true' : 'false');
    span.setAttribute('data-read-column', row.实际读列 || row.读列 || '灯列');
    span.textContent = row.灯红 ? '灯红/错列' : (color === '绿' ? '灯绿' : (color === '灰' ? '灯灭' : '灯红'));
    return span;
  },
  真发徽章(row) {
    const sent = !!(row.实际发出 ?? row.是否真发出);
    const skipped = !!(row.是否跳过);
    if (sent) return this.徽章('真发出', '成功');
    if (skipped) return this.徽章('已跳过', '跳过');
    return this.徽章('未发出', '灰');
  },
  读列标记(row) {
    const code = document.createElement('code');
    code.className = '读列标记';
    code.setAttribute('data-read-column', row.实际读列 || row.读列 || '灯列');
    code.textContent = '投递读：' + (row.实际读列 || row.读列 || '灯列');
    return code;
  },
  同步灯芯片(rows) {
    const chip = document.getElementById('lamp-chip');
    if (!chip) return;
    const list = Array.isArray(rows) ? rows : [rows];
    const red = list.some((r) => r && (r.灯红 || r.列红 || r.column_red));
    chip.className = 'chip ' + (red ? 'red' : 'ok');
    chip.setAttribute('data-state', red ? 'red' : 'ok');
    chip.setAttribute('data-lamp-red', red ? 'true' : 'false');
  },
  行(html) {
    const tr = document.createElement('tr');
    tr.innerHTML = html;
    return tr;
  },
  空态(msg) { return msg || '暂无数据'; },
};
