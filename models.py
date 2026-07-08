from sqlalchemy import Column, Integer, String, ForeignKey, Date
from sqlalchemy.orm import relationship
from database import Base
from datetime import date


class State(Base):
    __tablename__ = "states"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, nullable=False)
    code = Column(Integer, unique=True, nullable=False)

    districts = relationship("District", back_populates="state")


class District(Base):
    __tablename__ = "districts"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    code = Column(Integer, nullable=False)
    state_id = Column(Integer, ForeignKey("states.id"), nullable=False)

    state = relationship("State", back_populates="districts")
    facilities = relationship("Facility", back_populates="district")


class Facility(Base):
    __tablename__ = "facilities"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    code = Column(Integer, nullable=False)
    type = Column(String, nullable=False)
    district_id = Column(Integer, ForeignKey("districts.id"), nullable=False)

    district = relationship("District", back_populates="facilities")
    departments = relationship("Department", back_populates="facility")


class Department(Base):
    __tablename__ = "departments"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    code = Column(Integer, nullable=False)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False)

    facility = relationship("Facility", back_populates="departments")


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=True)
    district_id = Column(Integer, ForeignKey("districts.id"), nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    facility = relationship("Facility", foreign_keys=[facility_id])
    roles = relationship("UserRole", back_populates="user")


class UserRole(Base):
    __tablename__ = "user_roles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    role_name = Column(String, nullable=False)

    user = relationship("User", back_populates="roles")


class Patient(Base):
    __tablename__ = "patients"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    aadhaar = Column(String, unique=True, nullable=False)
    phone = Column(String, nullable=False)
    dob = Column(Date, nullable=True)


class Visit(Base):
    __tablename__ = "visits"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=False)
    turn_no = Column(Integer, nullable=False)
    visit_code = Column(String, nullable=False)
    visit_date = Column(Date, default=date.today, nullable=False)

    patient = relationship("Patient")
    facility = relationship("Facility")
    department = relationship("Department")


class Medicine(Base):
    __tablename__ = "medicines"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, nullable=False)


class Inventory(Base):
    __tablename__ = "inventory"

    id = Column(Integer, primary_key=True, index=True)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False)
    medicine_id = Column(Integer, ForeignKey("medicines.id"), nullable=False)
    available_stock = Column(Integer, default=0, nullable=False)
    held_stock = Column(Integer, default=0, nullable=False)
    minimum_stock = Column(Integer, default=10, nullable=False)

    facility = relationship("Facility")
    medicine = relationship("Medicine")


class Prescription(Base):
    __tablename__ = "prescriptions"

    id = Column(Integer, primary_key=True, index=True)
    visit_id = Column(Integer, ForeignKey("visits.id"), nullable=False)
    medicine_id = Column(Integer, ForeignKey("medicines.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    doctor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(String, default="pending", nullable=False)
    case_history = Column(String, nullable=True)
    created_at = Column(String, nullable=True)

    visit = relationship("Visit")
    medicine = relationship("Medicine")


class TestOrder(Base):
    __tablename__ = "test_orders"

    id = Column(Integer, primary_key=True, index=True)
    visit_id = Column(Integer, ForeignKey("visits.id"), nullable=False)
    test_name = Column(String, nullable=False)
    ordered_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    status = Column(String, default="ordered", nullable=False)

    visit = relationship("Visit")


class Bed(Base):
    __tablename__ = "beds"

    id = Column(Integer, primary_key=True, index=True)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False)
    ward = Column(String, nullable=False)
    status = Column(String, default="empty", nullable=False)
    current_visit_id = Column(Integer, ForeignKey("visits.id"), nullable=True)
    offered_at = Column(String, nullable=True)

    facility = relationship("Facility")


class Waitlist(Base):
    __tablename__ = "waitlist"

    id = Column(Integer, primary_key=True, index=True)
    visit_id = Column(Integer, ForeignKey("visits.id"), nullable=False)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False)
    priority_level = Column(String, nullable=False)
    added_at = Column(String, nullable=True)

    visit = relationship("Visit")

class RedistributionSuggestion(Base):
    __tablename__ = "redistribution_suggestions"

    id = Column(Integer, primary_key=True, index=True)
    from_facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False)
    to_facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False)
    medicine_id = Column(Integer, ForeignKey("medicines.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    status = Column(String, default="pending", nullable=False)  # pending, approved, rejected, completed

class Attendance(Base):
    __tablename__ = "attendance"

    id = Column(Integer, primary_key=True, index=True)
    doctor_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False)
    date = Column(Date, nullable=False)
    status = Column(String, nullable=False)  # present, absent

class Shipment(Base):
    __tablename__ = "shipments"

    id = Column(Integer, primary_key=True, index=True)
    from_facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False) # District Pool (e.g., ID 0)
    to_facility_id = Column(Integer, ForeignKey("facilities.id"), nullable=False)
    medicine_id = Column(Integer, ForeignKey("medicines.id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    status = Column(String, default="pending") # pending, received