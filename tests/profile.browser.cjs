// Только для отдельного тестового сервера. Создаёт учебный аккаунт и заказ.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {randomUUID} = require('node:crypto');
const {chromium} = require('playwright');

const widths = [320, 360, 375, 390, 414, 480, 768, 1280];

async function openStore(t) {
    const port = Number(process.argv[2]);
    assert(Number.isInteger(port) && port > 1024 && port <= 65535 && port !== 8000,
        'Укажите порт изолированного тестового сервера вместо рабочего порта 8000.');
    const origin = 'http://127.0.0.1:' + port;
    const browser = await chromium.launch({channel: 'msedge'});
    t.after(() => browser.close());
    const context = await browser.newContext({baseURL: origin, viewport: {width: 1280, height: 900}});
    context.setDefaultTimeout(8000);
    await context.route('**/*', route =>
        new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    const errors = [];
    context.on('page', page => page.on('pageerror', error => errors.push(error.message)));
    return {context, errors, origin};
}

test('Профиль, история, автозаполнение в другой вкладке и повторный вход', async t => {
    const {context, errors, origin} = await openStore(t);
    const email = randomUUID() + '@example.com';
    const password = randomUUID();
    const nextPassword = randomUUID();
    const post = (path, data) => context.request.post('/api/' + path, {
        headers: {'X-Testro-Request': '1', Origin: origin}, data, maxRedirects: 0
    });
    const registration = {email, name: 'Иван', password, password_confirmation: password};
    assert.equal((await post('register', registration)).status(), 201);
    assert.equal((await post('login', {email, password})).status(), 200);
    const order = {
        request_id: randomUUID(), items: [{id: 1, qty: 2}], email,
        firstName: 'Иван', lastName: 'Соколов', phone: '89000000000',
        delivery: 'pickup', payment: 'receipt', agreement: true
    };
    assert.equal((await post('orders', order)).status(), 201);
    assert.equal((await post('checkout/' + order.request_id + '/complete', {})).status(), 200);

    const profile = await context.newPage();
    const checkout = await context.newPage();
    const noOverflow = async () => assert(await profile.evaluate(() =>
        document.documentElement.scrollWidth <= innerWidth));
    const status = text => profile.locator('#edit-status').filter({hasText: text}).waitFor();
    const waitName = value => checkout.waitForFunction(name =>
        document.querySelector('#first-name').value === name, value);
    await checkout.goto('/product.html?id=2');
    await checkout.click('.buy-button');
    await checkout.waitForSelector('.cart-count:text("(1)")');
    await checkout.goto('/order.html');
    await waitName('Иван');
    await profile.goto('/profile.html');
    await profile.waitForSelector('.history-order');
    await noOverflow();

    const edit = async name => {
        await profile.click('[aria-controls="name-form"]');
        await profile.fill('#profile-new-name', name);
        await profile.click('#name-form button');
        await status('Имя сохранено');
        assert.equal(await profile.textContent('#profile-name'), name.trim());
    };
    // Разметка должна остаться обычным текстом даже после обновления страницы.
    const literal = '<b>Анна</b>';
    await edit('  ' + literal + '  ');
    await waitName(literal);
    await profile.reload();
    await profile.waitForSelector('.history-order');
    assert.equal(await profile.locator('#profile-name *').count(), 0);
    assert.equal(await profile.textContent('#profile-name'), literal);
    await checkout.fill('#first-name', 'Другой получатель');
    const update = checkout.waitForResponse(origin + '/api/profile');
    await edit('Анна');
    await update;
    await checkout.waitForLoadState('networkidle');
    assert.equal(await checkout.inputValue('#first-name'), 'Другой получатель');
    await checkout.reload();
    await waitName('Анна');
    assert.match(await profile.textContent('.history-order'), /Иван Соколов/);

    const cart = () => profile.evaluate(() => localStorage.getItem('testro-cart'));
    const before = await cart();
    assert.deepEqual(JSON.parse(before), [{id: 2, qty: 1}]);
    const cancel = profile.getByRole('button', {name: 'Отменить заказ'});
    profile.once('dialog', dialog => dialog.dismiss());
    await cancel.click();
    assert.match(await profile.textContent('.history-order'), /Принят/);
    await profile.setViewportSize({width: 360, height: 800});
    await noOverflow();
    profile.once('dialog', dialog => dialog.accept());
    await cancel.click();
    await profile.locator('.history-order').getByText('Отменён', {exact: false}).waitFor();
    assert.equal(await cancel.count(), 0);
    assert.equal(await cart(), before);
    await noOverflow();

    await profile.click('[aria-controls="password-form"]');
    await noOverflow();
    await profile.fill('#current-password', randomUUID());
    await profile.fill('#new-password', nextPassword);
    await profile.fill('#repeat-password', randomUUID());
    await profile.click('#password-form button');
    await status('не совпадают');
    await profile.fill('#repeat-password', nextPassword);
    await profile.click('#password-form button');
    await status('Неверный текущий пароль');
    await profile.fill('#current-password', password);
    await profile.click('#password-form button');
    await profile.waitForURL('**/login.html?passwordChanged=1');
    assert.match(await profile.textContent('#auth-status'), /Войдите заново/);
    assert.equal((await context.request.get('/api/profile')).status(), 401);
    await checkout.waitForSelector('#order-account');
    const storage = await profile.evaluate(() => JSON.stringify(localStorage));
    assert(!storage.includes(password) && !storage.includes(nextPassword));
    await profile.fill('#email', email);
    await profile.fill('#password', nextPassword);
    await profile.click('#auth-form button');
    await profile.waitForSelector('.history-order');
    assert.equal(await profile.textContent('#profile-name'), 'Анна');
    assert.match(await profile.textContent('.history-order'), /Отменён/);
    assert.equal(await cart(), before);
    assert.deepEqual(errors, []);

    // Проверяем переход между страницами при поступлении нового заказа.
    const create = qty => post('orders', {...order, request_id: randomUUID(), items: [{id: 1, qty}]});
    for (let qty = 3; qty <= 13; qty++) assert.equal((await create(qty)).status(), 201);
    await profile.reload();
    const rows = profile.locator('.history-order');
    await rows.nth(4).waitFor();
    assert.equal(await rows.count(), 5);
    assert.equal((await create(14)).status(), 201);
    await profile.click('#more-orders');
    await rows.nth(9).waitFor();
    assert.equal(await rows.count(), 10);
    profile.once('dialog', dialog => dialog.accept());
    await rows.nth(8).locator('button').click();
    await rows.nth(8).filter({hasText: 'Отменён'}).waitFor();
    await profile.click('#more-orders');
    await rows.nth(11).waitFor();
    const ids = await profile.locator('.history-order h3').allTextContents();
    assert.equal(new Set(ids).size, 12);
    assert.equal(await profile.isVisible('#more-orders'), false);
    for (const width of widths) {
        await profile.setViewportSize({width, height: 800});
        await noOverflow();
    }
    await profile.reload();
    await rows.first().filter({hasText: '14 шт.'}).waitFor();
});

test('Карточки, категории и адаптивная сетка', async t => {
    const {context, errors} = await openStore(t);
    const page = await context.newPage();
    for (const suffix of ['', '?id=', '?id=0', '?id=-1', '?id=1.5', '?id=x', '?id=1&id=2', '?id=999']) {
        await page.goto('/product.html' + suffix);
        await page.getByRole('heading', {name: 'Товар не найден'}).waitFor();
        assert.equal(await page.isVisible('.product-actions'), false);
        assert.equal(await page.getAttribute('.back-button:visible', 'href'), 'catalog.html');
    }
    await page.goto('/');
    await page.waitForSelector('.product-card');
    assert.equal(await page.locator('.product-card').count(), 6);
    for (const category of ['machines', 'accessories']) {
        await page.click('.category-card a[href$="=' + category + '"]');
        await page.waitForSelector('.product-card');
        assert.equal(await page.inputValue('#category'), category);
        assert(await page.locator('.product-card').evaluateAll((cards, cat) =>
            cards.every(card => card.dataset.category === cat), category));
        await page.goto('/');
    }
    for (const path of ['/', '/catalog.html', '/product.html?id=1']) {
        await page.goto(path);
        await page.waitForSelector('.product-card, .buy-button');
        for (const width of widths) {
            await page.setViewportSize({width, height: 800});
            const [size, columns] = await page.evaluate(() => {
                const grid = document.querySelector('.product-grid');
                return [document.documentElement.scrollWidth,
                    grid && getComputedStyle(grid).gridTemplateColumns.split(' ').length];
            });
            assert.equal(size, width, path + ' при ' + width);
            if (columns) assert.equal(columns, width <= 414 ? 1 : width <= 1000 ? 2 : 4);
        }
    }
    assert.deepEqual(errors, []);
});

test('Поиск, порядок ответов, пагинация и курсы валют', async t => {
    const {context, errors} = await openStore(t);
    const page = await context.newPage();
    const currency = page.locator('#currency');
    const cards = page.locator('.product-card');
    const rates = {Date: '2026-12-15', Valute: {USD: {Value: 90, Nominal: 1}, EUR: {Value: 100, Nominal: 1}}};
    const rateUrl = '**/daily_json.js';
    let delayed;
    await page.route(rateUrl, route => { delayed = route; });
    await page.goto('/catalog.html');
    await cards.first().waitFor();
    assert.deepEqual(await page.evaluate(() => [
        productMatchesQuery('Блочный тренажёр TESTRO C1', ' ТРЕНАЖЕР '),
        productMatchesQuery('Чугунная гиря TESTRO 24 кг', 'тренажёр'),
        productMatchesQuery('е', 'Ё'), productMatchesQuery('ABC', ' ')
    ]), [true, false, true, true]);
    assert(await currency.isDisabled());
    assert.equal(await currency.inputValue(), 'RUB');
    await delayed.abort();
    await page.waitForSelector('#currency-status:text("рублях")');
    for (const value of [0, '90', 90]) {
        await page.route(rateUrl, route => route.fulfill({json: {
            ...rates, Valute: {...rates.Valute, USD: {Value: value, Nominal: 1}}
        }}), {times: 1});
        await page.click('#currency-retry');
        await page.waitForSelector('#currency-retry:enabled');
        assert.equal(await currency.isDisabled(), value !== 90);
        assert.equal(await currency.inputValue(), 'RUB');
    }
    for (const selector of ['#currency', '#category', '#sort']) {
        assert.match(await page.locator(selector).evaluate(el => getComputedStyle(el).backgroundPosition), /24px/);
    }
    await currency.selectOption('USD');
    for (const count of [6, 12, 15]) {
        if (count > 6) await page.click('#more-products');
        assert.equal(await cards.count(), count);
    }
    assert.equal(await page.isVisible('#more-products'), false);
    assert((await page.locator('.product-price').allTextContents()).every(price => price.includes('$')));
    await page.selectOption('#sort', 'price-asc');
    assert.equal(await cards.count(), 6);
    const prices = await cards.evaluateAll(list => list.map(card => Number(card.dataset.price)));
    assert.deepEqual(prices, [...prices].sort((a, b) => a - b));
    await page.click('#more-products');
    await page.selectOption('#category', 'machines');
    assert.equal(await cards.count(), 1);
    await page.selectOption('#category', 'all');
    assert.equal(await cards.count(), 6);
    // Задерживаем ответ на первый запрос до появления второго результата.
    let release;
    const held = new Promise(resolve => { release = resolve; });
    await page.route('**/api/products?q=24', route => { release(route); }, {times: 1});
    await page.fill('#search', '24');
    const old = await held;
    await page.fill('#search', 'тренажер');
    await page.waitForSelector('.product-card[data-category=machines]');
    const done = page.waitForEvent('requestfinished', req => req === old.request());
    await old.continue();
    await done;
    await page.waitForLoadState('networkidle');
    assert.equal(await cards.count(), 1);
    await currency.selectOption('EUR');
    assert.match(await page.textContent('.product-price'), /€/);
    await page.fill('#search', '');
    await cards.nth(5).waitFor();
    assert.equal(await cards.count(), 6);
    assert.deepEqual(errors, []);
});
