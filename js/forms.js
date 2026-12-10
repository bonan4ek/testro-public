for (const form of document.querySelectorAll('#order-form, #feedback-form')) {
    const isOrder = form.id === 'order-form';
    const button = document.querySelector('button[form="' + form.id + '"]');
    const status = document.querySelector(isOrder ? '#order-status' : '#feedback-status');
    const fields = [...form.querySelectorAll('input:not([type="radio"]), select, textarea')];
    const accountNote = isOrder ? document.querySelector('#order-account') : null;
    let pendingOrder;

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
        } else if (field.type === 'tel' && value &&
            (!/^[+0-9 ()-]+$/.test(value) || !/^7\d{10}$/.test(phoneDigits(value)))) {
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
                if (/^[+0-9 ()-]+$/.test(field.value.trim()) && /^7\d{10}$/.test(digits)) {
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
        const cart = isOrder ? getCart() : [];
        if (isOrder && !cart.length) {
            status.textContent = 'Добавьте товары в корзину.';
            return;
        }
        const values = Object.fromEntries(new FormData(form));
        values.agreement = form.elements.agreement.checked;
        button.disabled = true;
        status.textContent = 'Сохранение…';
        try {
            if (isOrder) {
                values.items = cart.map(({id, qty}) => ({id, qty}));
                // При повторной отправке после сетевой ошибки используем тот же номер запроса.
                const fingerprint = JSON.stringify(values);
                if (pendingOrder?.fingerprint !== fingerprint) {
                    // Случайный UUID нужен и при запуске по HTTP в локальной сети.
                    const bytes = crypto.getRandomValues(new Uint8Array(16));
                    bytes[6] = (bytes[6] & 15) | 64;
                    bytes[8] = (bytes[8] & 63) | 128;
                    const hex = Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
                    pendingOrder = {fingerprint, id: hex.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, '$1-$2-$3-$4-$5')};
                }
                const result = await api('orders', {...values, request_id: pendingOrder.id});
                pendingOrder = null;
                const purchased = new Map(cart.map(row => [row.id, row.qty]));
                const remaining = getCart().map(row => ({
                    id: row.id, qty: row.qty - (purchased.get(row.id) || 0)
                })).filter(row => row.qty > 0);
                const cleared = saveCart(remaining);
                await cartReady;
                if (cleared) renderCart();
                status.textContent = 'Заказ №' + result.id + ' оформлен. Сумма: ' + money(result.total) + '.';
                if (!cleared) status.textContent += ' Не удалось обновить корзину в браузере.';
                accountNote.hidden = true;
            } else {
                const result = await api('feedback', values);
                form.reset();
                status.textContent = 'Обращение №' + result.id + ' сохранено.';
            }
        } catch (error) {
            if (isOrder && error.status === 401) accountNote.hidden = false;
            status.textContent = error.message;
        } finally {
            button.disabled = false;
        }
    });

    // Форма становится доступной только после подключения проверки и отмены отправки.
    if (isOrder) {
        syncDeliveryFields();
        api('profile').catch(error => {
            if (error.status === 401) accountNote.hidden = false;
        });
    }
    else document.querySelector('#feedback-unavailable').hidden = true;
    status.textContent = '';
    form.noValidate = true;
    form.removeAttribute('inert');
    button.type = 'submit';
    button.disabled = false;
}
