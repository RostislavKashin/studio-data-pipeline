# План запроса до и после индекса

Замер выполнен локально на PostgreSQL 17.12 под macOS ARM64 с помощью [sql/03_explain.sql](../sql/03_explain.sql). Таблица содержит 500 000 строк, по десять посещений для каждой из 200 студий за каждый из 250 дней. Условия запроса выбирают 80 строк для `studio_042` за период с 1 по 8 апреля 2025 года включительно. Перед замером выполнен `ANALYZE`. Настройки выбора плана оставлены по умолчанию.

| Метрика | До индекса | После индекса |
| --- | --- | --- |
| Доступ к строкам | `Seq Scan` | `Bitmap Index Scan` → `Bitmap Heap Scan` |
| Возвращено строк | 80 | 80 |
| Буферы выполнения верхнего узла | `local read=4167` | `local hit=16 read=68` |
| Время выполнения | 12,874 мс | 0,126 мс |

Индекс `(studio_id, visited_at)` сужает выборку по обоим условиям. `Bitmap Heap Scan` посещает 80 блоков таблицы. В обоих планах порядок выдачи обеспечивает отдельный `Sort`. Время снято один раз при последовательном запуске запросов и зависит от состояния кэша, статистики и окружения. `local` относится к буферам временной таблицы.

## Вывод PostgreSQL

```text
Pager usage is off.
BEGIN
SET
CREATE TABLE
INSERT 0 500000
ANALYZE
Before index
 Sort  (cost=12919.53..12919.73 rows=80 width=22) (actual time=12.864..12.865 rows=80 loops=1)
   Sort Key: visited_at
   Sort Method: quicksort  Memory: 28kB
   Buffers: local read=4167
   ->  Seq Scan on benchmark_visits  (cost=0.00..12917.00 rows=80 width=22) (actual time=0.472..12.854 rows=80 loops=1)
         Filter: ((visited_at >= '2025-04-01 00:00:00+00'::timestamp with time zone) AND (visited_at < '2025-04-09 00:00:00+00'::timestamp with time zone) AND ((studio_id)::text = 'studio_042'::text))
         Rows Removed by Filter: 499920
         Buffers: local read=4167
 Planning:
   Buffers: shared hit=39, local read=1
 Planning Time: 0.085 ms
 Execution Time: 12.874 ms
(12 rows)

CREATE INDEX
After index
 Sort  (cost=296.12..296.32 rows=80 width=22) (actual time=0.111..0.113 rows=80 loops=1)
   Sort Key: visited_at
   Sort Method: quicksort  Memory: 28kB
   Buffers: local hit=16 read=68
   ->  Bitmap Heap Scan on benchmark_visits  (cost=5.44..293.59 rows=80 width=22) (actual time=0.022..0.104 rows=80 loops=1)
         Recheck Cond: (((studio_id)::text = 'studio_042'::text) AND (visited_at >= '2025-04-01 00:00:00+00'::timestamp with time zone) AND (visited_at < '2025-04-09 00:00:00+00'::timestamp with time zone))
         Heap Blocks: exact=80
         Buffers: local hit=16 read=68
         ->  Bitmap Index Scan on benchmark_studio_visited_at_idx  (cost=0.00..5.42 rows=80 width=0) (actual time=0.013..0.013 rows=80 loops=1)
               Index Cond: (((studio_id)::text = 'studio_042'::text) AND (visited_at >= '2025-04-01 00:00:00+00'::timestamp with time zone) AND (visited_at < '2025-04-09 00:00:00+00'::timestamp with time zone))
               Buffers: local read=4
 Planning:
   Buffers: shared hit=4, local read=1
 Planning Time: 0.143 ms
 Execution Time: 0.126 ms
(15 rows)

ROLLBACK
```
