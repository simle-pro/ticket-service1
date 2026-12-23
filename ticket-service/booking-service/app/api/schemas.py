from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.models import BookingStatus, Confirmation, SeatStatus


class SeatOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: SeatStatus


class BookingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    seat_id: int
    film_id: int = Field(default=1, exclude_if=lambda value: value == 1)
    status: BookingStatus
    expires_at: datetime


class CheckoutOut(BookingOut):
    payment_code: str = Field(repr=False)


class InternalBookingOut(BookingOut):
    requires_code: bool = Field(default=False, exclude_if=lambda value: not value)


class AdminBookingOut(BookingOut):
    created_at: datetime
    paid_payment_id: str | None
    paid_at: datetime | None
    valid_until: datetime | None
    refund_payment_id: str | None
    cancelled_at: datetime | None


class BookingDetailsOut(AdminBookingOut):
    payment_code: str | None = Field(default=None, repr=False, exclude_if=lambda code: code is None)


class VerifyCodeBody(BaseModel):
    code: str = Field(default="", repr=False)

    @field_validator("code", mode="before")
    @classmethod
    def require_string(cls, value: object) -> str:
        return value if isinstance(value, str) else ""


class CancelBody(BaseModel):
    # None: no time limit (admin). Otherwise a paid booking is cancelled
    # only this long after payment.
    window_seconds: int | None = Field(default=None, strict=True, ge=0, le=2_147_483_647)


class CancelOut(BaseModel):
    result: str
    status: BookingStatus
    payment_id: str | None


class ReserveBody(BaseModel):
    seat_id: int = Field(strict=True)
    film_id: int = Field(default=1, strict=True, ge=1, le=4)


class CheckoutBody(ReserveBody):
    replace_id: UUID | None = None


class PaymentBody(BaseModel):
    payment_id: str

    @field_validator("payment_id")
    @classmethod
    def validate_payment_id(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("Invalid payment ID")
        return value


class ResetBody(BaseModel):
    seats: int = Field(strict=True, gt=0, le=2_147_483_647)
    hold_seconds: int = Field(strict=True, gt=0, le=2_147_483_647)


class ConfirmationOut(BaseModel):
    result: Confirmation
