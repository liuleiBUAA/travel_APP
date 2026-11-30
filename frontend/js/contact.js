// Contact details are fetched only from the controlled endpoint, never from list/profile data.
let activeContactId = null;
let contactRequestVersion = 0;
let membershipRequestVersion = 0;

function contactButton(id) {
    const value = String(id ?? '');
    if (!/^\d+$/.test(value)) return '';
    return `<button type="button" class="header-btn" style="margin-top:12px;color:#6366f1;background:#eef2ff" data-contact-id="${value}" onclick="showContactModal(this.dataset.contactId)">查看微信</button>`;
}

function authHeaders() {
    return { 'Content-Type': 'application/json', 'Authorization': localStorage.getItem('token') || '' };
}

async function contactApi(path, method = 'GET') {
    const response = await fetch(`${API_BASE}${path}`, { method, headers: authHeaders(), cache: 'no-store' });
    const data = await response.json();
    if (!response.ok || !data.success) {
        throw new Error(typeof data.detail === 'string' ? data.detail : (data.message || '请求失败，请重试'));
    }
    return data;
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
