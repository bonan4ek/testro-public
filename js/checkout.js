function sameCart(left, right) {
    const key = rows => rows.map(row => row.id + ':' + row.qty).sort().join(',');
    return key(left) === key(right);
}

async function finishCheckout(userId, id, order, serverCleared = false) {
    if (!serverCleared) {
        await changeCart(state => {
            const pendingOrder = state.pending[userId];
            if (pendingOrder?.id !== id) throw new Error('Проверьте корзину перед очисткой.');
            if (!pendingOrder.cleared) {
                // Остаток и отметку о списании сохраняем одной записью localStorage.
                state.items = remainingCart(state.items, pendingOrder.deduct);
                pendingOrder.cleared = true;
            }
        });
        const result = await api('checkout/' + id + '/complete', {});
        if (!result.cleared || result.order_id !== order.id) {
            throw new Error('Сервер не подтвердил обновление корзины.');
        }
    }
    // Удаляем UUID только после подтверждения записи и ответа сервера.
    await changeCart(state => {
        if (state.pending[userId]?.id === id) delete state.pending[userId];
    });
    return order;
}

async function checkout(userId, values, confirmRecovery = false) {
    if (!navigator.locks) throw new Error('Для оформления заказа откройте сайт по HTTPS или на localhost.');
    const confirmedCart = displayedCart.map(row => ({...row}));
    // Сетевой запрос блокирует только повторное оформление. Корзину можно дополнять.
    return navigator.locks.request('testro-checkout-' + userId, {ifAvailable: true}, async lock => {
        if (!lock) throw new Error('Оформление уже выполняется в другой вкладке.');
        let pendingOrder = readCartState().pending[userId];
        if (pendingOrder) {
            const saved = await api('checkout/' + pendingOrder.id);
            if (saved.order) {
                if (!saved.cleared && !sameCart(saved.items, pendingOrder.items)) {
                    // Запоздалый POST мог завершиться уже после изменения корзины.
                    // Не списываем спорные позиции без ручной сверки.
                    const message = 'Сверьте заказ №' + saved.order.id +
                        ' в кабинете. Уберите купленные позиции вручную и подтвердите обновление корзины.';
                    if (!confirmRecovery) throw new Error(message);
                    await changeCart(state => {
                        if (state.items.some(row => saved.items.some(item => item.id === row.id))) {
                            throw new Error(message);
                        }
                        state.pending[userId].deduct = [];
                    });
                }
                if (pendingOrder.review && !confirmRecovery && !saved.cleared) {
                    const state = saved.order.status === 'Отменён' ? 'отменён' : 'уже оформлен';
                    throw new Error('Заказ №' + saved.order.id + ' ' + state + '. Подтвердите обновление корзины.');
                }
                return finishCheckout(userId, pendingOrder.id, saved.order, saved.cleared);
            }
        }
        // При восстановлении без формы только проверяем результат. Новый заказ не создаём.
        if (!values) return null;

        pendingOrder = await changeCart(state => {
            if (!state.items.length) throw new Error('Добавьте товары в корзину.');
            if (!sameCart(state.items, confirmedCart)) {
                throw new Error('Корзина изменилась. Проверьте товары перед заказом.');
            }
            const id = pendingOrder?.id || crypto.randomUUID();
            const items = state.items.map(({id, qty}) => ({id, qty}));
            // Сохраняем до POST. В хранилище не попадают контакты или данные сессии.
            state.pending[userId] = {id, items, deduct: items, cleared: false};
            return state.pending[userId];
        });
        const {id, items} = pendingOrder;
        let order;
        try {
            order = await api('orders', {...values, items, request_id: id});
        } catch (error) {
            if (error.pendingId) {
                // Другая копия браузера уже приняла заказ с таким же составом.
                await changeCart(state => {
                    const current = state.pending[userId];
                    if (current?.id === id) {
                        current.id = error.pendingId;
                        current.review = true;
                    }
                });
                throw new Error(error.message + ' Проверьте историю и подтвердите обновление корзины.');
            }
            if (error.status === 422) {
                // Сервер отклонил форму до создания заказа.
                await changeCart(state => {
                    if (state.pending[userId]?.id === id) delete state.pending[userId];
                });
            }
            throw error;
        }
        try {
            return await finishCheckout(userId, id, order);
        } catch (error) {
            const state = order.status === 'Отменён' ? 'отменён' : 'принят';
            error.message = 'Заказ №' + order.id + ' ' + state + '. ' + error.message;
            throw error;
        }
    });
}
