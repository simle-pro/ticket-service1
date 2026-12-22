\set ON_ERROR_STOP on
\getenv booking_password BOOKING_DB_PASSWORD
\getenv payment_password PAYMENT_DB_PASSWORD
\getenv auth_password AUTH_DB_PASSWORD

CREATE ROLE booking LOGIN PASSWORD :'booking_password';
CREATE ROLE payment LOGIN PASSWORD :'payment_password';
CREATE ROLE auth LOGIN PASSWORD :'auth_password';

CREATE DATABASE booking_db OWNER booking;
CREATE DATABASE payment_db OWNER payment;
CREATE DATABASE auth_db OWNER auth;
REVOKE ALL ON DATABASE booking_db FROM PUBLIC;
REVOKE ALL ON DATABASE payment_db FROM PUBLIC;
REVOKE ALL ON DATABASE auth_db FROM PUBLIC;
