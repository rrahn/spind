from datetime import date, timedelta

import pytest
from allauth.account.models import EmailAddress
from django.core.cache import cache
from django.test import Client
from django.utils import timezone

from locker_tools.web.booking.models import (
    ClassGroup,
    Classroom,
    Floor,
    Locker,
    LockerUnit,
    Pupil,
    School,
    SchoolYear,
    User,
)


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    # allauth counts failed logins in the cache; without this, counts leak between tests.
    cache.clear()


@pytest.fixture(autouse=True)
def no_payment_account(settings):
    # Startup needs an account; no test may reach SumUp unless it opts in, so payments answer 503 by default.
    settings.SUMUP_API_KEY = ""


@pytest.fixture
def guardian(db):
    user = User.objects.create_user(username="parent", email="parent@example.invalid", password="Correct-test-password-523!")
    EmailAddress.objects.create(user=user, email=user.email, primary=True, verified=True)
    return user


@pytest.fixture
def other_guardian(db):
    user = User.objects.create_user(username="other", email="other@example.invalid", password="Different-test-password-523!")
    EmailAddress.objects.create(user=user, email=user.email, primary=True, verified=True)
    return user


@pytest.fixture
def client(guardian):
    result = Client()
    result.force_login(guardian)
    return result


@pytest.fixture
def inventory(db, guardian):
    school = School.objects.create(name="Example school", slug="example-school")
    year = SchoolYear.objects.create(
        school=school, label="2027/28",
        access_starts=date(2027, 8, 1), access_ends=date(2028, 8, 1),
        booking_opens=timezone.now() - timedelta(days=1),
        booking_enabled=True, price_cents=2000,
    )
    floor = Floor.objects.create(school=school, label="Ground", level=0)
    room = Classroom.objects.create(floor=floor, label="101")
    group = ClassGroup.objects.create(school_year=year, label="7A", classroom=room)
    unit = LockerUnit.objects.create(floor=floor, number=1)
    locker = Locker.objects.create(unit=unit, compartment=1)
    pupil = Pupil.objects.create(guardian=guardian, school=school, first_name="Synthetic", last_name="Pupil", current_class=group)
    return {
        "school": school, "year": year, "floor": floor, "room": room,
        "group": group, "unit": unit, "locker": locker,
        "pupil": pupil,
    }
