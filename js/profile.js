const profileStatus = document.querySelector('#profile-status');
const profileContent = document.querySelector('#profile-content');
const historyList = document.querySelector('#order-history');
const moreOrders = document.querySelector('#more-orders');
let beforeId;
const logout = document.querySelector('#logout-button');
const guest = document.querySelector('#profile-guest');
const profileName = document.querySelector('#profile-name');
const editStatus = document.querySelector('#edit-status');
const nameForm = document.querySelector('#name-form');
const passwordForm = document.querySelector('#password-form');
const editButtons = document.querySelectorAll('.profile-actions [aria-controls]');
const profileUpdates = 'BroadcastChannel' in window ? new BroadcastChannel('testro-profile') : null;
let profileRequest = 0;
const deliveries = {
    courier: 'Курьерская доставка',
    pickup: 'Самовывоз',
    transport: 'Транспортная компания'
};

function historyOrder(order) {
    const article = document.createElement('article');
    article.className = 'history-order';
    const heading = document.createElement('h3');
    heading.textContent = 'Заказ №' + order.id;
    const date = new Date(order.created_at.replace(' ', 'T') + 'Z');
    const meta = document.createElement('p');
    meta.setAttribute('role', 'status');
    meta.textContent = date.toLocaleString('ru-RU') + ' · ' + order.status;
    const items = document.createElement('ul');
    for (const item of order.items) {
        const li = document.createElement('li');
        li.textContent = item.product_name + ' — ' + item.quantity + ' шт. × ' + money(item.unit_price);
        items.append(li);
    }
    const delivery = document.createElement('p');
    delivery.textContent = deliveries[order.delivery] + ' — ' + money(order.delivery_price);
    // Данные получателя выводим только текстом, в том числе для старых заказов.
    const recipient = document.createElement('p');
    recipient.textContent = 'Получатель: ' + order.first_name + ' ' + order.last_name;
    const contacts = document.createElement('p');
    contacts.textContent = 'Телефон: ' + order.phone + ' · Email: ' + order.email;
    article.append(heading, meta, items, delivery, recipient, contacts);
    if (order.delivery !== 'pickup') {
        const address = document.createElement('p');
        address.textContent = 'Адрес доставки: ' + [order.city, order.address].filter(Boolean).join(', ');
        article.append(address);
    }
    const total = document.createElement('strong');
    total.textContent = 'Итого: ' + money(order.total);
    article.append(total);
    if (order.status === 'Принят') {
        const cancel = document.createElement('button');
        cancel.type = 'button';
        cancel.className = 'profile-button';
        cancel.textContent = 'Отменить заказ';
        const message = document.createElement('p');
        message.setAttribute('role', 'status');
        article.append(cancel, message);
        cancel.addEventListener('click', async () => {
            if (!confirm('Отменить заказ №' + order.id + '? Товары не вернутся в корзину.')) return;
            cancel.disabled = true;
            try {
                const result = await api('orders/' + order.id + '/cancel', {});
                meta.textContent = date.toLocaleString('ru-RU') + ' · ' + result.status;
                cancel.remove();
                message.remove();
                profileUpdates?.postMessage('orders');
            } catch (error) {
                if (error.status === 401) return showGuest(error.message);
                if (error.status === 409 || error.status === 404) {
                    await showProfile();
                    profileStatus.textContent = error.message;
                    return;
                }
                message.textContent = error.message;
                cancel.disabled = false;
            }
        });
    }
    return article;
}

function toggleForm(form) {
    editStatus.textContent = '';
    for (const button of editButtons) {
        const target = document.getElementById(button.getAttribute('aria-controls'));
        target.reset();
        target.hidden = target !== form;
        button.setAttribute('aria-expanded', String(!target.hidden));
    }
    if (form === nameForm) nameForm.elements.namedItem('name').value = profileName.textContent;
    form?.querySelector('input').focus();
}

for (const button of editButtons) {
    button.addEventListener('click', () => {
        const form = document.getElementById(button.getAttribute('aria-controls'));
        toggleForm(form.hidden ? form : null);
    });
}

for (const form of [nameForm, passwordForm]) {
    form.addEventListener('submit', async event => {
        event.preventDefault();
        const save = form.querySelector('button');
        if (save.disabled) return;
        const data = Object.fromEntries(new FormData(form));
        if (form === passwordForm && data.new_password !== data.new_password_confirmation) {
            editStatus.textContent = 'Новый пароль и подтверждение не совпадают.';
            form.elements.new_password_confirmation.focus();
            return;
        }
        const request = profileRequest;
        save.disabled = true;
        editButtons.forEach(button => button.disabled = true);
        editStatus.textContent = 'Сохранение…';
        try {
            if (form === passwordForm) {
                await api('profile/password', data);
                clearProfile();
                profileUpdates?.postMessage('session');
                location.replace('login.html?passwordChanged=1');
            } else {
                const result = await api('profile/name', data);
                profileUpdates?.postMessage('name');
                if (request !== profileRequest) return;
                profileName.textContent = result.name;
                toggleForm(null);
                editStatus.textContent = 'Имя сохранено.';
            }
        } catch (error) {
            if (request !== profileRequest) return;
            if (error.status === 401) return showGuest(error.message);
            editStatus.textContent = error.message;
            if (form === passwordForm) form.elements.current_password.value = '';
        } finally {
            save.disabled = false;
            editButtons.forEach(button => button.disabled = false);
        }
    });
}

function clearProfile() {
    profileRequest++;
    toggleForm(null);
    profileContent.hidden = true;
    guest.hidden = true;
    historyList.replaceChildren();
    moreOrders.hidden = true;
    profileName.textContent = '';
    document.querySelector('#profile-email').textContent = '';
}

function showGuest(message) {
    clearProfile();
    profileStatus.textContent = message;
    guest.hidden = false;
}

async function loadOrders(request, before) {
    // Шестая запись нужна только для проверки наличия следующей страницы.
    const orders = await api('orders?limit=6' + (before ? '&before_id=' + before : ''));
    if (request !== profileRequest) return;
    if (!before) historyList.replaceChildren();
    const page = orders.slice(0, 5);
    historyList.append(...page.map(historyOrder));
    if (!historyList.children.length) historyList.textContent = 'У вас пока нет заказов.';
    beforeId = page.at(-1)?.id;
    moreOrders.hidden = orders.length <= 5;
    profileStatus.textContent = '';
}

moreOrders.addEventListener('click', async () => {
    if (moreOrders.disabled || moreOrders.hidden) return;
    const request = profileRequest;
    moreOrders.disabled = true;
    try {
        await loadOrders(request, beforeId);
    } catch (error) {
        if (request !== profileRequest) return;
        if (error.status === 401) return showGuest(error.message);
        profileStatus.textContent = error.message;
    } finally {
        moreOrders.disabled = false;
    }
});

async function showProfile() {
    const request = ++profileRequest;
    moreOrders.hidden = true;
    try {
        const user = await api('profile');
        if (request !== profileRequest) return;
        await loadOrders(request);
        if (request !== profileRequest) return;
        profileName.textContent = user.name;
        document.querySelector('#profile-email').textContent = user.email;
        guest.hidden = true;
        profileContent.hidden = false;
        profileStatus.textContent = '';
    } catch (error) {
        if (request !== profileRequest) return;
        if (error.status === 401) return showGuest(error.message);
        clearProfile();
        profileStatus.textContent = error.message;
    }
}

logout.addEventListener('click', async () => {
    logout.disabled = true;
    try {
        await api('logout', {});
        profileUpdates?.postMessage('session');
        location.replace('login.html');
    } catch (error) {
        profileStatus.textContent = error.message;
        logout.disabled = false;
    }
});

showProfile();
profileUpdates?.addEventListener('message', () => {
    if (!document.hidden) showProfile();
});
// После возврата из другой вкладки или кеша браузера проверяем сессию заново.
window.addEventListener('pagehide', clearProfile);
window.addEventListener('pageshow', event => {
    if (event.persisted) showProfile();
});
document.addEventListener('visibilitychange', () => {
    if (document.hidden) clearProfile();
    else showProfile();
});
