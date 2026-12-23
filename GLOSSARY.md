# School locker booking

The Förderverein operates a school locker booking service for parents and their
children. Bookings apply to a specific school year.

## People

**Operator**:
The Förderverein that operates the booking service and contracts with parents.
_Avoid_: School (when referring to the contracting organisation)

**Guardian**:
A parent or other authorised person who manages a child's locker booking and
provides a verified contact email address.
_Avoid_: Registrant, client

**Pupil**:
A child for whom a guardian manages a locker booking.
_Avoid_: Account (a pupil is not the guardian's login)

## Inventory and booking

**Locker unit**:
A physical cabinet containing individually bookable locker compartments.
_Avoid_: Locker (when referring to the entire cabinet)

**Locker**:
One individually bookable compartment within a locker unit.
_Avoid_: Unit, box

**Code system**:
The system that determines which access code opens a particular locker.
_Avoid_: Lock vendor (a vendor is the supplier, not the system)

**Lock reference**:
A lock's identifier within its code system.
_Avoid_: Locker ID (the booking system identifies the locker separately)

**Hold**:
A temporary, exclusive reservation of a locker during the booking process,
lasting 15 minutes from selection without automatic extension.
_Avoid_: Booking (a hold does not grant paid use)

**Payment attempt**:
One try to pay for a hold. A hold has at most one unresolved payment attempt;
while it is unresolved the hold keeps its locker, even past its deadline.
_Avoid_: Payment (an attempt may fail), booking

**Booking**:
A pupil's entitlement to use a particular locker during a specific school year.
It exists only once payment has succeeded; renewal creates a separate booking for
the next school year. It counts as current until access for its school year
ends, even after the next school year is released; this is derived, not stored.
_Avoid_: Payment, hold

**School year**:
The named annual period to which a pupil's class and locker booking
apply.
_Avoid_: Rolling rental period

**Class**:
A named pupil group for a particular school year, such as 7A, 7B, 7N, or Q1,
whose classroom is managed by the operator.
_Avoid_: Grade (when the class subdivision affects the room)

**Counting system**:
A school's rule for naming classes and moving them up a grade, e.g. tracked
grades 5-10 (7A becomes 8A) followed by untracked grades 11-12.
_Avoid_: Label format, numbering scheme

**Classroom**:
The room associated with a class for the relevant school year and used to guide
nearby locker selection.
_Avoid_: Locker location

**Current class**:
The pupil's single current class, including the school year through its class
group; it may be unknown until assigned or selected again after promotion.

**Locker slot**:
A particular locker's allocation for one school year, independent of temporary
holds and paid bookings.
_Avoid_: Compartment (a slot is annual; a compartment is physical)

**Booking window**:
The period during which eligible guardians may make bookings for a school year.
Only one school year per school is released for booking at a time.
_Avoid_: School year (access dates and booking dates are different)
