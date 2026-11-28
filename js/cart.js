const cartItems = document.querySelector('#cart-items');
const cartStatus = document.querySelector('#cart-status');
let cartProducts = new Map();
const summaryRows = document.querySelectorAll('.summary-row');

function updateTotals() {
    const cart = getCart();
    const sum = cart.reduce((total, row) => {
        const product = cartProducts.get(row.id);
        return total + (product?.price || 0) * row.qty;
    }, 0);
    // Курьер и транспортная компания используют одинаковый учебный тариф.
    const method = document.querySelector('[name="delivery"]:checked').value;
    const delivery = cart.length && method !== 'pickup' ? 990 : 0;
    const quantity = cart.reduce((total, row) => total + row.qty, 0);
    summaryRows[0].querySelector('span').textContent = 'Товары (' + quantity + ' шт.)';
    summaryRows[0].querySelector('strong').textContent = money(sum);
    summaryRows[1].querySelector('strong').textContent = money(delivery);
    document.querySelector('.summary-total strong').textContent = money(sum + delivery);
}

function showEmptyCart() {
    cartItems.textContent = 'Корзина пуста. Выберите товары в каталоге.';
}

function renderCart() {
    cartItems.replaceChildren();
    const cart = getCart();
    if (!cart.length) showEmptyCart();
    for (const row of cart) {
        const product = cartProducts.get(row.id);
        const card = document.createElement('article');
        card.className = 'cart-item';
        card.innerHTML = `
            <img class="cart-item-image" src="images/icons/logo.svg" alt="">
            <div class="cart-item-info">
                <h3></h3>
                <p class="cart-item-price"></p>
                <div class="cart-item-quantity">
                    <label for="qty-${row.id}">Количество:</label>
                    <input id="qty-${row.id}" type="number" min="1" max="99" value="${row.qty}">
                </div>
                <button class="remove-button" type="button">Удалить товар</button>
            </div>`;
        const name = product?.name || 'Недоступный товар №' + row.id;
        const image = card.querySelector('img');
        if (product) {
            image.src = product.image;
            image.alt = name;
        }
        card.querySelector('h3').textContent = name;
        card.querySelector('.cart-item-price').textContent = product ? money(product.price) : 'Удалите товар из корзины.';
        const quantity = card.querySelector('input');
        const remove = card.querySelector('button');
        remove.setAttribute('aria-label', 'Удалить товар: ' + name);
        quantity.addEventListener('change', () => {
            const newQuantity = Number(quantity.value);
            if (!Number.isInteger(newQuantity) || newQuantity < 1 || newQuantity > 99) {
                quantity.value = row.qty;
                cartStatus.textContent = 'Введите целое количество от 1 до 99.';
                return;
            }
            const updatedCart = getCart().map(item => item.id === row.id ? {...item, qty: newQuantity} : item);
            if (!saveCart(updatedCart)) {
                quantity.value = row.qty;
                cartStatus.textContent = 'Не удалось сохранить количество.';
                return;
            }
            row.qty = newQuantity;
            cartStatus.textContent = 'Количество обновлено.';
            updateTotals();
        });
        remove.addEventListener('click', () => {
            if (!saveCart(getCart().filter(item => item.id !== row.id))) {
                cartStatus.textContent = 'Не удалось удалить товар.';
                return;
            }
            const nextCard = card.nextElementSibling || card.previousElementSibling;
            card.remove();
            if (!cartItems.childElementCount) showEmptyCart();
            cartStatus.textContent = 'Товар удалён: ' + name + '.';
            const nextControl = nextCard?.querySelector('.remove-button') || document.querySelector('.order-cart .back-button');
            nextControl.focus();
            updateTotals();
        });
        cartItems.append(card);
    }
    updateTotals();
}

document.querySelectorAll('[name="delivery"]').forEach(option => option.addEventListener('change', updateTotals));
async function loadCartProducts() {
    try {
        cartProducts = new Map((await api('products')).map(product => [product.id, product]));
        renderCart();
    } catch (error) {
        cartStatus.textContent = error.message;
    }
}

cartStatus.textContent = 'Загрузка корзины…';
const cartReady = loadCartProducts().finally(() => {
    if (cartStatus.textContent === 'Загрузка корзины…') cartStatus.textContent = '';
});
window.addEventListener('storage', event => {
    if (event.key === 'testro-cart' && cartProducts.size) renderCart();
});
