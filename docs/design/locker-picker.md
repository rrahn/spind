# Locker picker (draft)

Status: draft for review on `feat/locker-picker-draft`. It is not approved product UI.
The background and sources are in the [locker selection UX research](../research/locker-selection-ux.md).

## Flow

1. **Starting point.** On the overview, **Schließfach buchen** opens `/konto/schliessfach/:pupilId`. The picker highlights the pupil's classroom in orange and preselects the nearest free compartment. If the classroom floor is full, it opens on the nearest floor with availability instead. An existing reservation is shown without preselecting another compartment.
2. **Changing floor or room.** All floors stay visible as buttons with their free-compartment count. They form a row on phones and a lift-style column on wide screens. Choosing a floor, a room in the **Raum** list, or a room on the plan switches the plan. Choosing a room also preselects the nearest free compartment on that floor and marks its cabinet on the plan without scrolling the page; when the floor is full, the picker switches to the nearest floor with availability. **Zum Klassenraum** returns to the pupil's classroom floor and repeats the suggestion.
3. **Locker faces.** Every locker unit on the floor is shown as a face, with the unit nearest the browsed room first. Each compartment shows its state in text, icon, and colour: `frei`, `gewählt`, `belegt`, `nicht verfügbar`, or `deins`. Defective compartments use the neutral unavailable state; the picker does not expose maintenance terminology. The faces are visible without first tapping the plan; tapping a cabinet on the plan scrolls to its face and preselects its first free compartment, so **Schließfach reservieren** is one tap away. Nothing is preselected while the guardian already holds a reservation.
4. **Selecting is not reserving.** Tapping a free compartment only selects it. The bottom bar shows the child, compartment, place, and price. **Schließfach reservieren** is the only action that asks the server for a hold. After a hold, the bar shows its absolute expiry time, **Reservierung aufheben**, and **Weiter zur Bezahlung**. **Weiter zur Bezahlung** opens a summary whose **Bezahlen** leads to the SumUp payment page; afterwards SumUp links back to `/konto/zahlung/:attemptId`, which shows the outcome.

## Availability without WebSockets

`GET /api/v1/pupils/{id}/locker-map` returns a snapshot, which the page refreshes on load, when the guardian returns to the tab (at most every 10 s), after reserving, and when a hold expires. If a refresh shows that the selected compartment is gone, the selection is cleared with a notice.

The database decides who gets a locker: `POST /api/v1/holds` locks the school year and then the locker inside a transaction. Partial unique constraints enforce one active hold per slot and per pupil (see [exclusive holds](python-backend.md#exclusive-holds)). A request that loses returns 409, and no hold is created. The page then reloads the map and stays on the same floor. If the compartment is now taken, the page marks it and shows: *"Fach X wurde gerade von jemand anderem reserviert. Für dich wurde nichts reserviert und nichts berechnet …"*. Other refusals are reported without claiming that someone else was faster.

## Floor plans and school-specific layouts

Above the floor plan, the map legend sits to the right of the **Raum** selector. Above the locker faces, the compartment-status legend sits on the right, next to the active reservation notice when present. Both legends wrap below the content to their left if space is limited.

Each floor references its own static plan image through `Floor.image_path`, which the locker map serves as `plan`. The picker displays the image at its natural aspect ratio and places room and locker buttons over it. The buttons are HTML controls, not clickable rectangles baked into the artwork or SVG element IDs.

Room anchors (`Classroom.map_x` and `map_y`) and locker anchors (`LockerUnit.x` and `y`) are stored separately from the artwork, normalized to the 0–10,000 range in each axis. A room anchor is the midpoint of the room's door on the corridor wall's outer face. The picker draws the room as a box, open on the wall side, 6% of the plan width wide and 5.5% deep. On narrow plans the width stays at 28 px where possible, without exceeding 8% of the plan width. The box extends upward for anchors in the plan's upper half and downward otherwise, so the artwork only needs the corridor and its door gaps. When a box reaches past the artwork's bottom edge, the plan grows a strip below the image to fit it. A zero coordinate means that the location has not been annotated, so no button is drawn. This keeps school-specific maps independent: supply an image for each floor, then record that floor's room and locker anchor positions. The seeded HWO plans (EG to 3. OG) use the supplied legacy raster artwork and plausible room numbers. Every floor shares the EG room placement. The school has 30 cabinets of 12 compartments (3 × 4): the EG and 1. OG use all ten spots (eight in pairs along the top corridor, two at the bottom-left stairs), the 2. OG leaves out the rightmost corridor pair, and the 3. OG has only the stairs pair. Cabinet numbers are floor × 100 + n, shown with three digits (001–010, 101–110, 201–208, 301–302), so a floor can gain a cabinet without renumbering the others; they are demonstration data, not a finished school-map editor or verified room survey.

The floor plan is a visual locator, while the room dropdown and locker faces remain usable if an image is missing. Room boxes sit on the classroom side of the corridor wall: plain wall gaps are classroom doors, while gaps with double lines are windows and get no room. A selected room keeps its colours and gets a double ring in its own border colour, cut off at the wall. Colours carry one meaning each: orange is the pupil's classroom, green cabinets have free compartments, blue marks the cabinet and compartment the guardian has chosen, and grey with a crossed-out zero means full. The ground-floor cabinet positions follow the annotated reference. Filled cabinet markers show free-compartment counts, not cabinet numbers, and a crossed-out zero means no compartment is available. Densely annotated plans scroll horizontally when narrow so adjacent cabinet markers remain separate and tappable. No map library is needed. A future staff tool could upload and annotate plans without changing the artwork itself.

Nearest-locker selection runs on the server in [`locker_tools.domain.locker_proximity`](../../backend/locker_tools/domain/locker_proximity/__init__.py). The locker map gives every room a `suggestion` (the compartment to preselect, with `crossed_floor`) and `nearby_unit_ids` (the units on its floor, closest first); the client does no ranking itself. Candidates are compared by floors away, then plan distance with vertical steps weighted 0.6, then unit number, so any unit on the room's floor beats every unit on another floor. The suggestion only guides the choice: the hold request still decides under a row lock who gets the compartment. Plan distance across floors is only meaningful when floor plans share a common building coordinate frame; a production route-aware picker should model stairs, lifts, and actual walking paths. The batch CLI assigner (`locker_tools/assigner.py`) still uses its own hardcoded grid and bipartite matching.

No map or seat-map library is used. React Leaflet v5 needs React 19, and the plans are small enough to scale with the page. If usability tests show that zoom is needed, `react-zoom-pan-pinch` can wrap the plan later.

## Open assumptions

- Compartment numbers are assumed to run row by row from the top left, matching the face layout.
- Units with a count divisible by 3 are drawn with 3 columns, and all other units with 2, matching the legacy 3×3 key and 5×2 combination units. A stored column count, and later the orientation, per unit would make this exact.
- Guardians see no keyboard-optimised flow yet; touch and pointer come first.
- The labels used here (`2-07`, `Schrank 2`) should match the stickers on the physical lockers and the booking confirmation.

## Trying it

- Storybook: `yarn storybook`, then open *Eltern/Schließfach wählen*. The stories are Default, SomeoneElseWasFaster, ExistingReservation, MissingPlan, and BookingClosed, and they use mocked API data.
- Live stack: `just up` and `just seed`, then sign in as `verified-parent@example.invalid` and book for Jonas. The seed gives a neighbour family confirmed bookings and marks 2-08 and 3-04 out of service.
