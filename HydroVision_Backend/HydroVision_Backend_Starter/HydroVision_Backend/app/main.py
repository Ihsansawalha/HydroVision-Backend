from datetime import datetime, timedelta
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.database import get_db
from app.schemas import ReadingCreate, ThresholdUpdate, AlertStatusUpdate

app = FastAPI(title="HydroVision API", version="1.0.0",
              description="Backend for HydroVision Smart Dam Monitoring & Prediction System")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_credentials=False,
    allow_methods=["*"], allow_headers=["*"],
)

@app.get("/")
def root():
    return {"project": "HydroVision", "api": "running", "docs": "/docs"}

@app.get("/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database connection failed: {str(exc)}")

@app.get("/api/dams")
def list_dams(db: Session = Depends(get_db)):
    rows = db.execute(text('''SELECT "Dam_ID" AS dam_id, "Dam_Name" AS dam_name,
        "Location" AS location, "Maximum_Water_Level_M" AS maximum_water_level_m,
        "Current_Status" AS current_status FROM "DAM" ORDER BY "Dam_ID"''')).mappings().all()
    return [dict(r) for r in rows]

@app.get("/api/dams/{dam_id}")
def get_dam(dam_id: int, db: Session = Depends(get_db)):
    row = db.execute(text('''SELECT "Dam_ID" AS dam_id, "Dam_Name" AS dam_name,
        "Location" AS location, "Maximum_Water_Level_M" AS maximum_water_level_m,
        "Current_Status" AS current_status FROM "DAM" WHERE "Dam_ID"=:id'''), {"id": dam_id}).mappings().first()
    if not row:
        raise HTTPException(404, "Dam not found")
    return dict(row)

@app.get("/api/readings/latest")
def latest_reading(dam_id: int = 1, db: Session = Depends(get_db)):
    row = db.execute(text('''SELECT r."Reading_ID" AS reading_id, r."Dam_ID" AS dam_id,
        r."Source_ID" AS source_id, r."Sensor_ID" AS sensor_id,
        r."Water_Level_M" AS water_level_m,
        r."Water_Level_Percentage" AS water_level_percentage,
        r."Reading_Time" AS reading_time
        FROM "WATER_READING" r WHERE r."Dam_ID"=:dam
        ORDER BY r."Reading_Time" DESC LIMIT 1'''), {"dam": dam_id}).mappings().first()
    return dict(row) if row else {"message": "No data available"}

@app.get("/api/readings")
def list_readings(dam_id: int = 1, limit: int = Query(100, ge=1, le=1000),
                  start: datetime | None = None, end: datetime | None = None,
                  db: Session = Depends(get_db)):
    sql = '''SELECT "Reading_ID" AS reading_id, "Dam_ID" AS dam_id,
        "Source_ID" AS source_id, "Sensor_ID" AS sensor_id,
        "Water_Level_M" AS water_level_m,
        "Water_Level_Percentage" AS water_level_percentage,
        "Reading_Time" AS reading_time
        FROM "WATER_READING" WHERE "Dam_ID"=:dam'''
    params = {"dam": dam_id, "limit": limit}
    if start:
        sql += ' AND "Reading_Time">=:start'; params["start"] = start
    if end:
        sql += ' AND "Reading_Time"<=:end'; params["end"] = end
    sql += ' ORDER BY "Reading_Time" DESC LIMIT :limit'
    rows = db.execute(text(sql), params).mappings().all()
    return [dict(r) for r in rows]

@app.post("/api/readings", status_code=201)
def create_reading(payload: ReadingCreate, db: Session = Depends(get_db)):
    dam = db.execute(text('''SELECT "Maximum_Water_Level_M" AS max_level
        FROM "DAM" WHERE "Dam_ID"=:id'''), {"id": payload.dam_id}).mappings().first()
    if not dam:
        raise HTTPException(404, "Dam not found")
    source = db.execute(text('SELECT 1 FROM "DATA_SOURCE" WHERE "Source_ID"=:id'),
                        {"id": payload.source_id}).first()
    if not source:
        raise HTTPException(400, "Unknown data source")
    if payload.sensor_id is not None:
        sensor = db.execute(text('''SELECT 1 FROM "SENSOR_DEVICE"
            WHERE "Sensor_ID"=:sid AND "Dam_ID"=:did'''),
            {"sid": payload.sensor_id, "did": payload.dam_id}).first()
        if not sensor:
            raise HTTPException(400, "Sensor does not belong to this dam")
    max_level = float(dam["max_level"])
    if payload.water_level_m > max_level:
        raise HTTPException(422, "water_level_m cannot exceed dam maximum capacity")
    pct = round(payload.water_level_m / max_level * 100, 2)
    reading_time = payload.reading_time or datetime.utcnow()
    result = db.execute(text('''INSERT INTO "WATER_READING"
        ("Dam_ID","Source_ID","Sensor_ID","Water_Level_M","Water_Level_Percentage","Reading_Time")
        VALUES (:dam,:source,:sensor,:level,:pct,:time)
        RETURNING "Reading_ID"'''),
        {"dam": payload.dam_id, "source": payload.source_id, "sensor": payload.sensor_id,
         "level": payload.water_level_m, "pct": pct, "time": reading_time})
    reading_id = result.scalar_one()
    thresholds = db.execute(text('''SELECT "Threshold_ID" AS id,
        "Threshold_Type" AS kind, "Threshold_Value" AS value
        FROM "ALERT_THRESHOLD" WHERE "Dam_ID"=:dam AND "Is_Active"=TRUE'''),
        {"dam": payload.dam_id}).mappings().all()
    created_alerts = []
    for threshold in thresholds:
        kind, value = threshold["kind"], float(threshold["value"])
        crossed = (kind == "HIGH" and pct >= value) or (kind == "LOW" and pct <= value)
        if crossed:
            msg = f"Water level is {pct}%: {kind.lower()} threshold ({value}%) reached."
            alert_id = db.execute(text('''INSERT INTO "ALERT"
                ("Dam_ID","Reading_ID","Threshold_ID","Alert_Type","Message","Created_At","Status")
                VALUES (:dam,:reading,:threshold,:kind,:message,:created,'NEW')
                RETURNING "Alert_ID"'''),
                {"dam": payload.dam_id, "reading": reading_id, "threshold": threshold["id"],
                 "kind": kind, "message": msg, "created": reading_time}).scalar_one()
            created_alerts.append({"alert_id": alert_id, "type": kind, "message": msg})
    db.commit()
    return {"reading_id": reading_id, "dam_id": payload.dam_id,
            "water_level_m": payload.water_level_m, "water_level_percentage": pct,
            "reading_time": reading_time, "alerts_created": created_alerts}

@app.get("/api/alerts")
def list_alerts(dam_id: int = 1, limit: int = Query(100, ge=1, le=500),
                db: Session = Depends(get_db)):
    rows = db.execute(text('''SELECT "Alert_ID" AS alert_id, "Dam_ID" AS dam_id,
        "Reading_ID" AS reading_id, "Threshold_ID" AS threshold_id,
        "Alert_Type" AS alert_type, "Message" AS message,
        "Created_At" AS created_at, "Status" AS status
        FROM "ALERT" WHERE "Dam_ID"=:dam ORDER BY "Created_At" DESC LIMIT :limit'''),
        {"dam": dam_id, "limit": limit}).mappings().all()
    return [dict(r) for r in rows]

@app.patch("/api/alerts/{alert_id}/status")
def update_alert_status(alert_id: int, payload: AlertStatusUpdate, db: Session = Depends(get_db)):
    status = payload.status.upper()
    if status not in {"NEW", "ACKNOWLEDGED", "RESOLVED"}:
        raise HTTPException(422, "status must be NEW, ACKNOWLEDGED, or RESOLVED")
    result = db.execute(text('''UPDATE "ALERT" SET "Status"=:status
        WHERE "Alert_ID"=:id'''), {"status": status, "id": alert_id})
    if result.rowcount == 0:
        raise HTTPException(404, "Alert not found")
    db.commit()
    return {"alert_id": alert_id, "status": status}

@app.put("/api/dams/{dam_id}/thresholds")
def set_thresholds(dam_id: int, payload: ThresholdUpdate, db: Session = Depends(get_db)):
    if payload.low >= payload.high:
        raise HTTPException(422, "low threshold must be lower than high threshold")
    if not db.execute(text('SELECT 1 FROM "DAM" WHERE "Dam_ID"=:id'), {"id": dam_id}).first():
        raise HTTPException(404, "Dam not found")
    for kind, value in (("HIGH", payload.high), ("LOW", payload.low)):
        db.execute(text('''INSERT INTO "ALERT_THRESHOLD"
            ("Dam_ID","Threshold_Type","Threshold_Value","Is_Active")
            VALUES (:dam,:kind,:value,TRUE)
            ON CONFLICT ("Dam_ID","Threshold_Type") DO UPDATE
            SET "Threshold_Value"=EXCLUDED."Threshold_Value", "Is_Active"=TRUE'''),
            {"dam": dam_id, "kind": kind, "value": value})
    db.commit()
    return {"dam_id": dam_id, "high": payload.high, "low": payload.low}

@app.get("/api/predictions")
def predictions(dam_id: int = 1, limit: int = Query(30, ge=1, le=365),
                db: Session = Depends(get_db)):
    rows = db.execute(text('''SELECT p."Prediction_ID" AS prediction_id,
        p."Dam_ID" AS dam_id, p."Model_ID" AS model_id,
        p."Predicted_Level_M" AS predicted_level_m,
        p."Predicted_Percentage" AS predicted_percentage,
        p."Prediction_Date" AS prediction_date, p."Generated_At" AS generated_at
        FROM "ML_PREDICTION" p WHERE p."Dam_ID"=:dam
        ORDER BY p."Prediction_Date" ASC LIMIT :limit'''),
        {"dam": dam_id, "limit": limit}).mappings().all()
    return [dict(r) for r in rows]

@app.get("/api/dashboard/{dam_id}")
def dashboard(dam_id: int, db: Session = Depends(get_db)):
    dam = get_dam(dam_id, db)
    latest = latest_reading(dam_id, db)
    alerts = list_alerts(dam_id, 5, db)
    return {"dam": dam, "latest_reading": latest, "recent_alerts": alerts}
