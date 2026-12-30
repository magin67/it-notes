-- № 64. Параметры по порядку — задание на сборку и редакция состава.
-- Каждое явно заданное условие для данного результата должно выполняться.
-- Условие отсутствует у способа — подтвердить его выполнение нельзя.
WITH candidates AS (
    SELECT r.v AS goal, r.x AS method
    FROM fact AS r JOIN member AS m ON m.x = r.x AND m.c = 'Способы выполнения требований'
    WHERE r.p = 'Требуемый результат'
      AND NOT EXISTS (
          SELECT 1
          FROM fact AS wanted JOIN fact AS role ON role.x = wanted.p
          WHERE wanted.x = ? AND role.p = 'Требуемый результат' AND role.v = r.v
            AND NOT EXISTS (
                SELECT 1 FROM fact AS given
                WHERE given.x = r.x AND given.p = wanted.p
                  AND given.ctx = wanted.ctx AND given.v = wanted.v
            )
      )
)
-- Сохраняем и способ без входов, и вход без поставщика для диагностики.
SELECT c.goal, c.method, i.ctx AS property, s.v AS module
FROM candidates AS c
LEFT JOIN fact AS i ON i.x = c.method AND i.p = 'Нужно свойство' AND i.v = 1
LEFT JOIN fact AS s ON s.x = i.ctx AND s.p = 'Модуль описания' AND s.ctx = ?
ORDER BY c.goal, c.method, i.ctx;
