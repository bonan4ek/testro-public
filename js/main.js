const money = value => new Intl.NumberFormat('ru-RU', {
    style: 'currency', currency: 'RUB', maximumFractionDigits: 0
}).format(value);

async function api(path, data) {
    const options = data === undefined ? {} : {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-Testro-Request': '1'},
        body: JSON.stringify(data)
    };
    let response;
    try {
        response = await fetch('/api/' + path, options);
    } catch {
        throw new Error('Сервер TESTRO недоступен. Попробуйте ещё раз.');
    }
    const result = await response.json().catch(() => null);
    if (!response.ok || result === null) {
        const error = new Error(result?.detail || 'Не удалось выполнить запрос.');
        error.status = response.status;
        error.pendingId = result?.pending_id;
        throw error;
    }
    return result;
}

const cartKey = 'testro-cart';

function readCartState() {
    try {
        const saved = JSON.parse(localStorage.getItem(cartKey) ?? '[]');
        // Пока нет незавершённых заказов, сохраняем прежний формат корзины.
        const state = Array.isArray(saved) ? {items: saved, pending: {}} : saved;
        const validRows = rows => Array.isArray(rows) && rows.every(row =>
            Number.isInteger(row.id) && row.id > 0 && Number.isInteger(row.qty) && row.qty >= 1 && row.qty <= 99);
        if (!validRows(state.items) || !state.pending || typeof state.pending !== 'object' ||
            Array.isArray(state.pending) || !Object.values(state.pending).every(order =>
                /^[0-9a-f-]{36}$/i.test(order.id) && validRows(order.items) && validRows(order.deduct) &&
                typeof order.cleared === 'boolean')) {
            throw new Error();
        }
        return state;
    } catch {
        // При сбое чтения нельзя записывать поверх корзины пустой массив.
        throw new Error('Не удалось прочитать корзину. Проверьте доступ к хранилищу браузера.');
    }
}

function getCart() {
    return readCartState().items;
}

function updateCartBadge() {
    const link = document.querySelector('header .cart');
    let badge = link.querySelector('.cart-count');
    if (!badge) {
        badge = document.createElement('span');
        badge.className = 'cart-count';
        link.append(badge);
    }
    try {
        const quantity = getCart().reduce((sum, row) => sum + row.qty, 0);
        badge.textContent = '(' + quantity + ')';
    } catch {
        badge.textContent = '(?)';
    }
}

updateCartBadge();
window.addEventListener('storage', updateCartBadge);
window.addEventListener('pageshow', updateCartBadge);

const categories = {
    weights: 'Свободные веса',
    barbells: 'Штанги',
    racks: 'Силовые стойки',
    benches: 'Скамьи',
    machines: 'Тренажёры',
    accessories: 'Аксессуары'
};

function productCard(product) {
    const card = document.createElement('article');
    card.className = 'product-card';
    card.dataset.category = product.category;
    card.dataset.price = product.price;
    card.innerHTML = `<div class="product-image"><img alt=""></div>
        <div class="product-info">
            <p class="product-category"></p><h3></h3>
            <p class="product-price"></p><a class="product-button">Подробнее</a>
        </div>`;
    const image = card.querySelector('img');
    image.src = product.image;
    image.alt = product.name;
    card.querySelector('h3').textContent = product.name;
    card.querySelector('.product-category').textContent = categories[product.category];
    card.querySelector('.product-price').textContent = money(product.price);
    card.querySelector('a').href = 'product.html?id=' + encodeURIComponent(product.id);
    return card;
}
