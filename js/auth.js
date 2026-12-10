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
        const result = await api(action, data);
        if (action === 'register') {
            sessionStorage.setItem('testro-registration', JSON.stringify({
                token: result.token,
                email: result.email,
                resendAt: Date.now() + result.retry_after * 1000
            }));
            location.replace('verify.html' + nextQuery);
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
