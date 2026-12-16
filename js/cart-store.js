// Возвращаем новые строки. Один товар может встречаться в покупке несколько раз.
function remainingCart(cart, purchased) {
    const amounts = new Map();
    for (const {id, qty} of purchased) {
        amounts.set(id, (amounts.get(id) || 0) + qty);
    }
    return cart.map(({id, qty}) => ({id, qty: qty - (amounts.get(id) || 0)}))
        .filter(row => row.qty > 0);
}

function saveCartState(state) {
    const value = JSON.stringify(Object.keys(state.pending).length ? state : state.items);
    try {
        localStorage.setItem(cartKey, value);
        if (localStorage.getItem(cartKey) !== value) throw new Error();
    } catch {
        throw new Error('Не удалось подтвердить сохранение корзины в браузере.');
    }
    updateCartBadge();
}

async function changeCart(change) {
    if (!navigator.locks) throw new Error('Для безопасной работы корзины откройте сайт по HTTPS или на localhost.');
    // Все вкладки читают и меняют корзину по очереди. Сетевых запросов здесь нет.
    return navigator.locks.request(cartKey, () => {
        const state = readCartState();
        const before = state.items.map(row => ({...row}));
        const result = change(state);
        // Если во время заказа часть товара убрали, её нельзя вычитать из новых добавлений.
        const removed = remainingCart(before, state.items);
        for (const pendingOrder of Object.values(state.pending)) {
            if (!pendingOrder.cleared && removed.length) {
                pendingOrder.deduct = remainingCart(pendingOrder.deduct, removed);
            }
        }
        saveCartState(state);
        return result;
    });
}
