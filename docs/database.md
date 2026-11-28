# Схема базы данных TESTRO

```mermaid
erDiagram
    users ||--o{ sessions : "открывает"
    users ||--o{ orders : "оформляет"
    orders ||--|{ order_items : "содержит"
    products ||--o{ order_items : "входит в"
    users {
        INTEGER id PK
        TEXT email UK
        TEXT password_hash
    }
    sessions {
        TEXT token_hash PK
        INTEGER user_id FK
        INTEGER expires_at
    }
    orders {
        INTEGER id PK
        INTEGER user_id FK
        TEXT request_id
        INTEGER total
    }
    order_items {
        INTEGER order_id PK, FK
        INTEGER product_id PK, FK
        INTEGER quantity
        INTEGER unit_price
    }
    products {
        INTEGER id PK
        INTEGER price
        TEXT specs
    }
    feedback {
        INTEGER id PK
        TEXT email
        TEXT message
    }
```

Обращение может отправить гость, поэтому `feedback` хранит его контакты и не зависит от существования аккаунта. Заказ содержит хотя бы одну позицию, это проверяется сервером при оформлении. `orders.request_id` вместе с `user_id` защищает от дублирования заказа при повторе запроса.

[Полный список полей](../README.md#база-данных) · [SQL-схема](../server/schema.sql)
