# A booking exists only once SumUp reports it paid

Payment runs on SumUp Hosted Checkout (card, Apple Pay, Google Pay). A payment
attempt is separate from a booking: a booking exists only after the backend has
verified that SumUp reports the checkout as paid. There is no "awaiting
payment" booking:

```text
select locker ──> Hold active (exclusive reservation, expires_at = selection + 30 min)
                    │ create PaymentAttempt and SumUp checkout
                    │ valid_until = hold.expires_at
                    ├─ verified PAID ──> atomic local transaction:
                    │                    PaymentAttempt succeeded
                    │                    Hold consumed
                    │                    Booking confirmed ("aktiv")
                    ├─ FAILED ─────────> not terminal; verify/deactivate before retry or release
                    ├─ EXPIRED / verified unpaid ──> Hold released
                    └─ guardian goes back ──> deactivate, then verify before releasing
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
  `valid_until` equal to the hold's `expires_at`. The hosted page is available
  for at most 30 minutes. The guardian's back action deactivates the checkout
  (`DELETE /v0.1/checkouts/{id}`) before releasing the hold. If deactivation
  reports that it was already processed, retrieve and reconcile the checkout
  instead. A retry after a verified failed checkout uses the same active hold
  and a new checkout.
- **A deadline does not release an unresolved payment.** At the hold deadline,
  first retrieve the checkout and reconcile its outcome. A verified `PAID`
  checkout consumes the hold and creates the booking even if its notification
  arrived later. Release the hold only after SumUp confirms the checkout is
  expired or unpaid and it can no longer be paid. Until then, the active hold
  continues to block another reservation.
- **`FAILED` is not terminal.** SumUp's checkout `FAILED` status describes the
  latest processing attempt; it does not by itself prove the checkout can no
  longer be paid. Do not release the hold based on `FAILED` alone. Deactivate
  and re-check the checkout before retrying or releasing.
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
  second checkout. A reconciliation job checks attempts that remain unresolved,
  since neither the browser return nor webhook delivery is guaranteed.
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

`Booking.status` holds `confirmed`, `cancelled` and `revoked`. Whether a
confirmed booking is current or historical is derived from its school year's
access end; `ended` is not a stored booking state. The existing `pending` state is
transitional legacy state: it stays until checkout is implemented for #69, when
payment outcomes move to `PaymentAttempt` and a booking is created only after
payment is verified. A paid attempt that cannot become its booking stays open
and is logged as an error; it is not automatically refunded.

Sources: [Hosted Checkout](https://developer.sumup.com/online-payments/checkouts/hosted-checkout/),
[Checkout webhooks](https://developer.sumup.com/online-payments/webhooks/),
[Create a checkout (`valid_until`)](https://developer.sumup.com/api/checkouts/create/),
[Refund a transaction](https://developer.sumup.com/api/transactions/refund/).
