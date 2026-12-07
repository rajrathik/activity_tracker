-- Replace `reservations` with `itinerary_items` (+ `itinerary_item_people`).
-- The new tables are created by init_db() on the next app start; this only removes the old one.
-- Run once per schema, logged in as that schema's own login. Approved by the user for at_dev
-- (only sample data). at_prod had no tables yet when this was written, so it needs nothing.
DROP TABLE IF EXISTS reservations;
