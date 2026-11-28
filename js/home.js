async function showPopularProducts() {
    const status = document.querySelector('#products-status');
    try {
        const products = await api('products');
        document.querySelector('.popular .product-grid').append(...products.slice(0, 6).map(productCard));
        status.textContent = '';
    } catch (error) {
        status.textContent = error.message;
    }
}

showPopularProducts();
