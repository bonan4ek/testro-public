for (const form of document.querySelectorAll('#order-form, #feedback-form')) {
    const isOrder = form.id === 'order-form';
    const button = document.querySelector('button[form="' + form.id + '"]');
    const status = document.querySelector(isOrder ? '#order-status' : '#feedback-status');
    const fields = [...form.querySelectorAll('input:not([type="radio"]), select, textarea')];
    const accountNote = isOrder ? document.querySelector('#order-account') : null;
    const retryOrder = isOrder ? document.querySelector('#order-retry') : null;
    let accountId;
    let autoName = '';
    let profileRequest = 0;

    function showError(field, message) {
        const errorId = field.id + '-error';
        let error = document.getElementById(errorId);
        if (!error && message) {
            error = document.createElement('span');
            error.id = errorId;
            error.className = 'field-error';
            (field.closest('.agreement') || field).after(error);
        }
        if (error) {
            error.textContent = message;
            error.hidden = !message;
        }
        if (message) {
            field.setAttribute('aria-invalid', 'true');
            field.setAttribute('aria-describedby', errorId);
        } else {
            field.removeAttribute('aria-invalid');
            field.removeAttribute('aria-describedby');
        }
        return !message;
    }

    function phoneDigits(value) {
        const digits = value.replace(/\D/g, '');
        if (/^9\d{9}$/.test(digits)) return '7' + digits;
        return digits.replace(/^8(?=\d{10}$)/, '7');
    }

    function validate(field) {
        const value = field.value.trim();
        let message = '';
        if (field.required && (field.type === 'checkbox' ? !field.checked : !value)) {
            message = 'Заполните обязательное поле.';
            if (field.name === 'agreement') message = 'Подтвердите согласие на обработку данных.';
            if (field.name === 'city') message = 'Укажите город доставки.';
            if (field.name === 'address') message = 'Укажите адрес доставки.';
        } else if (field.type === 'email' && value && field.validity.typeMismatch) {
            message = 'Введите корректный email.';
        } else if (field.type === 'tel' && value && !/^7\d{10}$/.test(phoneDigits(value))) {
            message = 'Введите российский номер телефона.';
        } else if (field.name === 'message' && value.length < 10) {
            message = 'Введите не менее 10 символов.';
        }
        return showError(field, message);
    }

    for (const field of fields) {
        if (!field.id) field.id = form.id + '-' + field.name;
        field.addEventListener('blur', () => {
            if (field.disabled) return;
            if (field.type === 'tel') {
                // Форматируем после ввода, чтобы не мешать редактированию номера.
                const digits = phoneDigits(field.value);
                if (/^7\d{10}$/.test(digits)) {
                    field.value = digits.replace(/^7(\d{3})(\d{3})(\d{2})(\d{2})$/, '+7 ($1) $2-$3-$4');
                }
            }
            validate(field);
        });
    }

    function syncDeliveryFields() {
        const pickup = form.querySelector('[name="delivery"]:checked').value === 'pickup';
        for (const field of [form.elements.city, form.elements.address]) {
            field.disabled = pickup;
            field.required = !pickup;
            field.closest('.form-group').hidden = pickup;
            if (pickup) showError(field, '');
        }
    }

    function setOrderAccount(user) {
        // При смене аккаунта не оставляем чужие контакты в форме.
        if (accountId && accountId !== user?.id) {
            form.reset();
            autoName = '';
            retryOrder.hidden = true;
            fields.forEach(field => showError(field, ''));
            syncDeliveryFields();
            status.textContent = '';
        }
        accountId = user?.id;
        form.elements.email.value = user?.email || '';
        accountNote.hidden = Boolean(user);
        // Обновляем автоподстановку, сохраняя введённое вручную имя получателя.
        const firstName = form.elements.firstName;
        if (user && (!firstName.value.trim() || firstName.value === autoName)) {
            autoName = user.name;
            firstName.value = autoName;
            showError(form.elements.firstName, '');
        }
    }

    async function loadOrderProfile(recover = true) {
        const request = ++profileRequest;
        try {
            const user = await api('profile');
            if (request !== profileRequest) return;
            setOrderAccount(user);
            if (recover && !button.disabled && readCartState().pending[user.id]) await processOrder();
        } catch (error) {
            if (request !== profileRequest) return;
            if (error.status === 401) setOrderAccount(null);
            else {
                status.textContent = error.message;
                retryOrder.hidden = false;
            }
        }
    }

    async function processOrder(values, confirmRecovery = false) {
        const owner = accountId;
        button.disabled = true;
        retryOrder.hidden = true;
        status.textContent = values ? 'Сохранение…' : 'Проверяем заказ…';
        try {
            const result = await checkout(owner, values, confirmRecovery);
            if (owner !== accountId) return;
            if (!result) {
                status.textContent = 'Сохранённый заказ не найден. Проверьте данные и подтвердите заказ.';
            } else if (result.status === 'Отменён') {
                status.textContent = 'Заказ №' + result.id + ' отменён. Обновление корзины завершено.';
            } else {
                status.textContent = 'Заказ №' + result.id + ' оформлен. Сумма: ' + money(result.total) + '.';
            }
        } catch (error) {
            if (owner !== accountId) return;
            if (error.status === 401) setOrderAccount(null);
            status.textContent = error.message;
            retryOrder.hidden = error.status === 401 || error.status === 422;
        } finally {
            button.disabled = false;
            await cartReady;
            if (cartProducts.size) cartStatus.textContent = '';
            updateCartBadge();
            renderCart();
        }
    }

    for (const eventName of ['input', 'change']) {
        form.addEventListener(eventName, event => {
            const field = event.target;
            status.textContent = '';
            if (isOrder && field.name === 'delivery' && eventName === 'change') syncDeliveryFields();
            if (field.getAttribute('aria-invalid') === 'true') validate(field);
        });
    }

    form.addEventListener('submit', async event => {
        event.preventDefault();
        if (button.disabled) return;
        const invalid = fields.filter(field => !field.disabled && !validate(field));
        if (invalid.length) {
            status.textContent = 'Исправьте ошибки в форме.';
            invalid[0].focus();
            return;
        }
        if (isOrder && !accountId) {
            // Ниже processOrder сам проверит незавершённый заказ. Не обрабатываем
            // остаток корзины второй раз в рамках одного нажатия.
            await loadOrderProfile(false);
            if (!accountId || button.disabled) return;
        }
        const values = Object.fromEntries(new FormData(form));
        values.agreement = form.elements.agreement.checked;
        if (isOrder) {
            await processOrder(values);
            return;
        }
        button.disabled = true;
        status.textContent = 'Сохранение…';
        try {
            const result = await api('feedback', values);
            form.reset();
            status.textContent = 'Обращение №' + result.id + ' сохранено.';
        } catch (error) {
            status.textContent = error.message;
        } finally {
            button.disabled = false;
        }
    });

    // Форма становится доступной только после подключения проверки и отмены отправки.
    if (isOrder) {
        syncDeliveryFields();
        retryOrder.addEventListener('click', async () => {
            if (!accountId) await loadOrderProfile();
            else if (!button.disabled) await processOrder(null, true);
        });
        loadOrderProfile();
        if ('BroadcastChannel' in window) {
            const updates = new BroadcastChannel('testro-profile');
            updates.onmessage = event => {
                // Отмена в кабинете сама по себе не запускает очистку корзины.
                if (event.data !== 'orders') loadOrderProfile(false);
            };
        }
        window.addEventListener('pageshow', event => {
            if (event.persisted) loadOrderProfile();
        });
        document.addEventListener('visibilitychange', () => {
            if (!document.hidden) loadOrderProfile();
        });
    }
    else document.querySelector('#feedback-unavailable').hidden = true;
    status.textContent = '';
    form.noValidate = true;
    form.removeAttribute('inert');
    button.type = 'submit';
    button.disabled = false;
}
