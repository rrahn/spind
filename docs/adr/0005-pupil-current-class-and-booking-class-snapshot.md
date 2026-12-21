# A pupil has one current class; bookings snapshot the class

A pupil has one nullable current class, and only a class in the released school year makes the pupil eligible to book; a separate per-year class-membership record would duplicate state the booking flow does not need. Holds and bookings store the class label as a value, not a class reference, so promotion or later edits cannot rewrite booking history; class history beyond bookings is intentionally not kept.
