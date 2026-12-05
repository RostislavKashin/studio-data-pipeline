# Studio Data Pipeline

Ежедневный пайплайн загружает синтетические посещения фитнес-студий из CSV в PostgreSQL. Airflow обновляет отчёт по посещениям и выручке. Ошибочные строки доступны для разбора, а повторная обработка уже загруженного файла сохраняет результаты.

```mermaid
flowchart LR
    A[CSV в data/inbox] --> B[Airflow находит файлы]
    B --> C[Python проверяет и загружает CSV]
    C --> D[(Посещения и журнал файлов)]
    C --> E[(Ошибки строк и конфликты ID)]
    D --> F[Airflow обновляет дневной отчёт в PostgreSQL]
```

Стек проекта — Python 3.12, Airflow 3.1.8 с `LocalExecutor`, PostgreSQL 17.12, psycopg 3.2.13, Docker Compose v2 и pytest 8.4.2. GitHub Actions запускает тесты с отдельным PostgreSQL. Все данные в примере сгенерированы для проекта.

## Демо на Mac с Apple Silicon

Запустите Docker Desktop для Apple Silicon с поддержкой `docker compose` и выделите Docker не менее 4 ГБ памяти. Образы проекта доступны для `linux/arm64`. Выполните команды из корня репозитория.

```sh
cp .env.example .env
docker compose up -d --build
docker compose exec airflow-scheduler airflow dags list
```

При первом запуске сервис `airflow-init` применяет миграции Airflow и завершается с кодом `0`. Дождитесь появления `studio_visits_daily` в списке DAG. Интерфейс Airflow открывается на `http://localhost:8080`. Имя пользователя — `studio`. Следующая команда выводит сгенерированный пароль.

```sh
docker compose exec airflow-api cat /opt/airflow/simple_auth_manager_passwords.json.generated
```

Запустите DAG вручную. Повторяйте команду `state`, пока запуск не перейдёт в `success`.

```sh
docker compose exec airflow-scheduler airflow dags trigger --run-id demo-first studio_visits_daily
docker compose exec airflow-scheduler airflow dags state studio_visits_daily demo-first
```

Сохраните отчёт и журнал импорта для сравнения с повторным запуском.

```sh
docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U studio -d studio \
  < sql/04_demo_results.sql | tee /tmp/studio-demo-first.txt
```

На чистой базе отчёт содержит **7 посещений в 7 строках** на общую сумму **9 341,22 ₽**. В журнале `demo.csv` указано `accepted = 7`, `rejected = 1`, `duplicates = 0`, `conflicts = 0`. В `rejected_rows` видна строка № 4 с суммой `-50.00` и причиной `amount: expected a non-negative RUB amount with up to 2 decimal places`.

Запустите тот же DAG с новым ID. Когда `state` покажет `success`, снова выполните запросы и сравните вывод.

```sh
docker compose exec airflow-scheduler airflow dags trigger --run-id demo-repeat studio_visits_daily
docker compose exec airflow-scheduler airflow dags state studio_visits_daily demo-repeat
```

```sh
docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U studio -d studio \
  < sql/04_demo_results.sql > /tmp/studio-demo-repeat.txt
diff -u /tmp/studio-demo-first.txt /tmp/studio-demo-repeat.txt
```

`diff` завершается без вывода. В логах задачи `process_files` для второго запуска видно `file=demo.csv result=skipped` с исходными счётчиками. Для новых ручных запусков задавайте новый `--run-id`. Контейнеры можно остановить командой `docker compose down`. Данные PostgreSQL сохраняются в именованном томе.

## Формат CSV и генератор

В `data/inbox/demo.csv` восемь записей. Чтобы получить тот же файл, запустите генератор с фиксированным seed `42` из корня репозитория на Python 3.12.

```sh
python3.12 -m studio_pipeline.generate data/inbox/demo.csv --rows 8 --include-invalid
```

CSV использует UTF-8 (допустим BOM), запятые и заголовок `visit_id,studio_id,trainer_id,visited_at,service_type,amount` в указанном порядке. Генератор пишет даты с суффиксом `Z`. Все поля обязательны, внешние пробелы в значениях удаляются при валидации.

| Поле | Формат |
| --- | --- |
| `visit_id`, `studio_id`, `trainer_id` | Строковые идентификаторы до 64 символов |
| `visited_at` | ISO 8601 с точностью до секунды и обязательным смещением, например `2026-01-02T09:00:00Z` или `2026-01-02T12:00:00+03:00`. День отчёта определяется по UTC |
| `service_type` | Строка до 64 символов, например `yoga` |
| `amount` | Рубли, от `0` до `9999999999.99`. Десятичная точка, до двух знаков после неё. В Python используется `Decimal`, в PostgreSQL — `numeric(12, 2)` |

## Импорт и повторный запуск

- SHA-256 вычисляется по исходным байтам. Файлы с одинаковым содержимым считаются одним импортом, даже если изменилось имя. Журнал хранит имя первого файла, время записи и счётчики.
- `accepted` — число вставленных посещений, `rejected` — сумма невалидных строк и конфликтов, `duplicates` — число точных дублей, `conflicts` — число конфликтов внутри `rejected`. Точный дубль определяется после нормализации полей, например два смещения, задающие один момент, эквивалентны.
- `rejected_rows` хранит строку CSV с исходным форматированием и причину. `visit_conflicts` хранит исходную запись, `visit_id` и список полей, отличающихся от уже сохранённого посещения. Номер указывает на первую физическую строку CSV-записи, заголовок занимает строку № 1.
- Запись в `processed_files`, посещения, отклонения и конфликты фиксируются одной транзакцией на файл. Уникальность SHA-256 защищает от параллельной обработки тех же байтов, а первичный ключ `visits.visit_id` — от повторной вставки посещения. При конфликте сохраняются значения первой вставки.
- Неверный заголовок, повреждённая кодировка, NUL, синтаксическая ошибка CSV или ошибка чтения приводят к сбою импорта файла. Неверное число полей в отдельной записи считается ошибкой строки. Причина сбоя файла попадает в лог Airflow. Успешные транзакции других файлов сохраняются.
- DAG `studio_visits_daily` запускается ежедневно в 06:00 UTC. XCom переносит список имён файлов. При временной ошибке Airflow делает до двух повторов задачи с интервалом 30 секунд. Если структура CSV неверна, задача пытается обработать остальные файлы и завершает запуск с ошибкой. Отчёт обновляется после успешной обработки набора файлов.

## Отчёт и план запроса

`studio_daily_summary` — материализованное представление с числом посещений, дневной выручкой и выручкой за текущий и шесть предыдущих календарных дней. Окно `RANGE` работает по датам, поэтому пропуск дня без посещений не растягивает период. В отчёте отображаются даты, в которые у студии были посещения.

Следующая команда создаёт 500 000 синтетических посещений во временной таблице и выполняет один запрос по студии и восьмидневному диапазону до и после добавления индекса `(studio_id, visited_at)`.

```sh
docker compose exec -T postgres psql -X -U studio -d studio < sql/03_explain.sql
```

На PostgreSQL 17.12 под macOS ARM64 исходный план использовал `Seq Scan`, а после добавления индекса — `Bitmap Index Scan` и `Bitmap Heap Scan`. Оба плана вернули 80 строк. Фактический вывод включает буферы и времена одного измерения. [Планы EXPLAIN](docs/explain.md)

## Тесты

Полный набор в Docker Compose использует настоящий PostgreSQL. Каждый интеграционный тест создаёт свою схему и удаляет её после завершения.

```sh
docker compose --profile test run --rm --build tests
```

Unit-тесты можно запустить на Python 3.12 без Docker и PostgreSQL. Чтобы выполнить весь набор локально, запустите PostgreSQL, укажите строку подключения через `TEST_DATABASE_URL` и уберите `-m 'not integration'`. Роли тестов нужно разрешение `CREATE` в указанной базе.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
.venv/bin/python -m pytest -q -m 'not integration'
```
