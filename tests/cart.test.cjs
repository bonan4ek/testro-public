// Запуск из корня проекта: node tests/cart.test.cjs
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {randomUUID} = require('node:crypto');

// Подставляем только окружение браузера. Функции берём из тех же файлов, что и сайт.
function browser(storage = {value: '[{"id":1,"qty":2}]'}) {
    const page = vm.createContext({
        localStorage: {
            getItem: () => storage.value,
            setItem: (key, value) => { storage.value = value; }
        },
        document: {querySelector: () => ({querySelector: () => ({})})},
        window: {addEventListener() {}},
        navigator: {locks: {request: (key, ...args) => args.at(-1)(true)}},
        crypto: {randomUUID}
    });
    for (const file of ['main', 'cart-store', 'checkout']) {
        vm.runInContext(fs.readFileSync('js/' + file + '.js', 'utf8'), page);
    }
    page.displayedCart = page.getCart();
    return page;
}

test('remainingCart суммирует повторы, сохраняет порядок и не меняет исходные объекты', () => {
    const cart = [{id: 4, qty: 6}, {id: 3, qty: 1}, {id: 2, qty: 3}, {id: 1, qty: 2}];
    const purchased = [{id: 4, qty: 2}, {id: 3, qty: 1}, {id: 4, qty: 1}, {id: 1, qty: 5}, {id: 8, qty: 1}];
    const before = JSON.stringify([cart, purchased]);
    const result = browser().remainingCart(cart, purchased);
    assert.deepEqual(JSON.parse(JSON.stringify(result)), [{id: 4, qty: 3}, {id: 2, qty: 3}]);
    assert.notEqual(result[1], cart[2]);
    assert.equal(JSON.stringify([cart, purchased]), before);
});

test('remainingCart работает с пустыми массивами', () => {
    const {remainingCart} = browser();
    const cart = [{id: 1, qty: 1}];
    assert.equal(remainingCart([], cart).length, 0);
    assert.equal(remainingCart(cart, cart).length, 0);
    assert.equal(JSON.stringify(remainingCart(cart, [])), JSON.stringify(cart));
});

test('если запись не сохранилась, заказ не отправляется', async () => {
    const page = browser();
    page.localStorage.setItem = () => {};
    page.api = () => assert.fail('Лишний запрос');
    await assert.rejects(page.checkout(1, {}), /сохранение корзины/);
});

test('ошибка чтения не приводит к перезаписи корзины', async () => {
    const page = browser();
    page.localStorage.getItem = () => { throw new Error(); };
    page.localStorage.setItem = () => assert.fail('Лишняя запись');
    await assert.rejects(page.changeCart(() => {}), /прочитать корзину/);
});

test('сбой очистки, перезагрузка и потеря подтверждения не списывают товары дважды', async () => {
    const storage = {value: '[{"id":1,"qty":2}]'};
    const page = browser(storage);
    const order = {id: 10, total: 29980};
    let requestId;
    page.api = async (path, body) => {
        assert.equal(path, 'orders');
        requestId = body.request_id;
        page.localStorage.setItem = () => { throw new Error(); };
        return order;
    };
    await assert.rejects(page.checkout(1, {phone: 'секрет'}), /сохранение корзины/);
    assert(!storage.value.includes('секрет'));
    assert.equal(JSON.parse(storage.value).pending[1].id, requestId);
    const second = browser(storage);
    await second.changeCart(state => { state.items[0].qty += 3; });
    const receipt = {order, items: [{id: 1, qty: 2}], cleared: false};
    second.api = async path => {
        if (path === 'checkout/' + requestId) return receipt;
        assert.equal(path, 'checkout/' + requestId + '/complete');
        throw new Error('Сбой сети');
    };
    await assert.rejects(second.checkout(1), /Сбой сети/);
    assert.equal(second.getCart()[0].qty, 3);
    assert.equal(second.readCartState().pending[1].cleared, true);
    const third = browser(storage);
    third.api = async path => {
        if (path === 'checkout/' + requestId) return receipt;
        assert.equal(path, 'checkout/' + requestId + '/complete');
        return {cleared: true, order_id: order.id};
    };
    await third.checkout(1);
    assert.deepEqual(JSON.parse(storage.value), [{id: 1, qty: 3}]);
});

test('при потере ответа до сервера повторно используется прежний UUID', async () => {
    const page = browser();
    const attempts = [];
    page.api = async (path, body) => {
        if (path !== 'orders') return {order: null};
        attempts.push(body.request_id);
        throw new Error('Сбой сети');
    };
    await assert.rejects(page.checkout(1, {}), /Сбой сети/);
    await assert.rejects(page.checkout(1, {}), /Сбой сети/);
    assert.equal(attempts.length, 2);
    assert.equal(attempts[0], attempts[1]);
});

test('удаление и новое добавление того же товара во время POST', async () => {
    const page = browser();
    page.api = async path => {
        if (path === 'orders') {
            await page.changeCart(state => { state.items = []; });
            await page.changeCart(state => { state.items.push({id: 1, qty: 1}); });
            return {id: 7};
        }
        return {cleared: true, order_id: 7};
    };
    await page.checkout(1, {});
    assert.equal(page.getCart()[0].qty, 1);
});

test('запоздалый заказ другого состава требует ручной сверки', async () => {
    const storage = {value: JSON.stringify({
        items: [{id: 1, qty: 1}, {id: 2, qty: 1}],
        pending: {1: {id: randomUUID(), items: [{id: 2, qty: 1}], deduct: [{id: 2, qty: 1}], cleared: false}}
    })};
    const page = browser(storage);
    page.api = async path => path.endsWith('/complete')
        ? {order_id: 3, cleared: true}
        : {order: {id: 3}, items: [{id: 1, qty: 1}], cleared: false};
    await assert.rejects(page.checkout(1), /Сверьте заказ/);
    await assert.rejects(page.checkout(1, null, true), /Сверьте заказ/);
    await page.changeCart(state => { state.items.shift(); });
    await page.checkout(1, null, true);
    assert.deepEqual(JSON.parse(storage.value), [{id: 2, qty: 1}]);
});

test('при потере ответа после списания заказ восстанавливается без повторного POST', async () => {
    const page = browser();
    const items = page.getCart();
    let posts = 0;
    page.api = async path => {
        if (path === 'orders') {
            posts++;
            throw new Error('Потерян ответ');
        }
        if (path.endsWith('/complete')) return {order_id: 8, cleared: true};
        return {order: {id: 8}, cleared: false, items};
    };
    await assert.rejects(page.checkout(1, {}), /Потерян ответ/);
    await page.changeCart(state => { state.items.push({id: 3, qty: 2}); });
    const result = await page.checkout(1, {});
    assert.equal(result.id, 8);
    assert.equal(posts, 1);
    assert.deepEqual(JSON.parse(JSON.stringify(page.getCart())), [{id: 3, qty: 2}]);
});

test('отменённый заказ после конфликта UUID требует подтверждения и очищается один раз', async () => {
    const page = browser();
    const id = randomUUID();
    const items = page.getCart();
    const order = {id: 9, status: 'Отменён'};
    let posts = 0;
    page.api = async path => {
        if (path === 'orders') {
            posts++;
            throw Object.assign(new Error('Заказ отменён.'), {pendingId: id});
        }
        if (path === 'checkout/' + id + '/complete') return {order_id: 9, cleared: true};
        assert.equal(path, 'checkout/' + id);
        return {order, items, cleared: false};
    };
    await assert.rejects(page.checkout(1, {}), /отменён/);
    await page.changeCart(state => { state.items[0].qty += 3; });
    await assert.rejects(page.checkout(1), /отменён.*Подтвердите/);
    assert.equal(page.getCart()[0].qty, 5);
    assert.equal(await page.checkout(1, null, true), order);
    assert.equal(await page.checkout(1), null);
    assert.equal(page.getCart()[0].qty, 3);
    assert.equal(posts, 1);
});
