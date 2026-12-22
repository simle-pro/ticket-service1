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
    status: BookingStatus
    expires_at: datetime


class AdminBookingOut(BookingOut):
    created_at: datetime
    paid_payment_id: str | None
    paid_at: datetime | None
    valid_until: datetime | None


class ReserveBody(BaseModel):
    seat_id: int = Field(strict=True)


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
