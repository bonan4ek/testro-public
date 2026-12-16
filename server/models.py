import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator, model_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, max_length=24)]


def normalize_phone(value: str) -> str:
    if not re.fullmatch(r"[+0-9 ()-]+", value):
        raise ValueError("Введите российский номер телефона.")
    digits = re.sub(r"[^0-9]", "", value)
    if re.fullmatch(r"9[0-9]{9}", digits):
        return "+7" + digits
    if re.fullmatch(r"[78][0-9]{10}", digits):
        return "+7" + digits[1:]
    raise ValueError("Введите российский номер телефона.")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    email: EmailStr
    password: Password


class Register(Login):
    name: Name
    password_confirmation: Password

    @model_validator(mode="after")
    def passwords_match(self):
        if self.password != self.password_confirmation:
            raise ValueError("Пароли не совпадают.")
        return self


class ProfileName(Input):
    name: Name


class PasswordChange(Input):
    current_password: Password
    new_password: Password
    new_password_confirmation: Password

    @model_validator(mode="after")
    def passwords_match(self):
        if self.new_password != self.new_password_confirmation:
            raise ValueError("Новый пароль и подтверждение не совпадают.")
        return self


class Item(Input):
    id: Annotated[int, Field(strict=True, ge=1, le=2147483647)]
    qty: Annotated[int, Field(strict=True, ge=1, le=99)]


class Order(Input):
    request_id: UUID
    items: list[Item] = Field(min_length=1, max_length=100)
    firstName: Name
    lastName: Name
    phone: Phone
    email: EmailStr
    city: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    delivery: Literal["courier", "pickup", "transport"]
    payment: Literal["card", "receipt"]
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1500)] = ""
    agreement: Literal[True]

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, value):
        return normalize_phone(value)

    @model_validator(mode="after")
    def delivery_fields(self):
        if self.delivery != "pickup" and not (self.city and self.address):
            raise ValueError("Укажите город и адрес доставки.")
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError("Один товар должен быть указан одной позицией.")
        return self


class Feedback(Input):
    name: Name
    email: EmailStr
    phone: Phone = ""
    topic: Literal["equipment", "order", "delivery", "warranty", "cooperation", "other"]
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=3000)]
    agreement: Literal[True]

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, value):
        return normalize_phone(value) if value else ""
