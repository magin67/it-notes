-- № 63. Стрелка «источник → требуемое описание». Только связи определений.
-- Откуда взята ссылка, устанавливаем по её роли, а не по тексту значения.
SELECT f.x, f.v, f.a
FROM field AS f
JOIN field AS t ON t.x = f.a AND t.a = 'А.Тип' AND t.v = 'Категории'
WHERE f.a IN ('А.Категория', 'А.Тип', 'Кл.Категория', 'С.Тип', 'Пр.Источник')

UNION
-- Чтобы сохранить состав таблицы, нужны также обратные связи.
SELECT v, x, 'Обязательный атрибут' FROM field WHERE a = 'А.Категория'
UNION
SELECT v, x, 'Ключ категории' FROM field WHERE a = 'Кл.Категория'
UNION
SELECT e.c, e.x, 'Входит в ключ'
FROM extra AS e JOIN member AS k ON k.x = e.c AND k.c = 'Ключи'

UNION
-- В этом опыте назначения входят в определение свойства.
SELECT p, c, 'Кому назначено' FROM assignment
UNION
SELECT p, ctx_type, 'Тип контекста' FROM assignment

UNION
-- Роли принадлежат описанию проекции, ссылка на которую стоит в контексте.
SELECT ctx, x, 'Роль в проекции' FROM fact WHERE p = 'Роль в проекции'
UNION
SELECT ctx, v, 'Компонент в проекции' FROM fact WHERE p = 'Компонент в проекции'
ORDER BY 1, 2, 3;
