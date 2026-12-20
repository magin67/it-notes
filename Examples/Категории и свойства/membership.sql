-- Срез из одной базы для двух дат. :day — день отчёта, :start — начало турнира.
-- При :person = NULL получаем всех, иначе проверяем одного владельца.
WITH
days(d) AS (SELECT :day UNION SELECT :start),
ages AS (
    SELECT p.id, d,
        CASE WHEN p.birth <= d THEN
            CAST(substr(d, 1, 4) AS INTEGER) - CAST(substr(p.birth, 1, 4) AS INTEGER)
            - (substr(d, 6) < substr(p.birth, 6))
        END AS years
    FROM person p CROSS JOIN days
    WHERE :person IS NULL OR p.id = :person
),
groups_on_date AS (
    SELECT a.id, a.d, a.years,
        (SELECT id FROM age_band
         WHERE lower_bound <= a.years
         ORDER BY lower_bound DESC LIMIT 1) AS band_id
    FROM ages a
),
facts AS (
    SELECT p.id, p.birth, p.sex, today.years, b.label AS band,
           initial.years AS start_years,
           (SELECT r.city FROM residence r
            WHERE r.person = p.id AND r.since <= :day
            ORDER BY r.since DESC LIMIT 1) AS city,
           CASE WHEN p.birth > :day THEN 0 ELSE today.band_id = 'junior' END AS junior,
           CASE WHEN p.birth > :start THEN 0 ELSE initial.band_id = 'junior' END AS junior_at_start,
           f.person IS NOT NULL AS listed, f.until_day, today.band_id
    FROM person p
    JOIN groups_on_date today ON today.id = p.id AND today.d = :day
    JOIN groups_on_date initial ON initial.id = p.id AND initial.d = :start
    LEFT JOIN age_band b ON b.id = today.band_id
    LEFT JOIN application f ON f.person = p.id
),
membership AS (
    SELECT *, sex = 'Мужской' AS male, city = 'Ижевск' AS in_city,
           :day >= :start AND listed AND junior AS daily,
           :day >= :start AND until_day IS NOT NULL AND :day < until_day AS recorded,
           :day >= :start AND listed AND junior_at_start AS fixed
    FROM facts
)
SELECT *, recorded AND NOT junior AS violation
FROM membership
ORDER BY id;
