const search = document.querySelector('#search');
const category = document.querySelector('#category');
const sort = document.querySelector('#sort');
const grid = document.querySelector('.catalog .product-grid');
const productsStatus = document.querySelector('#products-status');
const currency = document.querySelector('#currency');
const currencyStatus = document.querySelector('#currency-status');
const retry = document.querySelector('#currency-retry');
let cards = [];
let rates;
let loadingRates = false;

const initialCategory = new URLSearchParams(location.search).get('category');
if ([...category.options].some(option => option.value === initialCategory)) {
    category.value = initialCategory;
}

function filter() {
    const query = search.value.trim().toLowerCase();
    const list = cards.filter(card => card.querySelector('h3').textContent.toLowerCase().includes(query)
        && (category.value === 'all' || card.dataset.category === category.value));
    if (sort.value === 'price-asc') list.sort((a, b) => a.dataset.price - b.dataset.price);
    if (sort.value === 'price-desc') list.sort((a, b) => b.dataset.price - a.dataset.price);
    if (sort.value === 'name') list.sort((a, b) =>
        a.querySelector('h3').textContent.localeCompare(b.querySelector('h3').textContent, 'ru'));
    grid.replaceChildren(...list);
    document.querySelector('#product-count').textContent = list.length;
    document.querySelector('#no-products').hidden = list.length !== 0 || !!productsStatus.textContent;
}

function showPrices() {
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
    retry.disabled = true;
    currencyStatus.textContent = 'Загрузка курса…';
    try {
        const response = await fetch('https://www.cbr-xml-daily.ru/daily_json.js', {
            cache: 'no-store', signal: AbortSignal.timeout(10000)
        });
        if (!response.ok) throw new Error('Ошибка загрузки курса');
        const data = await response.json();
        rates = Object.fromEntries(['USD', 'EUR'].map(code =>
            [code, data.Valute[code].Value / data.Valute[code].Nominal]));
        if (!Object.values(rates).every(value => Number.isFinite(value) && value > 0)) {
            throw new Error('Некорректный курс');
        }
        currencyStatus.textContent = 'Курс ЦБ РФ: ' + new Date(data.Date).toLocaleDateString('ru-RU');
    } catch {
        rates = null;
        currency.value = 'RUB';
        currencyStatus.textContent = 'Не удалось загрузить курс. Цены в рублях.';
    } finally {
        loadingRates = false;
        retry.disabled = false;
        showPrices();
    }
}

async function showCatalog() {
    try {
        cards = (await api('products')).map(productCard);
        productsStatus.textContent = '';
        showPrices();
        filter();
    } catch (error) {
        productsStatus.textContent = error.message;
    }
}

search.addEventListener('input', filter);
category.addEventListener('change', filter);
sort.addEventListener('change', filter);
currency.addEventListener('change', () => {
    if (currency.value !== 'RUB' && !rates) loadRates();
    else showPrices();
});
retry.addEventListener('click', loadRates);
loadRates();
showCatalog();
