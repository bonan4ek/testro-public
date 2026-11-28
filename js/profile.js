const profileStatus = document.querySelector('#profile-status');
const profileContent = document.querySelector('#profile-content');
const historyList = document.querySelector('#order-history');
const logout = document.querySelector('#logout-button');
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
    meta.textContent = date.toLocaleString('ru-RU') + ' · ' + order.status;
    const items = document.createElement('ul');
    for (const item of order.items) {
        const li = document.createElement('li');
        li.textContent = item.product_name + ' — ' + item.quantity + ' шт. × ' + money(item.unit_price);
        items.append(li);
    }
    const delivery = document.createElement('p');
    delivery.textContent = deliveries[order.delivery] + ' — ' + money(order.delivery_price);
    const total = document.createElement('strong');
    total.textContent = 'Итого: ' + money(order.total);
    article.append(heading, meta, items, delivery, total);
    return article;
}

async function showProfile() {
    try {
        const user = await api('profile');
        const orders = await api('orders');
        document.querySelector('#profile-name').textContent = user.name;
        document.querySelector('#profile-email').textContent = user.email;
        if (orders.length) historyList.replaceChildren(...orders.map(historyOrder));
        else historyList.textContent = 'У вас пока нет заказов.';
        profileContent.hidden = false;
        profileStatus.textContent = '';
    } catch (error) {
        profileContent.hidden = true;
        profileStatus.textContent = error.message;
        if (error.status === 401) document.querySelector('#profile-guest').hidden = false;
    }
}

logout.addEventListener('click', async () => {
    logout.disabled = true;
    try {
        await api('logout', {});
        location.replace('login.html');
    } catch (error) {
        profileStatus.textContent = error.message;
        logout.disabled = false;
    }
});

showProfile();
window.addEventListener('pageshow', event => {
    if (event.persisted) {
        profileContent.hidden = true;
        document.querySelector('#profile-guest').hidden = true;
        showProfile();
    }
});
