# API contract for Android / ML integration

Base URL during local development: `http://10.0.2.2:8000` from Android Emulator; `http://127.0.0.1:8000` from the same PC.

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Check API and database |
| GET | `/api/dams` | List dams |
| GET | `/api/dams/{dam_id}` | Dam details |
| GET | `/api/dashboard/{dam_id}` | Dashboard summary |
| GET | `/api/readings/latest?dam_id=1` | Latest reading |
| GET | `/api/readings?dam_id=1&limit=100` | Historical readings |
| POST | `/api/readings` | Ingest reading and generate threshold alerts |
| GET | `/api/alerts?dam_id=1` | Alerts |
| PATCH | `/api/alerts/{alert_id}/status` | Update alert status |
| PUT | `/api/dams/{dam_id}/thresholds` | Set HIGH/LOW thresholds |
| GET | `/api/predictions?dam_id=1` | Saved ML predictions |

POST reading body:
```json
{
  "dam_id": 1,
  "source_id": 3,
  "sensor_id": null,
  "water_level_m": 72.5,
  "reading_time": "2026-12-20T10:00:00"
}
```

PUT thresholds body:
```json
{"high": 80, "low": 20}
```
