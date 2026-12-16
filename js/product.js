async function showProduct() {
    const ids = new URLSearchParams(location.search).getAll('id');
    const id = ids[0];
    const heading = document.querySelector('h1');
    function unavailable(message = 'Товар не найден') {
        heading.textContent = message;
        document.title = message + ' — TESTRO';
        const back = document.createElement('a');
        back.className = 'back-button';
        back.href = 'catalog.html';
        back.textContent = 'Вернуться в каталог';
        heading.after(back);
    }
    if (ids.length !== 1 || !/^[1-9][0-9]*$/.test(id) || Number(id) > 2147483647) return unavailable();
    let item;
    try {
        item = await api('products/' + id);
    } catch (error) {
        return unavailable(error.status === 404 ? undefined : error.message);
    }
    const set = (selector, value) => document.querySelector(selector).textContent = value;
    heading.textContent = item.name;
    document.title = item.name + ' — TESTRO';
    set('.product-description h2', item.name);
    set('.product-article', 'Артикул: TR-' + String(item.id).padStart(3, '0'));
    set('.detail-price', money(item.price));
    set('.detail-text', item.description);
    set('.product-long-text', item.description);
    const image = document.querySelector('#main-product-image');
    image.src = item.image;
    image.alt = item.name;

    const table = document.querySelector('.specification-table');
    table.setAttribute('aria-label', 'Характеристики: ' + item.name);
    for (const [name, value] of Object.entries({Бренд: 'TESTRO', ...item.specs, 'Учебная гарантия': '12 месяцев'})) {
        const row = table.tBodies[0].insertRow();
        const label = document.createElement('th');
        label.scope = 'row';
        label.textContent = name;
        row.append(label);
        row.insertCell().textContent = value;
    }
    document.querySelector('.product-details').hidden = false;
    const msg = document.createElement('p');
    msg.className = 'form-status';
    msg.setAttribute('role', 'status');
    document.querySelector('.product-actions').after(msg);
    async function addItem() {
        const quantity = document.querySelector('#quantity');
        const requested = Number(quantity.value);
        if (!Number.isInteger(requested) || requested < 1 || requested > 99) {
            msg.textContent = 'Введите целое количество от 1 до 99.';
            quantity.setAttribute('aria-invalid', 'true');
            quantity.focus();
            return false;
        }
        quantity.removeAttribute('aria-invalid');
        try {
            await changeCart(({items}) => {
                const previous = items.find(row => row.id === item.id);
                const available = 99 - (previous?.qty || 0);
                if (requested > available) {
                    throw new Error(available
                        ? 'Можно добавить ещё ' + available + ' шт. этого товара.'
                        : 'В корзине уже 99 шт. этого товара.');
                }
                if (previous) previous.qty += requested;
                else items.push({id: item.id, qty: requested});
            });
        } catch (error) {
            msg.textContent = error.message;
            return false;
        }
        msg.textContent = 'Товар добавлен в корзину: ' + requested + ' шт.';
        return true;
    }

    msg.id = 'add-to-cart-status';
    const quantity = document.querySelector('#quantity');
    quantity.setAttribute('aria-describedby', msg.id);
    quantity.addEventListener('input', () => {
        quantity.removeAttribute('aria-invalid');
        msg.textContent = '';
    });
    document.querySelector('.buy-button').addEventListener('click', addItem);
    const quickOrder = document.querySelector('.quick-order');
    let openingOrder = false;
    quickOrder.addEventListener('click', async event => {
        event.preventDefault();
        if (openingOrder) return;
        openingOrder = true;
        if (await addItem()) location.assign(quickOrder.href);
        openingOrder = false;
    });
}

showProduct();
