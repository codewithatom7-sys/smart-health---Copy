from pydantic import BaseModel
from datetime import date as date_type
from typing import List


class StateCreate(BaseModel):
    name: str

class StateOut(BaseModel):
    id: int
    name: str
    code: int
    class Config:
        from_attributes = True


class DistrictCreate(BaseModel):
    name: str
    state_id: int

class DistrictOut(BaseModel):
    id: int
    name: str
    code: int
    state_id: int
    class Config:
        from_attributes = True


class FacilityCreate(BaseModel):
    name: str
    type: str
    district_id: int

class FacilityOut(BaseModel):
    id: int
    name: str
    code: int
    type: str
    district_id: int
    class Config:
        from_attributes = True


class DepartmentCreate(BaseModel):
    name: str
    facility_id: int

class DepartmentOut(BaseModel):
    id: int
    name: str
    code: int
    facility_id: int
    class Config:
        from_attributes = True


class UserCreate(BaseModel):
    name: str
    email: str
    password: str
    facility_id: int | None = None
    roles: List[str]

class UserOut(BaseModel):
    id: int
    name: str
    email: str
    facility_id: int | None
    roles: List[str]
    class Config:
        from_attributes = True


class LoginRequest(BaseModel):
    email: str
    password: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class PatientCreate(BaseModel):
    name: str
    aadhaar: str
    phone: str
    dob: date_type | None = None

class VisitCreate(BaseModel):
    patient: PatientCreate
    facility_id: int
    department_id: int

class VisitOut(BaseModel):
    id: int
    patient_id: int
    facility_id: int
    department_id: int
    turn_no: int
    visit_code: str
    visit_date: date_type
    class Config:
        from_attributes = True


class MedicineCreate(BaseModel):
    name: str

class MedicineOut(BaseModel):
    id: int
    name: str
    class Config:
        from_attributes = True


class InventoryCreate(BaseModel):
    facility_id: int
    medicine_id: int
    available_stock: int
    minimum_stock: int = 10

class InventoryOut(BaseModel):
    id: int
    facility_id: int
    medicine_id: int
    available_stock: int
    held_stock: int
    minimum_stock: int
    class Config:
        from_attributes = True


class PrescriptionCreate(BaseModel):
    visit_id: int
    medicine_id: int
    quantity: int
    case_history: str | None = None

class PrescriptionOut(BaseModel):
    id: int
    visit_id: int
    medicine_id: int
    quantity: int
    doctor_id: int
    status: str
    case_history: str | None
    class Config:
        from_attributes = True


class TestOrderCreate(BaseModel):
    visit_id: int
    test_name: str

class TestOrderOut(BaseModel):
    id: int
    visit_id: int
    test_name: str
    ordered_by: int
    status: str
    class Config:
        from_attributes = True


class BedCreate(BaseModel):
    facility_id: int
    ward: str

class BedOut(BaseModel):
    id: int
    facility_id: int
    ward: str
    status: str
    current_visit_id: int | None
    class Config:
        from_attributes = True

class AdmitRequest(BaseModel):
    visit_id: int
    ward: str
    priority_level: str = "medium"

class WaitlistOut(BaseModel):
    id: int
    visit_id: int
    facility_id: int
    priority_level: str
    class Config:
        from_attributes = True

class AttendanceOut(BaseModel):
    id: int
    doctor_id: int
    facility_id: int
    date: date_type
    status: str
    class Config:
        from_attributes = True

class ShipmentCreate(BaseModel):
    to_facility_id: int
    medicine_id: int
    quantity: int