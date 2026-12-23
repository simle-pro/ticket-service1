from secrets import compare_digest
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from app.api.schemas import (
    AdminBookingOut,
    BookingDetailsOut,
    BookingOut,
    CancelBody,
    CancelOut,
    CheckoutBody,
    CheckoutOut,
    ConfirmationOut,
    InternalBookingOut,
    PaymentBody,
    ReserveBody,
    ResetBody,
    SeatOut,
    VerifyCodeBody,
)
from app.application.errors import NotFound
from app.application.service import BookingService
from app.domain.models import Booking, CancelOutcome, CodeCheck, Seat
from app.infrastructure.race import RaceBusy, RaceResult, run_race


def require_team_token(
    request: Request, x_team_token: Annotated[str | None, Header()] = None
) -> None:
    if x_team_token is None or not compare_digest(
        request.app.state.team_token, x_team_token.encode()
    ):
        raise HTTPException(status_code=401, detail="Invalid team token")


def get_service(request: Request) -> BookingService:
    return cast(BookingService, request.app.state.service)


def parse_id(booking_id: str) -> UUID:
    try:
        return UUID(booking_id)
    except ValueError as exc:
        raise NotFound("Booking not found") from exc


Service = Annotated[BookingService, Depends(get_service)]
BookingId = Annotated[UUID, Depends(parse_id)]
public = APIRouter()
protected = APIRouter(dependencies=[Depends(require_team_token)])


@public.get("/health", include_in_schema=False)
async def health(request: Request) -> dict[str, str]:
    await request.app.state.pool.fetchval("SELECT 1", timeout=2)
    return {"status": "ok"}


@public.get("/seats", response_model=list[SeatOut])
async def seats(service: Service, film_id: Annotated[int, Query(ge=1, le=4)] = 1) -> list[Seat]:
    return await service.seats(film_id)


@public.post("/bookings", status_code=201, response_model=BookingOut)
async def reserve(body: ReserveBody, service: Service) -> Booking:
    return await service.reserve(body.seat_id, body.film_id)


@protected.post("/internal/bookings", status_code=201, response_model=CheckoutOut)
async def reserve_for_checkout(body: CheckoutBody, service: Service) -> Booking:
    return await service.reserve(
        body.seat_id, body.film_id, checkout=True, replace_id=body.replace_id
    )


@protected.post("/internal/bookings/{booking_id}/release", response_model=BookingOut)
async def release_selection(booking_id: BookingId, service: Service) -> Booking:
    return await service.release_selection(booking_id)


@protected.get("/internal/bookings", response_model=list[AdminBookingOut])
async def recent_bookings(
    service: Service, limit: Annotated[int, Query(ge=1, le=1000)] = 200
) -> list[Booking]:
    return await service.recent(limit)


@public.get("/bookings/{booking_id}", response_model=BookingOut)
@protected.get("/internal/bookings/{booking_id}", response_model=InternalBookingOut)
async def get_booking(booking_id: BookingId, service: Service) -> Booking:
    return await service.get(booking_id)


@protected.post("/internal/bookings/{booking_id}/verify-code")
async def verify_code(
    booking_id: BookingId, body: VerifyCodeBody, service: Service
) -> dict[str, str]:
    result = await service.verify_code(booking_id, body.code)
    if result is CodeCheck.INACTIVE:
        raise HTTPException(409, "Booking is not awaiting a code")
    if result is CodeCheck.LOCKED:
        raise HTTPException(429, "Too many attempts. Try again in 30 seconds")
    if result is CodeCheck.INVALID:
        raise HTTPException(403, "Invalid payment code")
    return {"result": result.value}


@protected.post("/internal/race")
async def race(request: Request, service: Service) -> RaceResult:
    try:
        return await run_race(request.app.state.race_pool, service)
    except RaceBusy as exc:
        raise HTTPException(
            429, "Повторите проверку через 10 секунд", headers={"Retry-After": "10"}
        ) from exc
    except TimeoutError as exc:
        raise HTTPException(503, "Проверка не завершилась за 10 секунд") from exc


@protected.post("/test/reset")
async def reset(body: ResetBody, service: Service) -> dict[str, str]:
    await service.reset(body.seats, body.hold_seconds)
    return {"status": "ok"}


@protected.post("/internal/bookings/{booking_id}/confirm")
async def confirm(booking_id: BookingId, body: PaymentBody, service: Service) -> ConfirmationOut:
    return ConfirmationOut(result=await service.confirm(booking_id, body.payment_id))


@protected.post("/internal/bookings/{booking_id}/mark-refunded")
async def mark_refunded(
    booking_id: BookingId, body: PaymentBody, service: Service
) -> dict[str, str]:
    await service.mark_refunded(booking_id)
    return {"status": "ok"}


@protected.get("/internal/bookings/{booking_id}/details", response_model=BookingDetailsOut)
async def booking_details(booking_id: BookingId, service: Service) -> Booking:
    return await service.get(booking_id)


@protected.post("/internal/bookings/{booking_id}/cancel", response_model=CancelOut)
async def cancel(
    booking_id: BookingId, body: CancelBody, service: Service
) -> CancelOut | JSONResponse:
    booking, outcome = await service.cancel(booking_id, body.window_seconds)
    if outcome is CancelOutcome.TOO_LATE:
        return JSONResponse(
            {"detail": "Cancel window has passed", "reason": outcome.value}, status_code=409
        )
    if outcome is CancelOutcome.NOT_CANCELLABLE:
        return JSONResponse(
            {"detail": f"Booking is {booking.status.value}", "reason": outcome.value},
            status_code=409,
        )
    return CancelOut(
        result=outcome.value, status=booking.status, payment_id=booking.refund_payment_id
    )
