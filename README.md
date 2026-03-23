# sps_test_project

## Quick Start

1. **Install Python**

2. **Install dependencies** from repository root:

```powershell
pip install -r requirements.txt
```

3. **Configure `.env`** (OAuth values).

4. **Run the server** (you must be connected to the **SPS** network to obtain tokens):

```powershell
manage.py migrate
manage.py runserver
```

**Root path:** http://127.0.0.1:8000/

**API specification:** `openapi.yaml` (for Swagger / Redoc).
