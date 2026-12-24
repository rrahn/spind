from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from django.db import IntegrityError, connection, transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import ModelSchema, NinjaAPI, Schema
from ninja.errors import HttpError
from ninja.pagination import paginate
from ninja.security import django_auth
from pydantic import Field, StringConstraints

from .apps import code_systems
from .booking.access_code import AccessCodeNotReady, AccessCodeUnavailable, reveal_access_code
from .booking.class_systems import class_system
from .booking.locker_map import locker_map
from .booking.models import (
    Booking,
    ClassGroup,
    Classroom,
    Floor,
    Hold,
    Locker,
    LockerUnit,
    Pupil,
    School,
    SchoolYear,
    SupportTicket,
    User,
)
from .booking.models.payment_attempt import open_attempts
from .booking.overview import (
    guardian_overview,
    guardian_school,
    selectable_school_years,
)
from .booking.payments import PaymentOutcome, ProviderUnavailable, check_payment, payment_provider, start_checkout
from .booking.services import (
    acquire_hold,
    database_now,
    locker_is_held,
    promote_pupils,
    release_hold,
    verified_guardian,
)

api = NinjaAPI(title="School locker Python API", version="1", urls_namespace="api-v1", auth=django_auth)


@api.exception_handler(ProviderUnavailable)
def payment_service_unavailable(request, exc):
    return api.create_response(
        request, {"detail": "The payment service is not available right now. Please try again in a moment."}, status=503,
    )


class SchoolIn(Schema):
    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(pattern=r"^[a-z0-9-]{1,50}$")


class YearIn(Schema):
    school_id: UUID
    label: str = Field(min_length=1, max_length=30)
    access_starts: date
    access_ends: date
    booking_opens: datetime
    price_cents: int = Field(ge=0)
    currency: str = Field(default="EUR", pattern="^EUR$")


class FloorIn(Schema):
    school_id: UUID
    label: str = Field(min_length=1, max_length=50)
    level: int
    image_path: str = Field(default="", max_length=255, pattern=r"^(?:/assets/[A-Za-z0-9_./-]+)?$")


class RoomIn(Schema):
    floor_id: UUID
    label: str = Field(min_length=1, max_length=50)


class ClassIn(Schema):
    school_year_id: UUID
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    classroom_id: UUID


class UnitIn(Schema):
    floor_id: UUID
    number: int = Field(ge=1)
    x: int = Field(default=0, ge=0)
    y: int = Field(default=0, ge=0)
    width: int = Field(default=1, ge=1)
    height: int = Field(default=1, ge=1)


class LockerIn(Schema):
    unit_id: UUID
    compartment: int = Field(ge=1)
    serviceable: bool = True
    code_system: str = Field(default="", max_length=100)
    lock_ref: str = Field(default="", max_length=100)


class PupilIn(Schema):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    class_id: UUID | None = None


class HoldIn(Schema):
    pupil_id: UUID
    locker_id: UUID


class TicketIn(Schema):
    booking_id: UUID
    message: str = Field(min_length=1, max_length=4000)


class IdOut(Schema):
    id: UUID


class CurrentClassOut(IdOut):
    label: str
    school_year_id: UUID


class ClassOptionOut(IdOut):
    label: str


class PupilClassYearOptionOut(IdOut):
    label: str
    classes: list[ClassOptionOut]


class PupilOut(IdOut):
    school_id: UUID
    first_name: str
    last_name: str
    current_class: CurrentClassOut | None


class HoldOut(IdOut):
    locker_id: UUID = Field(alias="slot.locker_id")
    pupil_id: UUID
    school_year_id: UUID
    class_label: str
    expires_at: datetime
    status: str

    @staticmethod
    def resolve_status(hold):
        if (
            hold.status == Hold.Status.ACTIVE and hold.expires_at <= database_now()
            and not open_attempts().filter(hold=hold).exists()
        ):
            return Hold.Status.EXPIRED
        return hold.status


class CheckoutOut(IdOut):
    status: str
    checkout_url: str
    expires_at: datetime


class PaymentCheckOut(IdOut):
    status: PaymentOutcome
    checkout_url: str
    booking_id: UUID | None


class BookingOut(IdOut):
    locker_id: UUID = Field(alias="slot.locker_id")
    pupil_id: UUID
    school_year_id: UUID
    class_label: str
    status: str
    amount_cents: int
    currency: str


class MapYearOut(IdOut):
    label: str
    price_cents: int
    currency: str


class MapPupilOut(IdOut):
    first_name: str
    class_label: str


class MapFloorOut(IdOut):
    label: str
    level: int
    plan: str


class MapSuggestionOut(Schema):
    unit_id: UUID
    locker_id: UUID
    crossed_floor: bool


class MapRoomOut(IdOut):
    label: str
    floor_id: UUID
    x: int
    y: int
    # Free compartment to preselect for this room (closest on its floor, else the nearest floor).
    suggestion: MapSuggestionOut | None
    # Units on the room's floor, closest first.
    nearby_unit_ids: list[UUID]


class MapCompartmentOut(IdOut):
    compartment: int
    status: Literal["free", "taken", "out_of_service", "held_by_pupil"]


class MapUnitOut(IdOut):
    floor_id: UUID
    number: int
    x: int
    y: int
    compartments: list[MapCompartmentOut]


class MapHoldOut(IdOut):
    locker_id: UUID
    expires_at: datetime
    # SumUp decides this hold's outcome; it can neither be released nor run out until then.
    payment_pending: bool


class LockerMapOut(Schema):
    school_year: MapYearOut
    pupil: MapPupilOut
    classroom_id: UUID
    floors: list[MapFloorOut]
    rooms: list[MapRoomOut]
    units: list[MapUnitOut]
    hold: MapHoldOut | None


class TicketOut(IdOut):
    booking_id: UUID
    message: str
    status: str
    created_at: datetime


class SchoolOut(ModelSchema):
    class Meta:
        model = School
        fields = ["id", "name", "slug"]


class YearOut(ModelSchema):
    class Meta:
        model = SchoolYear
        fields = ["id", "school", "label", "access_starts", "access_ends", "booking_opens", "booking_enabled", "price_cents", "currency"]


class FloorOut(ModelSchema):
    class Meta:
        model = Floor
        fields = ["id", "school", "label", "level", "image_path"]


class RoomOut(ModelSchema):
    class Meta:
        model = Classroom
        fields = ["id", "floor", "label"]


class ClassOut(ModelSchema):
    class Meta:
        model = ClassGroup
        fields = ["id", "school_year", "label", "classroom"]


class UnitOut(ModelSchema):
    class Meta:
        model = LockerUnit
        fields = ["id", "floor", "number", "x", "y", "width", "height"]


class LockerOut(ModelSchema):
    class Meta:
        model = Locker
        fields = ["id", "unit", "compartment", "serviceable"]


class InventoryOut(Schema):
    schools: list[SchoolOut]
    school_years: list[YearOut]
    floors: list[FloorOut]
    classrooms: list[RoomOut]
    classes: list[ClassOut]
    units: list[UnitOut]
    lockers: list[LockerOut]


def staff(request):
    if not request.user.is_staff:
        raise HttpError(403, "Staff access required.")


def create(model, data):
    try:
        with transaction.atomic():
            return model.objects.create(**data)
    except IntegrityError:
        raise HttpError(409, "A conflicting record already exists or a referenced record is invalid.") from None


@api.get("/health", auth=None)
def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return {"status": "ok", "database": "postgresql"}


@api.get("/inventory/{school_id}", response=InventoryOut)
def inventory(request, school_id: UUID):
    get_object_or_404(School, pk=school_id)
    queries = {
        "schools": School.objects.filter(pk=school_id).values("id", "name", "slug"),
        "school_years": SchoolYear.objects.filter(school_id=school_id).values(),
        "floors": Floor.objects.filter(school_id=school_id).values(),
        "classrooms": Classroom.objects.filter(floor__school_id=school_id).values(),
        "classes": ClassGroup.objects.filter(school_year__school_id=school_id).values(),
        "units": LockerUnit.objects.filter(floor__school_id=school_id).values(),
        "lockers": Locker.objects.filter(unit__floor__school_id=school_id).values("id", "unit_id", "compartment", "serviceable"),
    }
    if any(query.count() > 5000 for query in queries.values()):
        raise HttpError(413, "Inventory is too large for this initial snapshot endpoint.")
    return {name: list(query) for name, query in queries.items()}


@api.get("/schools", response=list[SchoolOut])
def schools(request):
    return list(School.objects.values("id", "name", "slug").order_by("name"))


@api.post("/schools", response=IdOut)
def add_school(request, payload: SchoolIn):
    staff(request)
    return create(School, payload.model_dump())


@api.post("/school-years", response=IdOut)
def add_year(request, payload: YearIn):
    staff(request)
    if payload.access_ends <= payload.access_starts:
        raise HttpError(422, "Access end must follow access start.")
    if timezone.is_naive(payload.booking_opens):
        raise HttpError(422, "Booking timestamps must include a timezone.")
    with transaction.atomic():
        get_object_or_404(School.objects.select_for_update(), pk=payload.school_id)
        if SchoolYear.objects.filter(
            school_id=payload.school_id, access_starts__lt=payload.access_ends, access_ends__gt=payload.access_starts,
        ).exists():
            raise HttpError(409, "This initial API does not support overlapping school-year access periods.")
        return create(SchoolYear, payload.model_dump())


class WindowIn(Schema):
    enabled: bool


class UnresolvedPupilOut(Schema):
    id: UUID
    first_name: str
    last_name: str
    class_label: str = Field(alias="current_class.label")


class WindowOut(Schema):
    id: UUID
    unresolved_pupils: list[UnresolvedPupilOut]


@api.patch("/school-years/{year_id}/booking-window", response=WindowOut)
def booking_window(request, year_id: UUID, payload: WindowIn):
    staff(request)
    with transaction.atomic():
        # NO KEY UPDATE lets concurrent claim foreign-key checks pass while promotion waits for a pupil.
        year = get_object_or_404(SchoolYear.objects.select_for_update(no_key=True), pk=year_id)
        get_object_or_404(School.objects.select_for_update(), pk=year.school_id)
        if payload.enabled and SchoolYear.objects.filter(
            school_id=year.school_id, booking_enabled=True,
        ).exclude(pk=year.pk).exists():
            raise HttpError(409, "Another school year of this school is already released for booking.")
        year.booking_enabled = payload.enabled
        year.save(update_fields=["booking_enabled"])
        unresolved = promote_pupils(year) if payload.enabled else []
    return {"id": year.pk, "unresolved_pupils": unresolved}


@api.post("/floors", response=IdOut)
def add_floor(request, payload: FloorIn):
    staff(request)
    get_object_or_404(School, pk=payload.school_id)
    return create(Floor, payload.model_dump())


@api.post("/classrooms", response=IdOut)
def add_room(request, payload: RoomIn):
    staff(request)
    get_object_or_404(Floor, pk=payload.floor_id)
    return create(Classroom, payload.model_dump())


def check_class_room(year_id, room_id):
    year = get_object_or_404(SchoolYear.objects.select_related("school"), pk=year_id)
    room = get_object_or_404(Classroom.objects.select_related("floor"), pk=room_id)
    if room.floor.school_id != year.school_id:
        raise HttpError(422, "Class and room must belong to the same school.")
    return year


@api.post("/classes", response=IdOut)
def add_class(request: HttpRequest, payload: ClassIn) -> ClassGroup:
    staff(request)
    year = check_class_room(payload.school_year_id, payload.classroom_id)
    try:
        label = class_system(year.school).from_label(payload.label).label()
    except ValueError as error:
        raise HttpError(422, f"The label does not fit the school's class counting system: {error}") from error
    # Only canonical labels are stored, so the unique label per year also rejects `07a` next to `7A`.
    return create(ClassGroup, {**payload.model_dump(), "label": label})


class RoomChangeIn(Schema):
    classroom_id: UUID


@api.patch("/classes/{class_id}/classroom", response=IdOut)
def change_classroom(request, class_id: UUID, payload: RoomChangeIn):
    staff(request)
    group = get_object_or_404(ClassGroup, pk=class_id)
    check_class_room(group.school_year_id, payload.classroom_id)
    group.classroom_id = payload.classroom_id
    group.save(update_fields=["classroom"])
    return group


@api.post("/locker-units", response=IdOut)
def add_unit(request, payload: UnitIn):
    staff(request)
    get_object_or_404(Floor, pk=payload.floor_id)
    return create(LockerUnit, payload.model_dump())


@api.post("/lockers", response=IdOut)
def add_locker(request: HttpRequest, payload: LockerIn) -> Locker:
    staff(request)
    get_object_or_404(LockerUnit, pk=payload.unit_id)
    if payload.code_system and payload.code_system not in code_systems():
        raise HttpError(422, "Unknown locker code system.")
    return create(Locker, payload.model_dump())


class ConditionIn(Schema):
    serviceable: bool


@api.patch("/lockers/{locker_id}/condition", response=IdOut)
def locker_condition(request: HttpRequest, locker_id: UUID, payload: ConditionIn) -> Locker:
    staff(request)
    with transaction.atomic():
        # acquire_hold locks this row before creating a hold, so holding the lock here sees every committed hold.
        locker = get_object_or_404(Locker.objects.select_for_update(), pk=locker_id)
        # A checkout opened just before the hold deadline commits its attempt under the hold lock; wait for it.
        list(Hold.objects.select_for_update().filter(slot__locker=locker, status=Hold.Status.ACTIVE))
        if not payload.serviceable and locker_is_held(locker, database_now()):
            raise HttpError(409, "This locker is reserved by a guardian right now. Try again after the reservation ends.")
        locker.serviceable = payload.serviceable
        locker.save(update_fields=["serviceable"])
    return locker


@api.get("/pupils", response=list[PupilOut])
@paginate
def pupils(request):
    verified_guardian(request)
    return Pupil.objects.filter(guardian=request.user).order_by("id")


@api.get("/pupil-class-options", response=list[PupilClassYearOptionOut])
def pupil_class_options(request):
    verified_guardian(request)
    years = selectable_school_years(guardian_school(), database_now())
    classes = list(
        ClassGroup.objects.filter(school_year__in=years).order_by("school_year__access_starts", "label")
    )
    classes_by_year = {}
    for group in classes:
        classes_by_year.setdefault(group.school_year_id, []).append(group)
    return [
        {
            "id": year.pk,
            "label": year.label,
            "classes": [{"id": group.pk, "label": group.label} for group in classes_by_year[year.pk]],
        }
        for year in years
    ]


def selectable_class(school, class_id):
    """Return the class a guardian may choose for a pupil of `school`, or None for an unknown class."""
    if class_id is None:
        return None
    group = get_object_or_404(ClassGroup.objects.select_related("school_year"), pk=class_id)
    if group.school_year.school_id != school.pk:
        raise HttpError(422, "Pupil and class must belong to the same school.")
    if group.school_year_id not in {year.pk for year in selectable_school_years(school, database_now())}:
        raise HttpError(422, "Choose a class from a selectable school year.")
    return group


@api.post("/pupils", response=PupilOut)
def add_pupil(request, payload: PupilIn):
    verified_guardian(request)
    school = guardian_school()
    if school is None:
        raise HttpError(503, "No school is configured for the guardian portal.")
    with transaction.atomic():
        school = School.objects.select_for_update().get(pk=school.pk)
        data = payload.model_dump(exclude={"class_id"})
        data["current_class"] = selectable_class(school, payload.class_id)
        return create(Pupil, {**data, "school": school, "guardian": request.user})


@api.put("/pupils/{pupil_id}", response=PupilOut)
def edit_pupil(request, pupil_id: UUID, payload: PupilIn):
    verified_guardian(request)
    with transaction.atomic():
        pupils = Pupil.objects.select_for_update()
        if payload.class_id is None:
            pupil = get_object_or_404(pupils, pk=pupil_id, guardian=request.user)
            pupil.current_class = None
        else:
            # Lock the school before the pupil, in the same order as a release that promotes pupils.
            school_id = get_object_or_404(Pupil, pk=pupil_id, guardian=request.user).school_id
            school = School.objects.select_for_update().get(pk=school_id)
            pupil = get_object_or_404(pupils, pk=pupil_id, guardian=request.user)
            pupil.current_class = selectable_class(school, payload.class_id)
        pupil.first_name = payload.first_name
        pupil.last_name = payload.last_name
        pupil.save(update_fields=["first_name", "last_name", "current_class"])
        return pupil


@api.get("/pupils/{pupil_id}/locker-map", response=LockerMapOut)
def pupil_locker_map(request, pupil_id: UUID):
    verified_guardian(request)
    return locker_map(request.user, pupil_id)


@api.post("/holds", response=HoldOut)
def add_hold(request, payload: HoldIn):
    verified_guardian(request)
    return acquire_hold(request.user, payload.pupil_id, payload.locker_id)


@api.get("/holds", response=list[HoldOut])
@paginate
def holds(request):
    verified_guardian(request)
    return Hold.objects.filter(pupil__guardian=request.user).select_related("slot").order_by("-created_at")


@api.post("/holds/{hold_id}/release", response=HoldOut)
def remove_hold(request, hold_id: UUID):
    verified_guardian(request)
    return release_hold(request.user, hold_id)


@api.post("/holds/{hold_id}/checkout", response=CheckoutOut)
def checkout(request, hold_id: UUID):
    verified_guardian(request)
    attempt, hold = start_checkout(request.user, hold_id, payment_provider())
    return {"id": attempt.pk, "status": attempt.status, "checkout_url": attempt.checkout_url, "expires_at": hold.expires_at}


@api.post("/payment-attempts/{attempt_id}/check", response=PaymentCheckOut)
def check_payment_attempt(request, attempt_id: UUID):
    verified_guardian(request)
    checked = check_payment(request.user, attempt_id, payment_provider)
    return {
        "id": checked.attempt.pk, "status": checked.outcome, "checkout_url": checked.attempt.checkout_url,
        "booking_id": checked.booking.pk if checked.booking else None,
    }


@api.get("/bookings", response=list[BookingOut])
@paginate
def bookings(request):
    verified_guardian(request)
    return Booking.objects.filter(pupil__guardian=request.user).select_related("slot").order_by("-created_at")


class AccessCodeOut(Schema):
    code: str


@api.post("/bookings/{booking_id}/access-code/reveal", response=AccessCodeOut)
def reveal_booking_access_code(request: HttpRequest, response: HttpResponse, booking_id: UUID) -> dict[str, str]:
    verified_guardian(request)
    if not isinstance(request.user, User):
        raise HttpError(401, "Sign in to see the code.")
    response["Cache-Control"] = "no-store"
    try:
        return {"code": reveal_access_code(request.user, booking_id)}
    except AccessCodeNotReady:
        raise HttpError(409, "The code for this booking is not available.") from None
    except AccessCodeUnavailable:
        raise HttpError(503, "The code cannot be retrieved right now. Please try again later.") from None


class GuardianOut(Schema):
    first_name: str
    last_name: str
    email: str


class ChildOut(IdOut):
    first_name: str
    last_name: str
    class_id: UUID | None
    class_label: str | None
    classroom: str | None
    can_book: bool


class OverviewBookingOut(IdOut):
    pupil_id: UUID
    child_name: str
    locker: str
    location: str
    class_label: str
    school_year: str
    status: str
    booked_at: datetime
    code_status: str | None


class ReleaseOut(Schema):
    open: bool
    school_year: str | None


class OverviewOut(Schema):
    guardian: GuardianOut
    children: list[ChildOut]
    current_bookings: list[OverviewBookingOut]
    past_bookings: list[OverviewBookingOut]
    release: ReleaseOut


@api.get("/overview", response=OverviewOut)
def overview(request):
    verified_guardian(request)
    return guardian_overview(request.user)


@api.post("/support-tickets", response=TicketOut)
def add_ticket(request, payload: TicketIn):
    verified_guardian(request)
    booking = get_object_or_404(Booking, pk=payload.booking_id, pupil__guardian=request.user)
    return create(SupportTicket, {"booking": booking, "opened_by": request.user, "message": payload.message})


@api.get("/support-tickets", response=list[TicketOut])
@paginate
def tickets(request):
    verified_guardian(request)
    return SupportTicket.objects.filter(opened_by=request.user).order_by("-created_at")
