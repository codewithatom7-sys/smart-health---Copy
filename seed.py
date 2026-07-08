import os
from datetime import date
from database import SessionLocal, engine
import models
from auth import hash_password

def seed_database():
    db = SessionLocal()
    try:
        # 1. Check if database is already seeded to prevent duplicate errors
        if db.query(models.State).first():
            print("⚠️ Database already contains data. Skipping seed.")
            return

        print("🌱 Seeding Database...")

        # 2. Create Geography (State & Districts)
        state = models.State(name="Maharashtra", code=1)
        db.add(state)
        db.commit()
        db.refresh(state)

        d1 = models.District(name="Mumbai Suburban", code=1, state_id=state.id)
        d2 = models.District(name="Pune", code=2, state_id=state.id)
        db.add_all([d1, d2])
        db.commit()

        # 3. Create Facilities
        f1 = models.Facility(name="Andheri CHC", type="CHC", code=1, district_id=d1.id)
        f2 = models.Facility(name="Pune District Hospital", type="DH", code=1, district_id=d2.id)
        db.add_all([f1, f2])
        db.commit()

        # 4. Create Departments
        dep1 = models.Department(name="General Medicine", code=1, facility_id=f1.id)
        dep2 = models.Department(name="Pediatrics", code=2, facility_id=f1.id)
        db.add_all([dep1, dep2])
        db.commit()

        # 5. Create Medicines & Inventory (One normal, one low-stock to trigger your AI flags)
        med1 = models.Medicine(name="Paracetamol 500mg")
        med2 = models.Medicine(name="Amoxicillin 250mg")
        db.add_all([med1, med2])
        db.commit()

        inv1 = models.Inventory(facility_id=f1.id, medicine_id=med1.id, available_stock=1000, minimum_stock=100)
        inv2 = models.Inventory(facility_id=f1.id, medicine_id=med2.id, available_stock=40, minimum_stock=200) # LOW STOCK
        db.add_all([inv1, inv2])
        db.commit()

        # 6. Create Beds
        bed1 = models.Bed(facility_id=f1.id, ward="General Ward A")
        bed2 = models.Bed(facility_id=f1.id, ward="General Ward A")
        db.add_all([bed1, bed2])
        db.commit()

        # 7. Create Users & Enforce Role Hierarchy
        cmo = models.User(
            name="Dr. Sharma (CMO)", email="cmo@smarthealth.in",
            hashed_password=hash_password("password123"), district_id=d1.id
        )
        db.add(cmo)
        db.commit()
        db.add(models.UserRole(user_id=cmo.id, role_name="district_cmo"))

        head = models.User(
            name="Dr. Patil (Facility Head)", email="head@andheri.in",
            hashed_password=hash_password("password123"), facility_id=f1.id, created_by_user_id=cmo.id
        )
        db.add(head)
        db.commit()
        db.add(models.UserRole(user_id=head.id, role_name="facility_head"))

        doc = models.User(
            name="Dr. Mehta (OPD)", email="doc@andheri.in",
            hashed_password=hash_password("password123"), facility_id=f1.id, created_by_user_id=head.id
        )
        db.add(doc)
        db.commit()
        db.add(models.UserRole(user_id=doc.id, role_name="doctor"))
        
        # 8. Create a dummy patient for testing the registration flow securely
        patient1 = models.Patient(
            name="Rahul Verma", 
            aadhaar="[Aadhaar Redacted]", # Strictly maintaining data privacy protocol for identifiers
            phone="9876543210", 
            dob=date(1990, 5, 14)
        )
        db.add(patient1)
        db.commit()

        db.commit()
        print("✅ Seeding Complete!")
        print("\n--- TEST ACCOUNTS ---")
        print("CMO: cmo@smarthealth.in / password123")
        print("Head: head@andheri.in / password123")
        print("Doctor: doc@andheri.in / password123")

    except Exception as e:
        print(f"❌ Error seeding database: {e}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    # Ensure tables exist before seeding
    models.Base.metadata.create_all(bind=engine)
    seed_database()