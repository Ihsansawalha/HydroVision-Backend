from datetime import datetime, date
from pydantic import BaseModel, Field, ConfigDict

class ReadingCreate(BaseModel):
    dam_id: int
    source_id: int
    sensor_id: int | None = None
    water_level_m: float = Field(ge=0)
    reading_time: datetime | None = None

class ReadingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    reading_id: int
    dam_id: int
    source_id: int
    sensor_id: int | None
    water_level_m: float
    water_level_percentage: float
    reading_time: datetime

class ThresholdUpdate(BaseModel):
    high: float = Field(gt=0, le=100)
    low: float = Field(ge=0, lt=100)

class AlertStatusUpdate(BaseModel):
    status: str

class DamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    dam_id: int
    dam_name: str
    location: str
    maximum_water_level_m: float
    current_status: str

class LoginRequest(BaseModel):
    email: str
    password: str
