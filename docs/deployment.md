# Подготовка TESTRO к размещению

Инструкция описывает развёртывание TESTRO с отдельным постоянным томом SQLite.

## Площадки

| Вариант | Docker, SQLite и HTTPS |
|---|---|
| Oracle Cloud Always Free | На Linux-VM можно установить Docker и Compose, хранить том SQLite на постоянном блочном диске и настроить HTTPS через Caddy. В домашнем регионе в Always Free входит до 200 ГБ для загрузочных и блочных дисков суммарно. Проверьте доступность подходящей VM и условия простоя до выбора площадки. [Ресурсы Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) |
| Azure for Students | Студенческая подписка даёт 100 долларов кредита на 12 месяцев при подтверждении статуса, без карты при регистрации. В пределах кредита можно использовать Linux-VM с Docker и управляемым диском для тома SQLite. HTTPS на VM настраивается через прокси. Стоимость VM, диска и сети нужно оценить на весь срок проверки. [Условия Azure for Students](https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p/) |
| Railway Free | Поддерживает Dockerfile, публичный домен с автоматическим TLS и один постоянный том 0,5 ГБ. Доступен 1 доллар ресурсов в месяц, после исчерпания сервис останавливается до следующего периода. Запуск с томом описан ниже. [Тариф](https://docs.railway.com/pricing/free-plan) · [Dockerfile](https://docs.railway.com/builds/dockerfiles) · [Тома](https://docs.railway.com/volumes) · [TLS](https://docs.railway.com/networking/public-networking) |
| Render Free | Docker и управляемый HTTPS доступны. Постоянный диск недоступен на бесплатном веб-сервисе, поэтому для текущей SQLite-конфигурации вариант не подходит. [Ограничения тарифа](https://render.com/docs/free) · [Docker](https://render.com/hosting/docker) |

Для TESTRO с SQLite и непривилегированным контейнером предпочтительна Always Free VM, если она доступна. Студенческая VM подходит на период, который покрывается кредитом. Для HTTPS на VM нужен домен, указывающий на неё, и доступ прокси к портам 80 и 443 для стандартной настройки Caddy. [Автоматический HTTPS в Caddy](https://caddyserver.com/docs/automatic-https)

## Railway с постоянным томом

Сохраните том `testro-volume` с путём монтирования `/app/data`. В настройках сервиса оставьте Start Command пустым, чтобы использовать `CMD` образа. В Variables добавьте следующие значения и примените изменения в Railway.

| Переменная | Значение |
|---|---|
| `RAILWAY_RUN_UID` | `0` |
| `TESTRO_DB_PATH` | `/app/data/testro.sqlite3` |
| `TESTRO_PUBLIC_ORIGIN` | `https://${{RAILWAY_PUBLIC_DOMAIN}}` |
| `TESTRO_SECURE_COOKIE` | `1` |
| `PORT` | `8000` |

Привяжите существующий публичный домен к порту `8000` и задайте Healthcheck Path равным `/healthz`. Railway подставляет `RAILWAY_PUBLIC_DOMAIN` и `RAILWAY_VOLUME_MOUNT_PATH` автоматически. Если пользователи заходят через другой подключённый домен, задайте `TESTRO_PUBLIC_ORIGIN` равным его HTTPS-адресу без пути. [Переменные Railway](https://docs.railway.com/variables) · [Healthchecks](https://docs.railway.com/deployments/healthchecks)

Railway монтирует том при старте от `root`, а каталог из образа скрывается за томом. Стартовый модуль меняет владельца каталога и существующих файлов базы, журнала, WAL и SHM на `10001:10001`. Содержимое базы остаётся на томе. После подготовки модуль сбрасывает привилегии и запускает Uvicorn. В обычном Docker Compose контейнер стартует сразу с UID `10001`, как и раньше. [Права на тома Railway](https://docs.railway.com/volumes#permissions)

## Проверка после разрешённой публикации

1. Храните SQLite на постоянном диске, запускайте один экземпляр приложения и делайте резервные копии БД вне публичного репозитория.
2. Для VM оставьте порт Compose локальным, направьте HTTPS-прокси на него и задайте `TESTRO_PUBLIC_ORIGIN` равным публичному HTTPS-адресу. Проверьте действительность сертификата.
3. Проверьте `/healthz`, девять страниц, 15 товаров, Swagger, регистрацию с подтверждением почты, вход, защищённую cookie и отказ при чужом Origin. Для регистрации передайте настройки SMTP из [README](../README.md#переменные-окружения) через окружение сервиса.
4. Создайте демонстрационный заказ, пересоздайте контейнер с прежним томом, снова войдите и проверьте его номер в истории.
5. Добавьте подтверждённый внешний адрес в README. Для отчёта сохраните сборку, состояние контейнера, работу приложения по HTTPS и историю после пересоздания. Используйте вымышленные данные и снимки без паролей, cookie и ключей.

Пример блока Caddy для VM с Compose на порту 8000. Замените домен на фактический и укажите тот же origin в переменных окружения контейнера.

```caddyfile
testro.example.com {
    reverse_proxy 127.0.0.1:8000
}
```
