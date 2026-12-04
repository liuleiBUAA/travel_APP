// Viewer contacts come only from the controlled endpoint; /auth/me is for own publish prefill.
let activeContactId = null;
let contactRequestVersion = 0;
let membershipRequestVersion = 0;
let contactSessionVersion = 0;
let contactSessionToken = localStorage.getItem('token');
let publishWechatVersion = 0;
let routeDetailVersion = 0;
let routeContactEditor = null;

function isContactSessionCurrent(version, token) {
    return version === contactSessionVersion && token === contactSessionToken && token === localStorage.getItem('token');
}

function confirmedContact(inputId, consentId, message) {
    const wechat = document.getElementById(inputId).value.trim();
    if (!wechat || wechat.length > 100) {
        message.textContent = '请填写微信号（最多 100 字符）。';
        return null;
    }
    if (!document.getElementById(consentId).checked) {
        message.textContent = '请先主动勾选本条路线的微信查看授权。';
        return null;
    }
    return { contact_wechat: wechat, contact_consent: true };
}

function editPublishWechat() {
    publishWechatVersion++;
    document.getElementById('contactConsent').checked = false;
}

function clearPublishWechat() {
    editPublishWechat();
    document.getElementById('contactWechatInput').value = '';
}

function prefillPublishWechat(value, version) {
    const input = document.getElementById('contactWechatInput');
    const wechat = typeof value === 'string' ? value.trim() : '';
    if (version !== publishWechatVersion || input.value || !wechat || wechat.length > input.maxLength) return;
    input.value = wechat;
    editPublishWechat();
}

function resetContactSession() {
    contactSessionVersion++;
    contactSessionToken = localStorage.getItem('token');
    clearPublishWechat();
    document.getElementById('publishResult').textContent = '';
    document.querySelector('#publishForm button[type="submit"]').disabled = false;
    closeRouteDetail();
    closeContactModal();
    closeMembershipModal();
}

function contactButton(id) {
    const value = String(id ?? '');
    if (!/^\d+$/.test(value)) return '';
    return `<button type="button" class="header-btn" style="margin-top:12px;color:#6366f1;background:#eef2ff" data-contact-id="${value}" onclick="showContactModal(this.dataset.contactId)">查看微信</button>`;
}

function authHeaders(token = localStorage.getItem('token')) {
    return { 'Content-Type': 'application/json', 'Authorization': token || '' };
}

async function contactApi(path, method = 'GET', body, token) {
    const response = await fetch(`${API_BASE}${path}`, {
        method, headers: authHeaders(token), cache: 'no-store',
        ...(body ? { body: JSON.stringify(body) } : {}),
    });
    const data = await response.json();
    if (!response.ok || !data.success) {
        throw new Error(typeof data.detail === 'string' ? data.detail : (data.message || '请求失败，请重试'));
    }
    return data;
}

function routeDetailButton(id) {
    const value = String(id ?? '');
    if (!/^\d+$/.test(value)) return '';
    return `<button type="button" class="header-btn" style="margin-top:12px;color:#6366f1;background:#eef2ff" data-route-id="${value}" onclick="showRouteDetail(this.dataset.routeId)">路线详情</button>`;
}

function closeRouteDetail() {
    routeDetailVersion++;
    routeContactEditor = null;
    document.getElementById('routeDetailModal').classList.remove('active');
    const form = document.getElementById('routeContactForm');
    form.hidden = true;
    form.reset();
    form.querySelector('button').disabled = false;
    document.getElementById('routeDetailSummary').textContent = '';
    document.getElementById('routeContactMessage').textContent = '';
}

async function showRouteDetail(id) {
    if (!/^\d+$/.test(String(id))) return;
    closeRouteDetail();
    const version = routeDetailVersion;
    const token = localStorage.getItem('token');
    const session = contactSessionVersion;
    const isCurrent = () => version === routeDetailVersion && isContactSessionCurrent(session, token);
    if (!isCurrent()) return;
    const summary = document.getElementById('routeDetailSummary');
    const message = document.getElementById('routeContactMessage');
    const path = `/companions/${id}`;
    summary.textContent = '正在读取路线…';
    document.getElementById('routeDetailModal').classList.add('active');
    try {
        const { data } = await contactApi(path, 'GET', undefined, token);
        if (!isCurrent()) return;
        const cities = Array.isArray(data.route?.cities) ? data.route.cities.join(' → ') : '';
        summary.textContent = [cities, data.travel_date, data.duration_days ? `${data.duration_days} 天` : '', data.user_name].filter(Boolean).join(' · ');
        if (!token || data.is_mine !== true) return;
        const contact = await contactApi(`${path}/contact`, 'GET', undefined, token);
        if (!isCurrent() || contact.available !== false) return;
        routeContactEditor = { path: `${path}/contact`, token, isCurrent };
        document.getElementById('routeContactForm').hidden = false;
    } catch (error) {
        if (!isCurrent()) return;
        if (summary.textContent === '正在读取路线…') summary.textContent = '';
        message.textContent = error.message;
    }
}

async function saveRouteContact(event) {
    event.preventDefault();
    const editor = routeContactEditor;
    if (!editor?.isCurrent()) return;
    const form = event.currentTarget;
    const button = form.querySelector('button');
    if (button.disabled) return;
    const message = document.getElementById('routeContactMessage');
    const contact = confirmedContact('routeContactWechat', 'routeContactConsent', message);
    if (!contact) return;
    button.disabled = true;
    message.textContent = '正在保存…';
    try {
        await contactApi(editor.path, 'PATCH', contact, editor.token);
        if (!editor.isCurrent()) return;
        routeContactEditor = null;
        form.reset();
        form.hidden = true;
        message.textContent = '已保存微信号及本条路线的查看授权。';
    } catch (error) {
        if (editor.isCurrent()) message.textContent = error.message;
    } finally {
        if (editor.isCurrent()) button.disabled = false;
    }
}

function quotaText(data) {
    // All counters are server-authoritative. No client-side decrement or default quotas.
    return `剩余 ${data.contact_remaining ?? '—'} / ${data.contact_limit ?? '—'} 次 · 已用 ${data.contact_used ?? '—'} 次`;
}

function closeContactModal() {
    contactRequestVersion++;
    activeContactId = null;
    document.getElementById('contactModal').classList.remove('active');
    document.getElementById('contactWechat').textContent = '';
    document.getElementById('contactStatus').textContent = '';
    document.getElementById('unlockContact').disabled = true;
}

async function showContactModal(id) {
    if (!localStorage.getItem('token')) { showAuthModal('login'); return; }
    if (!/^\d+$/.test(String(id))) return;
    closeContactModal();
    activeContactId = String(id);
    document.getElementById('contactModal').classList.add('active');
    await loadContact('GET');
}

async function loadContact(method) {
    if (!activeContactId || !localStorage.getItem('token')) return;
    const version = ++contactRequestVersion;
    const token = localStorage.getItem('token');
    const button = document.getElementById('unlockContact');
    const status = document.getElementById('contactStatus');
    const wechat = document.getElementById('contactWechat');
    button.disabled = true;
    wechat.textContent = '';
    status.textContent = method === 'POST' ? '正在解锁，请稍候…' : '正在读取联系方式…';
    try {
        const data = await contactApi(`/companions/${activeContactId}/contact`, method);
        if (version !== contactRequestVersion || token !== localStorage.getItem('token')) return;
        status.textContent = quotaText(data);
        if (data.unlocked === true && typeof data.wechat_id === 'string' && data.wechat_id) {
            wechat.textContent = data.wechat_id;
            button.textContent = '已解锁';
        } else if (data.available === false) {
            status.textContent += ' · 发布者未提供可查看的微信';
            button.textContent = '暂无微信';
        } else if (data.contact_remaining <= 0) {
            status.textContent += ' · 联系额度已用完';
            button.textContent = '额度已用完';
        } else if (data.unlocked === true) {
            status.textContent += ' · 暂无可用微信，请稍后重试';
            button.textContent = '暂无微信';
        } else {
            status.textContent += ' · 首次解锁由服务端核定额度，再次查看不重复扣次';
            button.textContent = '解锁微信';
            button.disabled = false;
        }
    } catch (error) {
        if (version !== contactRequestVersion || token !== localStorage.getItem('token')) return;
        status.textContent = error.message;
        button.textContent = method === 'POST' ? '重试解锁' : '重新读取';
        button.disabled = false;
        button.dataset.retryMethod = method;
        return;
    }
    button.dataset.retryMethod = 'POST';
}

function unlockContact() {
    return loadContact(document.getElementById('unlockContact').dataset.retryMethod || 'POST');
}

function closeMembershipModal() {
    membershipRequestVersion++;
    document.getElementById('membershipModal').classList.remove('active');
    document.getElementById('membershipStatus').textContent = '';
    document.getElementById('membershipTiers').replaceChildren();
}

async function showMembershipModal() {
    if (!localStorage.getItem('token')) { showAuthModal('login'); return; }
    const version = ++membershipRequestVersion;
    const token = localStorage.getItem('token');
    document.getElementById('membershipModal').classList.add('active');
    const status = document.getElementById('membershipStatus');
    const tiers = document.getElementById('membershipTiers');
    status.textContent = '正在读取额度…';
    tiers.replaceChildren();
    try {
        const data = await contactApi('/membership');
        if (version !== membershipRequestVersion || token !== localStorage.getItem('token')) return;
        status.textContent = `当前：${data.tiers?.[data.tier]?.name || data.tier} · ${quotaText(data)}`;
        for (const key of ['free', 'basic', 'vip']) {
            const tier = data.tiers?.[key];
            if (!tier) continue;
            const row = document.createElement('p');
            row.className = 'hint';
            row.textContent = `${tier.name}：${tier.contact_limit} 次联系额度`;
            tiers.appendChild(row);
        }
    } catch (error) {
        if (version === membershipRequestVersion && token === localStorage.getItem('token')) status.textContent = error.message;
    }
}
