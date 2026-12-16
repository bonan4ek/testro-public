const authForm = document.querySelector('#auth-form');
const authStatus = document.querySelector('#auth-status');
const authButton = authForm.querySelector('button');
const action = authForm.dataset.action;
const query = new URLSearchParams(location.search);
const orderReturn = query.get('next') === 'order';
const nextQuery = orderReturn ? '?next=order' : '';
const switchLink = document.querySelector('#auth-switch a');
switchLink.href += nextQuery;
authStatus.textContent = action === 'login' && query.has('registered')
    ? 'Аккаунт создан. Войдите с вашими данными.' : '';
if (action === 'login' && query.has('passwordChanged')) {
    authStatus.textContent = 'Пароль изменён. Войдите заново с новым паролем.';
}

authForm.addEventListener('submit', async event => {
    event.preventDefault();
    if (authButton.disabled) return;
    const data = Object.fromEntries(new FormData(authForm));
    if (action === 'register' && data.password !== data.password_confirmation) {
        authStatus.textContent = 'Пароли не совпадают.';
        authForm.elements.password_confirmation.focus();
        return;
    }
    authButton.disabled = true;
    authStatus.textContent = 'Подождите…';
    try {
        await api(action, data);
        if (action === 'register') {
            location.replace('login.html?registered=1' + (orderReturn ? '&next=order' : ''));
        } else {
            location.replace(orderReturn ? 'order.html' : 'profile.html');
        }
    } catch (error) {
        authStatus.textContent = error.message;
        authButton.disabled = false;
    }
});

authForm.removeAttribute('inert');
authButton.type = 'submit';
authButton.disabled = false;
