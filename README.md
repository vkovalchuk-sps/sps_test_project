# SPS Transformation Designer — тестовий клієнт

Мінімальний проєкт: OAuth 2.0 (користувацький access/refresh) і GET JSON з Transformation Designer API.

Код OAuth зібрано в каталозі **`oauth/`** (пакет `oauth`).

## Що потрібно заздалегідь

- **Python 3.7+** і `pip`
- У Auth0 (tenant на кшталт `auth.test.spsapps.net`) — **Web Service Application** з `client_id` / `client_secret`
- У цьому Application у **Allowed Callback URLs** додано **точно** той самий URI, що в `.env` (для локалки зазвичай `http://127.0.0.1:8765/callback`)

## 1. Клонування / каталог

```powershell
cd c:\Users\vkovalchuk\Desktop\sps_test_project
```

Запускайте скрипти з **кореня проєкту**, щоб імпорт `oauth` і шлях до `.env` були коректні.

**Важливо:** для цього проєкту **завжди** використовуйте **лише** віртуальне середовище **`.venv`** (не глобальний Python). У терміналі — після активації або явно `.\.venv\Scripts\python.exe` (Windows) / `.venv/bin/python` (Unix). У Cursor / VS Code обраний інтерпретатор задається в **`.vscode/settings.json`**.

## 2. Віртуальне середовище (Python 3.12.10)

Потрібен **`.venv`** у корені на **Python 3.12.x**; у корені є файл **`.python-version`** з `3.12.10` (для pyenv / як орієнтир).

**Windows (PowerShell)** — автоматично шукає `py -3.12.10`, інакше `py -3.12`, ставить залежності з `requirements.txt`:

```powershell
cd c:\Users\vkovalchuk\Desktop\sps_test_project
.\scripts\create_venv.ps1
# пересоздати без запиту:  .\scripts\create_venv.ps1 -Force
.\.venv\Scripts\Activate.ps1
```

Якщо **немає** саме 3.12.10 — встановіть [Python 3.12.10](https://www.python.org/downloads/release/python-31210/) з галочкою *py launcher*, або тимчасово використайте наявний 3.12.x (`py -3.12`).

**Linux/macOS:**

```bash
chmod +x scripts/create_venv.sh
./scripts/create_venv.sh
source .venv/bin/activate
```

**Вручну:**

```powershell
py -3.12.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Без 3.12 (наприклад системний Python 3.7): `pip install -r requirements-legacy-py37.txt` — старіші версії Django (без гарантій для всього проєкту).

## 3. Конфігурація `.env`

```powershell
copy .env.example .env
```

Відредагуйте `.env`:

| Змінна | Призначення |
|--------|-------------|
| `OAUTH_CLIENT_ID`, `OAUTH_CLIENT_SECRET` | з Auth0 Application |
| `OAUTH_REDIRECT_URI` | напр. `http://127.0.0.1:8765/callback` (має збігатися з Allowed Callback URLs) |
| `OAUTH_AUDIENCE` | зазвичай `https://spscommerce.com` |
| `OAUTH_SCOPE` | для refresh: `openid profile email offline_access` |
| `OAUTH_AUTO_AUTHORIZE` | `1` (за замовчуванням) — при відсутності/помилці refresh запускається Authorization Code (локальний callback); для CI / без інтерактиву: `0` + валідний refresh |
| `OAUTH_OPEN_BROWSER` | `1` (за замовч.) — автоматично відкрити URL логіну; `0` — лише друк URL у консолі |
| `OAUTH_BROWSER_BACKGROUND` | `0` (за замовч.) — видиме вікно логіну; `1` — фон/мінімізація (на Windows логін часто ховається в панелі завдань) |
| `OAUTH_CALLBACK_TIMEOUT` | секунди очікування redirect на `OAUTH_REDIRECT_URI` після друку URL (за замовч. `600`). Поки логін не завершено, процес **чекає** на локальний порт — це очікувана поведінка |
| `OAUTH_TOKEN_PATH` | напр. `.oauth_tokens.json` — сюди зберігається `refresh_token` після логіну (файл у `.gitignore`) |

## 4. Запуск «все в одному»

```powershell
.\.venv\Scripts\python.exe fetch_transformation_packages.py
```

Пакет **`oauth`** (`oauth/sps_oauth.py`) сам:

1. Бере **`OAUTH_ACCESS_TOKEN`**, якщо задано.
2. Інакше оновлює access через **`OAUTH_REFRESH_TOKEN`** або **`refresh_token` з `OAUTH_TOKEN_PATH`**.
3. Якщо refresh немає або він відкликаний — за **`OAUTH_AUTO_AUTHORIZE=1`** запускається Authorization Code: відкривається сторінка логіну (за замовч. **видиме** вікно); після успішного входу IdP перенаправляє на `OAUTH_REDIRECT_URI`. Локальний сервер слухає `0.0.0.0:порт`, щоб спрацювали і `127.0.0.1`, і `localhost`. Refresh зберігається в **`OAUTH_TOKEN_PATH`**, якщо шлях заданий.
4. Якщо браузер вимкнено (`OAUTH_AUTO_AUTHORIZE=0`) і refresh немає — використовується **`client_credentials`** (часто не підходить для internal API).

Вивід скрипта — JSON пакетів. **Org** у шляху API:

```powershell
$env:SPS_ORG_ID="140981461816707381848392334813702103460"; .\.venv\Scripts\python.exe fetch_transformation_packages.py
```

Або в `.env`: `SPS_ORG_ID=...` (рядок без `#`).

## 5. Окремо: лише OAuth (без виклику API)

```powershell
.\.venv\Scripts\python.exe -m oauth.authorize_local
```

Корисно, якщо потрібен лише JSON токенів у консолі; для щоденної роботи зазвичай достатньо кроку 4.

### Зовсім без браузера в автоматичних запусках

Потрібен **дійсний** `OAUTH_REFRESH_TOKEN` (або `.oauth_tokens.json`) і **`OAUTH_AUTO_AUTHORIZE=0`**. Тоді скрипт ніколи не підніме локальний callback і не чекатиме логіну. Після закінчення терміну дії / відкликання refresh оновіть токен один раз (наприклад на іншій машині або тимчасово `OAUTH_AUTO_AUTHORIZE=1`).

## 6. Діагностика

- У **Windows / Code Runner**, якщо в логах замість кирилиці з’являються `\u043d...`, у `oauth/sps_oauth.py` вже вмикається UTF-8 для `stdout`/`stderr`; додатково можна задати змінну середовища **`PYTHONIOENCODING=utf-8`** перед запуском.
- **`OAUTH_DEBUG=1`** у `.env` — після отримання access token у stderr друкується розкодований JWT (без перевірки підпису).
- Тимчасово **`OAUTH_ACCESS_TOKEN=`** — обійти OAuth і підставити Bearer з Postman/curl (короткоживучий токен).

## Типові проблеми

- **403 на token endpoint** з текстом про `openid` / scopes — для `client_credentials` не змішуйте з `OAUTH_SCOPE`; для користувацького потоку використовуйте `.\.venv\Scripts\python.exe -m oauth.authorize_local` + refresh.
- **401 Invalid token** на `integration.api.sps-internal.com` — часто потрібен саме **user** JWT (`http://sps/user-id` у токені), не M2M; використовуйте refresh/access після логіну.
- **`OAUTH_REDIRECT_URI` має бути http(s)** — перевірте, що немає опечатки на кшталт `hhttp://`.

## Django: веб + REST API

Потрібні ті самі змінні OAuth у `.env` і **`SPS_ORG_ID`** (організація для шляху `/orgs/{id}/packages/`). Назву організації (**`orgName`**) на головній і для підбору DRE бере **`GET {SPS_IDENTITY_BASE}/identity/orgs/{org_id}/`** (Bearer той самий, що для Designer); база за замовчуванням **`https://test.id.spsc.io`**, перевизначення — **`SPS_IDENTITY_BASE`** у `.env`. Паралельні **`requests`** до SPS/DRE (кілька org, partnerships detail, contents пакетів) — **`SPS_HTTP_PARALLEL_WORKERS`** у `.env` (за замовч. **8**, мінімум 1).

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver
```

| URL | Опис |
|-----|------|
| http://127.0.0.1:8000/ | HTML: **Document rules company id** + partnerships; **designs** згорнуто (`+`); кожен design — `+` з полями з sps-view **viewedSchema** (prod) + **Show design structure** |
| http://127.0.0.1:8000/partnerships/?dre_company_id=… | HTML: список partnerships; **ⓘ** — lazy `GET /dre/v2/partnerships/{id}` + Document rules (`+` на кожному rule) |
| http://127.0.0.1:8000/api/dre/partnership/{partnership_id}/ | JSON: partnership (**sender**, **receiver**, **documentType**) + **rules** (поля Document Rule зі скріншоту + nested sender/receiver/documentType) |
| http://127.0.0.1:8000/api/packages/ | JSON **масив**: **`designs`** — елементи `{ artifact_name, prod_viewed_schema }` (з sps-view); також **`partnerships`** тощо |
| http://127.0.0.1:8000/design/tree/?org_id=…&package=… | HTML: дерево **sps-view** (розгортання `+`) з `…/packages/{name}/contents/?bundle=reportView` |
| http://127.0.0.1:8000/design/trees/rules/?org_id=…&dre_company_id=… | HTML: **усі** designs орг. з ярликами **criteria / fieldToModify / fieldToMatch** на нодах; внизу — правила без відповідної ноди; **Add (update) to DB** / **Remove from DB** (SQLite) |
| http://127.0.0.1:8000/api/design/trees/rules/persist/ | **POST** JSON `{ org_id, dre_company_id, artifact_name, root }` — зберегти ноди з DR; **DELETE** з тим самим JSON без `root` — видалити зріз |
| http://127.0.0.1:8000/api/design/trees/rules/report/ | **GET** Excel або JSON: лише повторювані `org_id` та `dre_company_id` (без `org_ids` / `dre_company_ids` і без ком у значенні); опційно `format=json` |
| http://127.0.0.1:8000/api/design/tree/?org_id=…&package=… | JSON: `Design` — `root` з полями `name`, `level`, `parent_name`, `children`, `dre_rules` (поки порожній список) |

Базовий хост у прикладах: `http://127.0.0.1:8000`. Усі виклики до SPS/DRE виконує сервер з OAuth з `.env` (клієнту Bearer не потрібен). Для **POST** / **DELETE** з браузера потрібен **CSRF** (`X-CSRFToken` + cookie `csrftoken`); з **curl** без сесії зручніше тимчасово вимкнути перевірку або викликати через браузер.

### Перелік API ендпоінтів (JSON / файли)

| Метод | Шлях | Призначення |
|-------|------|-------------|
| **GET** | `/api/packages/` | Масив блоків по організаціях: designs, DRE id, partnerships, paging |
| **GET** | `/api/design/tree/` | Одне дерево sps-view для пакета (без Document rules на нодах) |
| **GET** | `/api/dre/partnership/<partnership_id>/` | Деталь partnership + нормалізовані Document rules |
| **POST** | `/api/design/trees/rules/persist/` | Зберегти в SQLite ноди з DR для одного дизайну |
| **DELETE** | `/api/design/trees/rules/persist/` | Видалити збережений зріз (тіло JSON без `root`) |
| **GET** | `/api/design/trees/rules/report/` | Завантаження Excel або JSON-звіту по деревах + DR |

**HTML (не REST, для людини):** `/`, `/partnerships/`, `/design/tree/`, `/design/trees/rules/`.

#### 1. GET `/api/packages/`

Параметри: **`org_id`** (можна кілька разів), або **`org_ids=id1,id2`**, або без параметрів — тоді **`SPS_ORG_ID`** з `.env`.

```http
GET /api/packages/?org_id=140981461816707381848392334813702103460
GET /api/packages/?org_id=ORG_A&org_id=ORG_B
GET /api/packages/?org_ids=ORG_A,ORG_B
```

#### 2. GET `/api/design/tree/`

Параметри: **`org_id`**, **`package`** (artifactName дизайну).

```http
GET /api/design/tree/?org_id=140981461816707381848392334813702103460&package=MyDesignName
```

#### 3. GET `/api/dre/partnership/<partnership_id>/`

```http
GET /api/dre/partnership/550e8400-e29b-41d4-a716-446655440000/
```

#### 4. POST `/api/design/trees/rules/persist/`

`Content-Type: application/json`. Поля: **`org_id`**, **`dre_company_id`**, **`artifact_name`**, **`root`** — об’єкт кореня дерева (як у відповіді після прикріплення правил на сторінці trees/rules).

```json
{
  "org_id": "140981461816707381848392334813702103460",
  "dre_company_id": "123456789",
  "artifact_name": "MyDesign",
  "root": { "name": "…", "level": 0, "children": [], "dre_rules": [] }
}
```

#### 5. DELETE `/api/design/trees/rules/persist/`

Тіло JSON (DRF не парсить body для DELETE у всіх клієнтах однаково — тут сервер читає `request.body`):

```json
{
  "org_id": "140981461816707381848392334813702103460",
  "dre_company_id": "123456789",
  "artifact_name": "MyDesign"
}
```

#### 6. GET `/api/design/trees/rules/report/`

Параметри: лише **повторювані** **`org_id=…`** та **`dre_company_id=…`** (окремий query-параметр на кожне значення). Параметри **`org_ids`**, **`dre_company_ids`** і значення з **комою** в одному `org_id` / `dre_company_id` **не підтримуються** (повертається 400). **`format=json`** — замість `.xlsx` повернути JSON.

- **Один** `dre_company_id` — той самий DRE для всіх перелічених org.
- **Кілька** `dre_company_id` — **стільки ж, скільки org** (після дедуплікації `org_id`), у **тій самій послідовності**.

```http
GET /api/design/trees/rules/report/?org_id=ORG1&org_id=ORG2&dre_company_id=DRE_A&dre_company_id=DRE_B
GET /api/design/trees/rules/report/?org_id=ORG1&org_id=ORG2&dre_company_id=DRE_SHARED&format=json
```

Відповідь за замовчуванням: файл **`design-rules-report-YYYYMMDD-HHMMSS.xlsx`**.

Проєкт: `config/`, додаток: **`link_document_rules_app/`** (`link_document_rules_app/services/` — Identity, Transformation Designer, DRE, дерева sps-view (`design_tree.py`), прикріплення правил (`dre_rule_attach.py`), **ThreadPoolExecutor**).

## Файли

| Шлях | Роль |
|------|------|
| `oauth/` | пакет OAuth 2.0 |
| `oauth/sps_oauth.py` | refresh, authorization code, client_credentials, збереження токенів |
| `oauth/authorize_local.py` | CLI: лише Authorization Code (`.\.venv\Scripts\python.exe -m oauth.authorize_local`) |
| `config/` | налаштування Django |
| `link_document_rules_app/` | Django-додаток: SPS packages + HTML + `/api/packages/` |
| `link_document_rules_app/services/` | HTTP-клієнти та оркестрація (`identity`, `transformation_designer`, `dre`, `org_blocks`, `build_design_trees`, `db_operations`, `excel_report`, …) |
| `manage.py` | Django CLI |
| `fetch_transformation_packages.py` | `oauth.get_access_token()` → GET packages JSON |
| `requirements.txt` | залежності (у т.ч. Django 3.2 для Python 3.7) |
| `.vscode/settings.json` | інтерпретатор Python → `.venv` (Cursor / VS Code, Windows) |
| `pyrightconfig.json` | Pyright / аналіз: venv `.venv` |
| `AGENTS.md` | нагадування для агентів: завжди `.venv` |
| `.cursor/rules/use-dot-venv.mdc` | правило Cursor: команди через `.venv` |
