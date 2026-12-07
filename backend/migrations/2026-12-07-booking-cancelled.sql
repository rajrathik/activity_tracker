-- Allow 'cancelled' as an itinerary line's booking state (to match card charges and refunds).
-- Run once per schema that already has itinerary_items, logged in as that schema's own login.
-- New schemas get the new rule from init_db() and need nothing.
-- Run on at_dev on 2026-12-07 (approved by the user). at_prod had no tables yet.
ALTER TABLE itinerary_items DROP CONSTRAINT IF EXISTS ck_itinerary_items_booking;
ALTER TABLE itinerary_items ADD CONSTRAINT ck_itinerary_items_booking
    CHECK (booking IN ('booked', 'to_book', 'cancelled', 'none'));
