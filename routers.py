from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from database import get_db
import models
import models as models_module
import schemas
from datetime import datetime, timedelta
from auth import hash_password, verify_password, create_access_token, require_role, get_current_user
from sms import send_sms
from apscheduler.schedulers.background import BackgroundScheduler
from utils import get_next_code, get_next_turn_no, hold_stock, finalize_stock_issue, release_stock as release_stock_fn, recommend_redistribution, forecast_footfall
from ai_report import generate_daily_report

router = APIRouter()

ROLE_HIERARCHY = {
    "district_cmo": ["facility_head"],
    "facility_head": ["doctor", "nurse", "pharmacist", "clerk", "lab_tech", "receptionist", "medical_store"],
}

# ---------- STATE, DISTRICT, FACILITY, DEPARTMENT ----------
@router.post("/states", response_model=schemas.StateOut)
def create_state(state: schemas.StateCreate, db: Session = Depends(get_db)):
    code = get_next_code(db, models.State)
    new_state = models.State(name=state.name, code=code)
    db.add(new_state)
    db.commit()
    db.refresh(new_state)
    return new_state

@router.get("/states", response_model=list[schemas.StateOut])
def list_states(db: Session = Depends(get_db)):
    return db.query(models.State).all()

@router.post("/districts", response_model=schemas.DistrictOut)
def create_district(district: schemas.DistrictCreate, db: Session = Depends(get_db)):
    state = db.query(models.State).filter(models.State.id == district.state_id).first()
    if not state:
        raise HTTPException(status_code=404, detail="State not found")
    code = get_next_code(db, models.District, models.District.state_id, district.state_id)
    new_district = models.District(name=district.name, code=code, state_id=district.state_id)
    db.add(new_district)
    db.commit()
    db.refresh(new_district)
    return new_district

@router.get("/districts", response_model=list[schemas.DistrictOut])
def list_districts(db: Session = Depends(get_db)):
    return db.query(models.District).all()

@router.post("/facilities", response_model=schemas.FacilityOut)
def create_facility(facility: schemas.FacilityCreate, db: Session = Depends(get_db), current_user: dict = Depends(require_role(["district_cmo"]))):
    district = db.query(models.District).filter(models.District.id == facility.district_id).first()
    if not district:
        raise HTTPException(status_code=404, detail="District not found")
    if facility.district_id != current_user.get("district_id"):
        raise HTTPException(status_code=403, detail="You can only create facilities within your own district")
    code = get_next_code(db, models.Facility, models.Facility.district_id, facility.district_id)
    new_facility = models.Facility(name=facility.name, code=code, type=facility.type, district_id=facility.district_id)
    db.add(new_facility)
    db.commit()
    db.refresh(new_facility)
    return new_facility

@router.get("/facilities", response_model=list[schemas.FacilityOut])
def list_facilities(db: Session = Depends(get_db)):
    return db.query(models.Facility).all()

@router.post("/departments", response_model=schemas.DepartmentOut)
def create_department(department: schemas.DepartmentCreate, db: Session = Depends(get_db), current_user: dict = Depends(require_role(["district_cmo", "facility_head"]))):
    facility = db.query(models.Facility).filter(models.Facility.id == department.facility_id).first()
    if not facility:
        raise HTTPException(status_code=404, detail="Facility not found")
    if "facility_head" in current_user.get("roles", []) and department.facility_id != current_user.get("facility_id"):
        raise HTTPException(status_code=403, detail="You can only create departments within your own facility")
    code = get_next_code(db, models.Department, models.Department.facility_id, department.facility_id)
    new_department = models.Department(name=department.name, code=code, facility_id=department.facility_id)
    db.add(new_department)
    db.commit()
    db.refresh(new_department)
    return new_department

@router.get("/departments", response_model=list[schemas.DepartmentOut])
def list_departments(db: Session = Depends(get_db)):
    return db.query(models.Department).all()

# ---------- USERS & LOGIN ----------
@router.post("/users", response_model=schemas.UserOut)
def create_user(user: schemas.UserCreate, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    creator_roles = [r.lower().strip() for r in current_user.get("roles", [])]
    normalized_roles = [r.lower().strip() for r in user.roles]
    allowed_to_create = set()
    for creator_role in creator_roles:
        allowed_to_create.update(ROLE_HIERARCHY.get(creator_role, []))
    for role_name in normalized_roles:
        if role_name not in allowed_to_create:
            raise HTTPException(status_code=403, detail=f"You are not permitted to create a user with role '{role_name}'")
    if "facility_head" in creator_roles:
        if user.facility_id != current_user.get("facility_id"):
            raise HTTPException(status_code=403, detail="You can only create staff within your own facility")

    existing = db.query(models.User).filter(models.User.email == user.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    new_user = models.User(
        name=user.name, email=user.email, hashed_password=hash_password(user.password),
        facility_id=user.facility_id, created_by_user_id=current_user.get("user_id")
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    for role_name in normalized_roles:
        db.add(models.UserRole(user_id=new_user.id, role_name=role_name))
    db.commit()
    return schemas.UserOut(id=new_user.id, name=new_user.name, email=new_user.email, facility_id=new_user.facility_id, roles=[r.role_name for r in new_user.roles])

@router.post("/login", response_model=schemas.TokenResponse)
def login(credentials: schemas.LoginRequest, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.email == credentials.email).first()
    if not user or not verify_password(credentials.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    role_names = [r.role_name for r in user.roles]
    token = create_access_token({"user_id": user.id, "facility_id": user.facility_id, "district_id": user.district_id, "roles": role_names})
    return schemas.TokenResponse(access_token=token)

@router.get("/users/facility/{facility_id}", response_model=list[schemas.UserOut])
def get_facility_staff(facility_id: int, db: Session = Depends(get_db), current_user: dict = Depends(require_role(["facility_head", "district_cmo"]))):
    """Fetches all staff members assigned to a specific facility."""
    return db.query(models.User).filter(models.User.facility_id == facility_id).all()

# ---------- REGISTRATION ----------
@router.post("/register-visit", response_model=schemas.VisitOut)
def register_visit(visit: schemas.VisitCreate, db: Session = Depends(get_db), current_user: dict = Depends(require_role(["receptionist", "clerk", "facility_head", "district_cmo"]))):
    facility = db.query(models.Facility).filter(models.Facility.id == visit.facility_id).first()
    if not facility:
        raise HTTPException(status_code=404, detail="Facility not found")
    if current_user.get("facility_id") is not None and visit.facility_id != current_user.get("facility_id"):
        raise HTTPException(status_code=403, detail="You can only register patients at your own facility")
    department = db.query(models.Department).filter(models.Department.id == visit.department_id).first()
    
    patient = db.query(models.Patient).filter(models.Patient.aadhaar == visit.patient.aadhaar).first()
    if not patient:
        patient = models.Patient(name=visit.patient.name, aadhaar=visit.patient.aadhaar, phone=visit.patient.phone, dob=visit.patient.dob)
        db.add(patient)
        db.commit()
        db.refresh(patient)

    turn_no = get_next_turn_no(db, models_module, visit.facility_id, visit.department_id)
    state = facility.district.state
    visit_code = f"{state.code}-{facility.district.code}-{facility.code}-{department.code}-{turn_no}"

    new_visit = models.Visit(patient_id=patient.id, facility_id=visit.facility_id, department_id=visit.department_id, turn_no=turn_no, visit_code=visit_code)
    db.add(new_visit)
    db.commit()
    db.refresh(new_visit)
    return new_visit

# ---------- MEDICINE & INVENTORY ----------
@router.post("/medicines", response_model=schemas.MedicineOut)
def create_medicine(medicine: schemas.MedicineCreate, db: Session = Depends(get_db)):
    existing = db.query(models.Medicine).filter(models.Medicine.name == medicine.name).first()
    if existing: return existing
    new_medicine = models.Medicine(name=medicine.name)
    db.add(new_medicine)
    db.commit()
    db.refresh(new_medicine)
    return new_medicine

@router.get("/medicines", response_model=list[schemas.MedicineOut])
def list_medicines(db: Session = Depends(get_db)):
    return db.query(models.Medicine).all()

@router.post("/inventory", response_model=schemas.InventoryOut)
def set_inventory(inv: schemas.InventoryCreate, db: Session = Depends(get_db), current_user: dict = Depends(require_role(["district_cmo", "facility_head", "pharmacist"]))):
    if "facility_head" in current_user.get("roles", []) or "pharmacist" in current_user.get("roles", []):
        if inv.facility_id != current_user.get("facility_id"):
            raise HTTPException(status_code=403, detail="You can only manage inventory for your own facility")
    existing = db.query(models.Inventory).filter(models.Inventory.facility_id == inv.facility_id, models.Inventory.medicine_id == inv.medicine_id).first()
    if existing:
        existing.available_stock = inv.available_stock
        existing.minimum_stock = inv.minimum_stock
        db.commit()
        db.refresh(existing)
        return existing
    new_inv = models.Inventory(facility_id=inv.facility_id, medicine_id=inv.medicine_id, available_stock=inv.available_stock, minimum_stock=inv.minimum_stock)
    db.add(new_inv)
    db.commit()
    db.refresh(new_inv)
    return new_inv

@router.get("/inventory/{facility_id}", response_model=list[schemas.InventoryOut])
def get_facility_inventory(facility_id: int, db: Session = Depends(get_db)):
    return db.query(models.Inventory).filter(models.Inventory.facility_id == facility_id).all()

# ---------- DOCTOR (PRESCRIPTIONS & LABS) ----------
@router.post("/prescribe", response_model=schemas.PrescriptionOut)
def prescribe_medicine(prescription: schemas.PrescriptionCreate, db: Session = Depends(get_db), current_user: dict = Depends(require_role(["doctor"]))):
    visit = db.query(models.Visit).filter(models.Visit.id == prescription.visit_id).first()
    if not visit: raise HTTPException(status_code=404, detail="Visit not found")
    try:
        hold_stock(db, models, visit.facility_id, prescription.medicine_id, prescription.quantity)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    new_prescription = models.Prescription(
        visit_id=prescription.visit_id, medicine_id=prescription.medicine_id, quantity=prescription.quantity,
        doctor_id=current_user.get("user_id"), status="pending", case_history=prescription.case_history,
        created_at=datetime.utcnow().isoformat()
    )
    db.add(new_prescription)
    db.commit()
    db.refresh(new_prescription)
    return new_prescription

@router.post("/order-test", response_model=schemas.TestOrderOut)
def order_test(test: schemas.TestOrderCreate, db: Session = Depends(get_db), current_user: dict = Depends(require_role(["doctor"]))):
    new_test = models.TestOrder(visit_id=test.visit_id, test_name=test.test_name, ordered_by=current_user.get("user_id"), status="ordered")
    db.add(new_test)
    db.commit()
    db.refresh(new_test)
    return new_test

# ---------- PHARMACY & LAB OPERATIONS ----------
@router.get("/visit-by-code/{visit_code}")
def get_visit_by_code(visit_code: str, db: Session = Depends(get_db)):
    visit = db.query(models.Visit).filter(models.Visit.visit_code == visit_code).first()
    if not visit: 
        raise HTTPException(status_code=404, detail="Visit Code not found")
    
    prescriptions = db.query(models.Prescription).filter(
        models.Prescription.visit_id == visit.id, 
        models.Prescription.status == "pending"
    ).all()
    
    lab_tests = db.query(models.TestOrder).filter(
        models.TestOrder.visit_id == visit.id
    ).all()
    
    # NEW: Fetch past history for this patient
    past_visits = db.query(models.Visit).filter(
        models.Visit.patient_id == visit.patient_id,
        models.Visit.id != visit.id # exclude current visit
    ).all()
    past_visit_ids = [v.id for v in past_visits]
    
    past_prescriptions = db.query(models.Prescription).filter(
        models.Prescription.visit_id.in_(past_visit_ids),
        models.Prescription.case_history != None,
        models.Prescription.case_history != ""
    ).order_by(models.Prescription.id.desc()).all()
    
    history_data = []
    seen = set()
    for p in past_prescriptions:
        if p.case_history not in seen:
            seen.add(p.case_history)
            date_str = p.created_at[:10] if p.created_at else str(p.visit.visit_date)
            history_data.append({"date": date_str, "notes": p.case_history})
    
    return {
        "visit_id": visit.id,
        "patient_name": visit.patient.name,
        "pending_prescriptions": [{"id": p.id, "medicine": p.medicine.name, "qty": p.quantity} for p in prescriptions],
        "lab_tests": [{"id": t.id, "test_name": t.test_name, "status": t.status} for t in lab_tests],
        "past_history": history_data # Send history to frontend
    }

@router.post("/issue-medicine/{prescription_id}", response_model=schemas.PrescriptionOut)
def issue_medicine(prescription_id: int, db: Session = Depends(get_db), current_user: dict = Depends(require_role(["pharmacist", "medical_store", "facility_head"]))):
    prescription = db.query(models.Prescription).filter(models.Prescription.id == prescription_id).first()
    if not prescription or prescription.status != "pending":
        raise HTTPException(status_code=400, detail="Prescription not valid or already issued")
    finalize_stock_issue(db, models, prescription.visit.facility_id, prescription.medicine_id, prescription.quantity)
    prescription.status = "issued"
    db.commit()
    db.refresh(prescription)
    return prescription

@router.post("/lab/sample-taken/{test_id}", response_model=schemas.TestOrderOut)
def mark_sample_taken(test_id: int, db: Session = Depends(get_db), current_user: dict = Depends(require_role(["lab_tech", "facility_head", "pharmacist", "doctor"]))):
    test = db.query(models.TestOrder).filter(models.TestOrder.id == test_id).first()
    test.status = "sample_taken"
    db.commit()
    db.refresh(test)
    return test

@router.post("/lab/report-ready/{test_id}", response_model=schemas.TestOrderOut)
def mark_report_ready(test_id: int, db: Session = Depends(get_db), current_user: dict = Depends(require_role(["lab_tech", "facility_head", "pharmacist", "doctor"]))):
    test = db.query(models.TestOrder).filter(models.TestOrder.id == test_id).first()
    test.status = "report_ready"
    db.commit()
    db.refresh(test)
    send_sms(test.visit.patient.phone, f"Your {test.test_name} report is ready.")
    return test

# ---------- BEDS & ATTENDANCE ----------
@router.post("/beds", response_model=schemas.BedOut)
def create_bed(bed: schemas.BedCreate, db: Session = Depends(get_db)):
    new_bed = models.Bed(facility_id=bed.facility_id, ward=bed.ward, status="empty")
    db.add(new_bed)
    db.commit()
    db.refresh(new_bed)
    return new_bed

@router.get("/beds/{facility_id}", response_model=list[schemas.BedOut])
def get_beds(facility_id: int, db: Session = Depends(get_db), current_user: dict = Depends(require_role(["doctor", "facility_head", "district_cmo"]))):
    """Fetches all beds for the given facility to calculate availability."""
    return db.query(models.Bed).filter(models.Bed.facility_id == facility_id).all()

@router.post("/admit")
def admit_patient(admit: schemas.AdmitRequest, db: Session = Depends(get_db)):
    visit = db.query(models.Visit).filter(models.Visit.id == admit.visit_id).first()
    available_bed = db.query(models.Bed).filter(models.Bed.facility_id == visit.facility_id, models.Bed.ward == admit.ward, models.Bed.status == "empty").first()
    if available_bed:
        available_bed.status = "occupied"
        available_bed.current_visit_id = visit.id
        db.commit()
        return {"result": "admitted", "bed_id": available_bed.id}
    else:
        waitlist_entry = models.Waitlist(visit_id=visit.id, facility_id=visit.facility_id, priority_level=admit.priority_level, added_at=datetime.utcnow().isoformat())
        db.add(waitlist_entry)
        db.commit()
        return {"result": "waitlisted", "waitlist_id": waitlist_entry.id, "priority": admit.priority_level}

@router.post("/discharge/{bed_id}")
def discharge_patient(bed_id: int, db: Session = Depends(get_db), current_user: dict = Depends(require_role(["doctor", "facility_head"]))):
    """Discharges a patient and checks for the next person in the waitlist."""
    bed = db.query(models.Bed).filter(models.Bed.id == bed_id).first()
    if not bed:
        raise HTTPException(status_code=404, detail="Bed not found")
    
    bed.status = "empty"
    bed.current_visit_id = None
    
    # Check if someone is waiting for a bed in this facility
    next_waitlist = db.query(models.Waitlist).filter(
        models.Waitlist.facility_id == bed.facility_id
    ).order_by(
        models.Waitlist.priority_level.desc(), # 'high' priority gets sorted first
        models.Waitlist.added_at.asc()         # then by oldest waiting
    ).first()

    res = {"result": "discharged", "next_in_waitlist": None}
    if next_waitlist:
        res["next_in_waitlist"] = {"visit_id": next_waitlist.visit_id, "waitlist_id": next_waitlist.id}
    
    db.commit()
    return res

@router.post("/confirm-reallot/{waitlist_id}/{bed_id}")
def confirm_reallot(waitlist_id: int, bed_id: int, db: Session = Depends(get_db)):
    """Assigns an empty bed to a waitlisted patient."""
    waitlist_entry = db.query(models.Waitlist).filter(models.Waitlist.id == waitlist_id).first()
    bed = db.query(models.Bed).filter(models.Bed.id == bed_id).first()
    
    if waitlist_entry and bed and bed.status == "empty":
        bed.status = "occupied"
        bed.current_visit_id = waitlist_entry.visit_id
        db.delete(waitlist_entry) # Remove from waitlist
        db.commit()
        return {"result": "reallotted"}
    
    raise HTTPException(status_code=400, detail="Cannot reallot: Bed may not be empty or waitlist entry invalid.")

@router.post("/mark-attendance")
def mark_attendance(db: Session = Depends(get_db), current_user: dict = Depends(require_role(["doctor"]))):
    today = datetime.utcnow().date()
    record = models.Attendance(doctor_id=current_user.get("user_id"), facility_id=current_user.get("facility_id"), date=today, status="present")
    db.add(record)
    db.commit()
    return {"result": "marked present", "date": str(today)}

# ---------- CMO & AI REPORTS ----------
@router.get("/redistribution-suggestions/{district_id}")
def get_redistribution_suggestions(district_id: int, db: Session = Depends(get_db)):
    facilities = db.query(models.Facility).filter(models.Facility.district_id == district_id).all()
    facility_ids = [f.id for f in facilities]
    inventory_records = db.query(models.Inventory).filter(models.Inventory.facility_id.in_(facility_ids)).all()
    records = [{"facility_id": inv.facility_id, "medicine_id": inv.medicine_id, "available_stock": inv.available_stock, "minimum_stock": inv.minimum_stock} for inv in inventory_records]
    suggestions = recommend_redistribution(records)
    
    facility_names = {f.id: f.name for f in facilities}
    medicine_names = {m.id: m.name for m in db.query(models.Medicine).all()}
    
    saved_suggestions = []
    for s in suggestions:
        existing = db.query(models.RedistributionSuggestion).filter(
            models.RedistributionSuggestion.from_facility_id == s["from_facility_id"],
            models.RedistributionSuggestion.to_facility_id == s["to_facility_id"],
            models.RedistributionSuggestion.medicine_id == s["medicine_id"],
            models.RedistributionSuggestion.status == "pending"
        ).first()
        if not existing:
            existing = models.RedistributionSuggestion(from_facility_id=s["from_facility_id"], to_facility_id=s["to_facility_id"], medicine_id=s["medicine_id"], quantity=s["quantity"], status="pending")
            db.add(existing)
            db.commit()
            db.refresh(existing)
        saved_suggestions.append({
            "suggestion_id": existing.id, "from_facility_name": facility_names.get(s["from_facility_id"]),
            "to_facility_name": facility_names.get(s["to_facility_id"]), "medicine_name": medicine_names.get(s["medicine_id"]),
            "quantity": s["quantity"], "status": existing.status
        })
    return saved_suggestions

@router.post("/redistribution-suggestions/{suggestion_id}/approve")
def approve_redistribution(suggestion_id: int, db: Session = Depends(get_db)):
    suggestion = db.query(models.RedistributionSuggestion).filter(models.RedistributionSuggestion.id == suggestion_id).first()
    from_inv = db.query(models.Inventory).filter(models.Inventory.facility_id == suggestion.from_facility_id, models.Inventory.medicine_id == suggestion.medicine_id).first()
    to_inv = db.query(models.Inventory).filter(models.Inventory.facility_id == suggestion.to_facility_id, models.Inventory.medicine_id == suggestion.medicine_id).first()
    from_inv.available_stock -= suggestion.quantity
    to_inv.available_stock += suggestion.quantity
    suggestion.status = "completed"
    db.commit()
    return {"result": "transfer completed"}

@router.get("/footfall-forecast/{facility_id}")
def get_footfall_forecast(facility_id: int, db: Session = Depends(get_db)):
    """Triggers the Prophet ML footfall forecast from utils.py"""
    return forecast_footfall(db, models, facility_id)

@router.get("/district-health-overview/{district_id}")
def district_health_overview(district_id: int, db: Session = Depends(get_db)):
    """Generates the live health score for the CMO dashboard."""
    facilities = db.query(models.Facility).filter(models.Facility.district_id == district_id).all()
    all_facilities = []
    
    for f in facilities:
        issues = []
        score = 100
        
        # Deduct points if inventory is running low
        low_stock = db.query(models.Inventory).filter(
            models.Inventory.facility_id == f.id, 
            models.Inventory.available_stock < models.Inventory.minimum_stock
        ).count()
        
        if low_stock > 0:
            issues.append(f"{low_stock} medicines low on stock")
            score -= (low_stock * 10)
        
        # Determine visual badge color
        badge = "green" if score > 80 else ("yellow" if score > 50 else "red")
        
        all_facilities.append({
            "facility_id": f.id,
            "facility_name": f.name,
            "score": max(0, score),
            "badge": badge,
            "issues": issues
        })
        
    return {"all_facilities": all_facilities}

@router.get("/daily-report/{facility_id}")
def get_daily_report(facility_id: int, language: str = "en", db: Session = Depends(get_db)):
    inventory_records = db.query(models.Inventory).filter(models.Inventory.facility_id == facility_id).all()
    facility_data = {
        "inventory_summary": [{"medicine": inv.medicine.name, "available": inv.available_stock, "minimum": inv.minimum_stock} for inv in inventory_records]
    }
    report_text = generate_daily_report(facility_data, language)
    return {"facility_id": facility_id, "report": report_text}

# ---------- SHIPMENTS & LOGISTICS ----------
@router.post("/dispatch-shipment")
def dispatch_shipment(shipment: schemas.ShipmentCreate, db: Session = Depends(get_db)):
    # FIX: Postgres rejects ID 0 for Foreign Keys. 
    # We use the first facility in the DB as the "District Hub" proxy to satisfy the constraint.
    hub = db.query(models.Facility).first()
    hub_id = hub.id if hub else shipment.to_facility_id
    
    new_shipment = models.Shipment(
        from_facility_id=hub_id, 
        to_facility_id=shipment.to_facility_id,
        medicine_id=shipment.medicine_id,
        quantity=shipment.quantity,
        status="pending"
    )
    db.add(new_shipment)
    db.commit()
    return {"result": "Shipment dispatched successfully"}

@router.post("/receive-shipment/{shipment_id}")
def receive_shipment(shipment_id: int, db: Session = Depends(get_db)):
    shipment = db.query(models.Shipment).filter(models.Shipment.id == shipment_id).first()
    if not shipment or shipment.status == "received":
        raise HTTPException(status_code=400, detail="Shipment already received or invalid")
    
    # Automatically update PHC inventory
    inv = db.query(models.Inventory).filter(
        models.Inventory.facility_id == shipment.to_facility_id,
        models.Inventory.medicine_id == shipment.medicine_id
    ).first()
    
    if inv:
        inv.available_stock += shipment.quantity
    else:
        new_inv = models.Inventory(facility_id=shipment.to_facility_id, medicine_id=shipment.medicine_id, available_stock=shipment.quantity, minimum_stock=100)
        db.add(new_inv)
        
    shipment.status = "received"
    db.commit()
    return {"result": "Inventory updated successfully"}

@router.get("/shipments/pending/{facility_id}")
def get_pending_shipments(facility_id: int, db: Session = Depends(get_db)):
    shipments = db.query(models.Shipment).filter(
        models.Shipment.to_facility_id == facility_id,
        models.Shipment.status == "pending"
    ).all()
    return [{"id": s.id, "medicine_id": s.medicine_id, "quantity": s.quantity} for s in shipments]

@router.get("/shipments/all")
def get_all_shipments(db: Session = Depends(get_db)):
    """Fetches all shipments for the CMO Dispatch History"""
    shipments = db.query(models.Shipment).order_by(models.Shipment.id.desc()).all()
    res = []
    for s in shipments:
        med = db.query(models.Medicine).filter(models.Medicine.id == s.medicine_id).first()
        fac = db.query(models.Facility).filter(models.Facility.id == s.to_facility_id).first()
        res.append({
            "id": s.id,
            "medicine_name": med.name if med else "Unknown",
            "facility_name": fac.name if fac else "Unknown",
            "quantity": s.quantity,
            "status": s.status
        })
    return res