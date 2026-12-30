-- № 67. Начинаем с одной ссылки на бланк. Рекурсивно проходим по нужным
-- описаниям, но останавливаемся у внешнего поставщика или типа платформы.
WITH RECURSIVE
supplier(item, module) AS (
    SELECT x, v FROM fact WHERE p = :supplier AND ctx = :edition
),
edge(src, dst) AS (
    SELECT id, issuer FROM ref
    UNION SELECT x, v FROM field WHERE a = 'С.Тип'
    UNION SELECT p, c FROM assignment
    UNION SELECT p, ctx_type FROM assignment
    -- Состав настройки определён разработчиком бланка.
    -- Значения этих же свойств у других бланков сюда не попадают.
    UNION SELECT x, p FROM fact WHERE x = :form AND p IN (:extra, :columns)
    UNION SELECT x, v FROM fact WHERE x = :form AND p = :extra
    UNION SELECT x, ctx FROM fact WHERE x = :form AND p = :columns
),
needed(item) AS (
    SELECT :form
    UNION
    SELECT e.dst FROM needed AS n
    JOIN edge AS e ON e.src = n.item
    LEFT JOIN supplier AS s ON s.item = n.item
    WHERE (s.module IS NULL OR s.module = :module)
      AND n.item NOT IN ('Категории','Свойства','Дни','Строки','Целые','Пустой контекст')
)
SELECT n.item, r.issuer, s.module
FROM needed AS n
JOIN ref AS r ON r.id = n.item
LEFT JOIN supplier AS s ON s.item = n.item
WHERE n.item NOT IN ('Категории','Свойства','Дни','Строки','Целые','Пустой контекст')
ORDER BY n.item;
