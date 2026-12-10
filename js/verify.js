const verifyForm = document.querySelector('#verify-form');
const verifyStatus = document.querySelector('#verify-status');
const verifyButton = document.querySelector('#verify-submit');
const resendButton = document.querySelector('#verify-resend');
const resendStatus = document.querySelector('#resend-status');
const registerLink = document.querySelector('#verify-register');
const nextOrder = new URLSearchParams(location.search).get('next') === 'order';
registerLink.href = 'register.html' + (nextOrder ? '?next=order' : '');
let registration;
let busy = false;
let codeBlocked = false;

try {
    registration = JSON.parse(sessionStorage.getItem('testro-registration'));
} catch {
    registration = null;
}

function updateButtons() {
    const wait = Math.max(0, Math.ceil((registration.resendAt - Date.now()) / 1000));
    verifyButton.disabled = busy || codeBlocked;
    resendButton.disabled = busy || wait > 0;
    // Таймер виден на странице и связан с кнопкой, без ежесекундных объявлений.
    resendStatus.textContent = wait ? 'Повторная отправка через ' + wait + ' с.' : '';
}

function saveResendTime(seconds) {
    registration.resendAt = Date.now() + seconds * 1000;
    sessionStorage.setItem('testro-registration', JSON.stringify(registration));
}

function showVerificationError(error) {
    verifyStatus.textContent = error.message;
    if (error.status === 404) {
        sessionStorage.removeItem('testro-registration');
        registration = null;
        verifyForm.hidden = true;
        resendStatus.textContent = '';
    }
}

if (registration?.token) {
    document.querySelector('#verify-email').textContent = 'Код отправлен на ' + registration.email + '.';
    verifyStatus.textContent = '';
    verifyForm.hidden = false;
    verifyForm.removeAttribute('inert');
    verifyButton.type = 'submit';
    updateButtons();
    const timer = setInterval(() => {
        if (registration) updateButtons();
        else clearInterval(timer);
    }, 1000);

    verifyForm.addEventListener('submit', async event => {
        event.preventDefault();
        if (verifyButton.disabled) return;
        busy = true;
        updateButtons();
        verifyStatus.textContent = 'Проверяем код…';
        try {
            await api('register/verify', {token: registration.token, code: verifyForm.elements.code.value});
            sessionStorage.removeItem('testro-registration');
            location.replace('login.html?registered=1' + (nextOrder ? '&next=order' : ''));
            return;
        } catch (error) {
            codeBlocked = error.status === 410 || error.status === 429;
            showVerificationError(error);
        }
        busy = false;
        if (registration) updateButtons();
    });

    resendButton.addEventListener('click', async () => {
        if (resendButton.disabled) return;
        busy = true;
        updateButtons();
        verifyStatus.textContent = 'Отправляем письмо…';
        try {
            const result = await api('register/resend', {token: registration.token});
            saveResendTime(result.retry_after);
            codeBlocked = false;
            verifyForm.reset();
            verifyForm.elements.code.focus();
            verifyStatus.textContent = 'Новый код отправлен.';
        } catch (error) {
            if (error.retryAfter) saveResendTime(error.retryAfter);
            showVerificationError(error);
        }
        busy = false;
        if (registration) updateButtons();
    });
} else {
    verifyStatus.textContent = 'Сначала заполните форму регистрации.';
}
