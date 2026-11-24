-- PySphere University Legacy SQL Dump Sample
-- Masofaviy ta'lim platformasi eski baza namunasi

CREATE TABLE IF NOT EXISTS legacy_users (
    id SERIAL PRIMARY KEY,
    phone VARCHAR(20) UNIQUE NOT NULL,
    full_name VARCHAR(150),
    role VARCHAR(20) DEFAULT 'student',
    xp INT DEFAULT 0
);

INSERT INTO legacy_users (phone, full_name, role, xp) VALUES
('+998911112233', 'Ali Valiyev', 'student', 40),
('+998909998877', 'Zarina Karimova', 'student', 80)
ON CONFLICT (phone) DO NOTHING;
