const search = document.querySelector('#search');
const category = document.querySelector('#category');
const sort = document.querySelector('#sort');
const grid = document.querySelector('.catalog .product-grid');
const productsStatus = document.querySelector('#products-status');
const currency = document.querySelector('#currency');
const currencyStatus = document.querySelector('#currency-status');
const retry = document.querySelector('#currency-retry');
const moreProducts = document.querySelector('#more-products');
let visibleCount = 6;
let searchRequest = 0;
let cards = [];
let rates;
let loadingRates = false;

const initialCategory = new URLSearchParams(location.search).get('category');
if ([...category.options].some(option => option.value === initialCategory)) {
    category.value = initialCategory;
}

function productMatchesQuery(name, query) {
    const normalize = text => text.toLowerCase().replaceAll('ё', 'е');
    return normalize(name).includes(normalize(query.trim()));
}

function filter(count = 6) {
    visibleCount = count;
    const list = cards.filter(card => productMatchesQuery(card.querySelector('h3').textContent, search.value)
        && (category.value === 'all' || card.dataset.category === category.value));
    if (sort.value === 'price-asc') list.sort((a, b) => a.dataset.price - b.dataset.price);
    if (sort.value === 'price-desc') list.sort((a, b) => b.dataset.price - a.dataset.price);
    if (sort.value === 'name') list.sort((a, b) =>
        a.querySelector('h3').textContent.localeCompare(b.querySelector('h3').textContent, 'ru'));
    grid.replaceChildren(...list.slice(0, visibleCount));
    moreProducts.hidden = visibleCount >= list.length;
    document.querySelector('#product-count').textContent = list.length;
    document.querySelector('#no-products').hidden = list.length !== 0 || !!productsStatus.textContent;
}

function showPrices() {
    if (!rates) currency.value = 'RUB';
    const code = currency.value;
    const formatter = code === 'RUB' || !rates ? null
        : new Intl.NumberFormat('ru-RU', {style: 'currency', currency: code});
    for (const card of cards) {
        const price = Number(card.dataset.price);
        card.querySelector('.product-price').textContent = formatter
            ? formatter.format(price / rates[code]) : money(price);
    }
}

async function loadRates() {
    if (loadingRates) return;
    loadingRates = true;
    rates = null;
    currency.disabled = true;
    showPrices();
    retry.disabled = true;
    currencyStatus.textContent = 'Загрузка курса…';
    try {
        const response = await fetch('https://www.cbr-xml-daily.ru/daily_json.js', {
            cache: 'no-store', signal: AbortSignal.timeout(10000)
        });
        if (!response.ok) throw new Error('Ошибка загрузки курса');
        const data = await response.json();
        if (typeof data.Date !== 'string' || !Number.isFinite(Date.parse(data.Date))) throw new Error();
        rates = {};
        for (const code of ['USD', 'EUR']) {
            const {Value, Nominal} = data.Valute[code];
            if (!Number.isFinite(Value) || Value <= 0 || !Number.isSafeInteger(Nominal) || Nominal <= 0
                || !Number.isFinite(1 / (Value / Nominal))) throw new Error('Некорректный курс');
            rates[code] = Value / Nominal;
        }
        currencyStatus.textContent = 'Курс ЦБ РФ: ' + new Date(data.Date).toLocaleDateString('ru-RU');
    } catch {
        rates = null;
        currency.value = 'RUB';
        currencyStatus.textContent = 'Не удалось загрузить курс. Цены в рублях.';
    } finally {
        loadingRates = false;
        currency.disabled = !rates;
        retry.disabled = false;
        showPrices();
    }
}

async function showCatalog() {
    const request = ++searchRequest;
    const query = search.value.trim();
    productsStatus.textContent = 'Загрузка товаров…';
    cards = [];
    filter();
    try {
        const products = await api(query ? 'products?q=' + encodeURIComponent(query) : 'products');
        // Запоздалый ответ предыдущего поиска не должен заменить текущую выдачу.
        if (request !== searchRequest) return;
        cards = products.map(productCard);
        productsStatus.textContent = '';
        showPrices();
        filter();
    } catch (error) {
        if (request === searchRequest) productsStatus.textContent = error.message;
    }
}

search.addEventListener('input', showCatalog);
category.addEventListener('change', () => filter());
sort.addEventListener('change', () => filter());
moreProducts.addEventListener('click', () => filter(visibleCount + 6));
currency.addEventListener('change', showPrices);
window.addEventListener('pageshow', showPrices);
retry.addEventListener('click', loadRates);
loadRates();
showCatalog();
