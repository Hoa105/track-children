-- Drop the original no-argument entry point on installations that recorded 040
-- before demo credentials were supplied at runtime. This does not delete rows.
DROP FUNCTION IF EXISTS account.seed_demo_data();
