# Avito Services Monitor (HTTP + BeautifulSoup)

Скрипт собирает выдачу Avito по заданным поисковым URL (например, ремонт компьютеров/ноутбуков) и сохраняет результаты в CSV.

## Что делает

- Берёт список URL из `config.yaml`.
- Для каждого URL проходит `N` страниц (по умолчанию 10).
- Из карточек объявлений извлекает:
  - `collected_at` (UTC ISO)
  - `query_label`
  - `city_label`
  - `page`
  - `position`
  - `title`
  - `price_value`
  - `price_text`
  - `location_text`
  - `url` (канонический)
  - `seller_name`
- Сохраняет файл в: `data/YYYY-MM-DD/avito_<label>_<timestamp>.csv`.
- Дедуплицирует объявления по `url` в рамках одного запуска.
- Использует устойчивые HTTP-запросы: retry, timeout, rotation User-Agent, задержки 2–6 секунд.

## Установка (Windows)

1. Установите Python 3.10+.
2. Откройте PowerShell в папке проекта.
3. Создайте и активируйте виртуальное окружение:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

4. Установите зависимости:

```powershell
pip install -r requirements.txt
```

## Настройка

1. Скопируйте пример конфига:

```powershell
copy config.example.yaml config.yaml
```

2. Отредактируйте `config.yaml` под свои URL.

Пример структуры:

```yaml
default_pages: 10
min_delay_seconds: 2
max_delay_seconds: 6

queries:
  - query_label: remont-pc
    city_label: moscow
    url: "https://www.avito.ru/..."
    pages: 10
```

## Запуск

```powershell
python avito_monitor.py --config config.yaml
```

После завершения путь к CSV будет выведен в консоль.

## Изменение селекторов

Все CSS-селекторы находятся в словаре `SELECTORS` в `avito_monitor.py` — их легко обновлять при изменении верстки Avito.

## Важно

- Скрипт работает только через HTTP (`requests`) и `BeautifulSoup`.
- Если отдельные поля не найдены (цена/продавец и т. п.), в CSV сохраняется пустое значение, скрипт не падает.
