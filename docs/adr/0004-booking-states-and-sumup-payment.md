# A booking exists only once SumUp reports it paid

Payment runs on SumUp Hosted Checkout (card, Apple Pay, Google Pay). A payment
attempt is separate from a booking: a booking exists only after the backend has
verified that SumUp reports the checkout as paid. There is no "awaiting
payment" booking:

```text
select locker ──> Hold active (exclusive reservation, expires_at = selection + 15 min)
                    │ "Bezahlen": create PaymentAttempt and SumUp checkout
                    │ valid_until = hold.expires_at; the hold can no longer be released
                    ├─ verified PAID ──> atomic local transaction:
                    │                    PaymentAttempt succeeded
                    │                    Hold consumed
                    │                    Booking confirmed ("aktiv")
                    ├─ FAILED ─────────> not terminal; the same checkout stays payable
                    └─ EXPIRED ────────> PaymentAttempt failed, Hold expired
Booking confirmed ──> cancelled   (guardian, #73; refund rule open)
                  ──> revoked     (management, e.g. after a chargeback; code disabled)
```

- **A hold is a durable, time-limited lock, not a long database transaction.**
  Its active row reserves the locker exclusively until it is consumed, released
  or expired. All writes that can affect locker availability or booking
  eligibility must respect active holds. Marking a locker out of service is
  rejected while it has an active hold. Closing a booking window prevents new
  holds but lets existing holds finish.
- **Checkout cannot outlive the hold.** Create the SumUp checkout with
  `valid_until` equal to the hold's `expires_at`, so SumUp accepts no payment
  for it after the deadline.
- **Paying hands the outcome to SumUp.** Once the guardian has pressed
  "Bezahlen", the hold cannot be released; we never deactivate a checkout.
  SumUp alone decides whether it ends paid or expired, also when the guardian
  closes the page. A checkout whose payment link was never handed out cannot
  be paid, so its attempt closes locally once the deadline has passed.
- **A deadline does not release an unresolved payment.** At the hold deadline,
  first retrieve the checkout and reconcile its outcome. A verified `PAID`
  checkout consumes the hold and creates the booking even if its notification
  arrived later. Release the hold only after SumUp confirms the checkout is
  expired or unpaid and it can no longer be paid. Until then, the active hold
  continues to block another reservation.
- **`FAILED` is not terminal.** SumUp's checkout `FAILED` status describes the
  latest processing attempt; it does not by itself prove the checkout can no
  longer be paid. The guardian may retry on the same hosted page until the
  deadline.
- **Provider notifications and browser returns are hints, not truth.** SumUp's
  checkout `return_url` webhook contains an event type and checkout ID, but is
  unsigned. Accept notifications only for known checkouts, retrieve the
  checkout server-side, and compare merchant, reference, amount and currency
  before updating local state. The browser return also triggers a server-side
  check; it never confirms payment by itself.
- **Confirmation is idempotent and recoverable.** After verifying `PAID`, one
  local database transaction marks the attempt succeeded, consumes the hold and
  creates the confirmed booking. Repeated webhook, browser-return or
  reconciliation checks must safely converge on that result without duplicate
  bookings. Save the attempt/reference before redirecting. If checkout creation
  times out, recover by querying with that reference rather than creating a
  second checkout. A reconciliation job checks every open attempt every
  minute, since neither the browser return nor webhook delivery is guaranteed;
  it is what books a payment whose guardian never comes back.
- **A paid payment that cannot become its booking is a defect.** The hold
  reserves its locker and pupil exclusively until it is consumed or ends, and
  an attempt closes only after the provider confirms the checkout can no
  longer be paid. So a verified `PAID` checkout whose reference, amount or
  currency does not match, or whose booking would break an invariant, is a
  bug, not a business case. Log an error, create no booking, and leave the
  attempt open so the next check retries it once the defect is fixed. There
  is no `needs_review` status and no automatic refund.
- **"Old" is derived, not stored.** A confirmed booking is current until its
  school year's access term ends (`SchoolYear.access_ends`, a fixed date in
  the summer holidays); from then on the guardian overview lists it as past.
  Releasing the next year for booking does not move a running booking to the
  history, so during a release a child can have a current booking for the
  running year and one for the released year. Cancelled and revoked bookings
  are always past. No status transition or job is involved.
- **Rollover is when codes may be reset.** Only once the next year's access
  term starts may codes of the previous year's bookings be reset. A next-year
  booking never replaces the current occupant's code before then.
- **Cancellation refund rule is open**: full before the school year starts,
  pro rata or none. This is a business decision for #73.

## A paid booking advances its lock code once

Creating the confirmed booking is the only trigger for a fresh code. The
transaction that creates the booking also sets the booked locker's
`LockerCodeChangeStatus` to `pending`, and after it commits the backend asks the locker's code system
for a new code once. Because booking creation is single-winner (the row locks
above), a guardian's check and a concurrent reconciliation cannot both advance
the lock. Every later advance (staff re-issue #157, guardian regeneration) must
first claim the locker's code change status with a conditional update so it,
too, has one winner.

- **Spind stores no code.** `LockerCodeChangeStatus`, one row per locker,
  holds only how the latest code change went (`pending`, `ready` or `error`)
  and, for staff, an error message. The guardian reads the current
  code from the code system when needed.
- **Every failure is handled by staff.** An unmapped locker, an unregistered
  code system, an unknown lock, an unreachable system, an unconfirmed outcome
  or any unexpected error sets `error` with Spind's own message; the code
  system's error text is never stored. The booking stays confirmed. The
  guardian sees that the code could not be issued and reports a problem; only
  staff can re-issue a code from `error`, guardians may regenerate only from
  `ready`. A code change still `pending` after five minutes (e.g. the process died
  after commit) is marked `error` by a sweep that never calls the code system;
  a late answer then writes nothing, since it only updates a `pending` code change.
- **Assumption: skipped codes are harmless.** RAS locks follow a fixed code
  sequence shared with the RAS service, like TOTP, so an advance that never
  reaches the lock (or an unconfirmed one that did happen) is expected not to
  break it. The RAS documentation says the lock recognises the next code issued
  to it but does not state that skipped steps are accepted; this must be
  verified on a physical lock.

`Booking.status` holds `confirmed`, `cancelled` and `revoked`. Whether a
confirmed booking is current or historical is derived from its school year's
access end; `ended` is not a stored booking state. The former `pending` state
was removed with checkout for #69: payment outcomes live on `PaymentAttempt`,
and a booking is created only after payment is verified. A paid attempt that cannot become its booking stays open
and is logged as an error; it is not automatically refunded.

Sources: [Hosted Checkout](https://developer.sumup.com/online-payments/checkouts/hosted-checkout/),
[Checkout webhooks](https://developer.sumup.com/online-payments/webhooks/),
[Create a checkout (`valid_until`)](https://developer.sumup.com/api/checkouts/create/),
[Refund a transaction](https://developer.sumup.com/api/transactions/refund/).
