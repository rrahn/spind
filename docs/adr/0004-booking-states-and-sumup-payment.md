# A booking exists only once SumUp reports it paid

Payment runs on SumUp Hosted Checkout (card, Apple Pay, Google Pay). A card is
authorised or declined while the guardian is on the SumUp page; there is no
direct debit, so no payment fails days later for a wrong account or an exceeded
limit. The only open interval is the checkout session itself, and the **hold**
already covers it. So there is no "awaiting payment" booking:

```text
select locker ──> Hold active (locker reserved, expires_at = selection + 30 min)
                    │ SumUp checkout: valid_until = hold.expires_at
                    ├─ PAID ──────────> hold consumed, Booking confirmed ("aktiv")
                    └─ FAILED / EXPIRED / guardian goes back
                                    ──> hold released, back to locker selection
Booking confirmed ──> cancelled   (guardian, #73; refund rule open)
                  ──> revoked     (management, e.g. after a chargeback; code disabled)
```

- **Checkout cannot outlive the hold.** The checkout is created with
  `valid_until` = the hold's `expires_at`, after which SumUp makes it unusable,
  and is deactivated (`DELETE /v0.1/checkouts/{id}`) when the guardian returns
  to locker selection. A retry is a new hold and a new checkout.
- **Late payment is refunded.** If `PAID` still arrives for an expired or
  released hold (a card check started just before expiry), the booking is not
  created and the payment is refunded in full automatically. This settles the
  late-payment policy left open in the locker-booking exploration.
- **The webhook is a hint, not the truth.** On SumUp's notification, the
  backend retrieves the checkout and compares merchant, reference, amount and
  currency before consuming the hold.
- **"Old" is derived, not stored.** One school year per school is released
  for booking at a time. Two moments are kept apart:
  - *Release* (management opens booking for the next year): the guardian
    overview focuses on that year and lists the running year's bookings as past.
    This is display only; the running booking keeps its locker and code until
    its access term ends.
  - *Rollover* (the next year's access term starts): only now may codes of the
    previous year's bookings be reset. A next-year booking never replaces the
    current occupant's code before then.

  No status transition or job is involved in either.
- **Cancellation refund rule is open**: full before the school year starts,
  pro rata or none. The SumUp API supports full and partial refunds, so this is
  a business decision for #73, not a technical constraint.

`Booking.status` holds `confirmed`, `cancelled` and `revoked`. Whether a
confirmed booking is current or historical is derived from its school year;
`ended` is not a stored booking state. The existing `pending` state is
transitional legacy state: it stays until checkout is implemented for #69, when
payment outcomes move to `PaymentAttempt` and a booking is created only after
payment is verified.

Sources: [Hosted Checkout](https://developer.sumup.com/online-payments/checkouts/hosted-checkout/),
[Create a checkout (`valid_until`)](https://developer.sumup.com/api/checkouts/create/),
[Refund a transaction](https://developer.sumup.com/api/transactions/refund/).
