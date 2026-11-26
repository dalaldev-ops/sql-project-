from flask import Flask, render_template, request, jsonify
import sqlite3
import os

app = Flask(__name__)
DB_PATH = os.path.join(os.path.dirname(__file__), "hospital.db")

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.executescript("""
    CREATE TABLE IF NOT EXISTS HOSPITAL (
        hospital_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        city TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS DEPARTMENT (
        dept_id INTEGER PRIMARY KEY AUTOINCREMENT,
        hospital_id INTEGER NOT NULL,
        dept_name TEXT NOT NULL,
        FOREIGN KEY (hospital_id) REFERENCES HOSPITAL(hospital_id)
    );

    CREATE TABLE IF NOT EXISTS DOCTOR (
        doctor_id INTEGER PRIMARY KEY AUTOINCREMENT,
        dept_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        specialization TEXT NOT NULL,
        consultation_fee REAL NOT NULL DEFAULT 500.0,
        FOREIGN KEY (dept_id) REFERENCES DEPARTMENT(dept_id)
    );

    CREATE TABLE IF NOT EXISTS PATIENT (
        patient_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        age INTEGER NOT NULL,
        gender TEXT NOT NULL,
        phone TEXT NOT NULL UNIQUE
    );

    CREATE TABLE IF NOT EXISTS APPOINTMENT (
        appointment_id INTEGER PRIMARY KEY AUTOINCREMENT,
        patient_id INTEGER NOT NULL,
        doctor_id INTEGER NOT NULL,
        app_date TEXT NOT NULL,
        time_slot TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Scheduled',
        FOREIGN KEY (patient_id) REFERENCES PATIENT(patient_id),
        FOREIGN KEY (doctor_id) REFERENCES DOCTOR(doctor_id),
        UNIQUE(doctor_id, app_date, time_slot)
    );

    CREATE TABLE IF NOT EXISTS MEDICINE (
        med_id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL UNIQUE,
        stock_qty INTEGER NOT NULL,
        unit_price REAL NOT NULL
    );

    CREATE TABLE IF NOT EXISTS PRESCRIPTION (
        presc_id INTEGER PRIMARY KEY AUTOINCREMENT,
        appointment_id INTEGER NOT NULL,
        med_id INTEGER NOT NULL,
        quantity INTEGER NOT NULL,
        FOREIGN KEY (appointment_id) REFERENCES APPOINTMENT(appointment_id),
        FOREIGN KEY (med_id) REFERENCES MEDICINE(med_id)
    );

    CREATE TABLE IF NOT EXISTS BILL (
        bill_id INTEGER PRIMARY KEY AUTOINCREMENT,
        appointment_id INTEGER NOT NULL UNIQUE,
        total_amount REAL NOT NULL DEFAULT 0.0,
        payment_status TEXT NOT NULL DEFAULT 'Pending',
        FOREIGN KEY (appointment_id) REFERENCES APPOINTMENT(appointment_id)
    );

    -- Trigger: Medicine prescribe hote hi stock kam kare aur bill update kare
    CREATE TRIGGER IF NOT EXISTS trg_after_prescription_insert
    AFTER INSERT ON PRESCRIPTION
    FOR EACH ROW
    BEGIN
        UPDATE MEDICINE
        SET stock_qty = stock_qty - NEW.quantity
        WHERE med_id = NEW.med_id;

        UPDATE BILL
        SET total_amount = total_amount + (
            (SELECT unit_price FROM MEDICINE WHERE med_id = NEW.med_id) * NEW.quantity
        )
        WHERE appointment_id = NEW.appointment_id;
    END;

    -- View: Department-wise stats
    CREATE VIEW IF NOT EXISTS dept_stats_view AS
    SELECT
        d.dept_id,
        d.dept_name,
        h.name AS hospital_name,
        COUNT(a.appointment_id) AS total_appointments,
        COALESCE(SUM(b.total_amount), 0) AS total_revenue
    FROM DEPARTMENT d
    JOIN HOSPITAL h ON d.hospital_id = h.hospital_id
    LEFT JOIN DOCTOR doc ON d.dept_id = doc.dept_id
    LEFT JOIN APPOINTMENT a ON doc.doctor_id = a.doctor_id
    LEFT JOIN BILL b ON a.appointment_id = b.appointment_id
    GROUP BY d.dept_id;
    """)

    # Seed sample data only if HOSPITAL is empty
    if cur.execute("SELECT COUNT(*) FROM HOSPITAL").fetchone()[0] == 0:
        cur.executemany("INSERT INTO HOSPITAL (name, city) VALUES (?, ?)", [
            ("City Care Hospital", "Delhi"),
            ("Metro Multi-Specialty", "Mumbai")
        ])
        cur.executemany("INSERT INTO DEPARTMENT (hospital_id, dept_name) VALUES (?, ?)", [
            (1, "Cardiology"),
            (1, "Orthopedics"),
            (2, "Neurology")
        ])
        cur.executemany("INSERT INTO DOCTOR (dept_id, name, specialization, consultation_fee) VALUES (?, ?, ?, ?)", [
            (1, "Dr. Arvind Sharma", "Cardiologist", 800.0),
            (2, "Dr. Neha Verma", "Orthopedic Surgeon", 600.0),
            (3, "Dr. Rohan Mehta", "Neurologist", 1000.0)
        ])
        cur.executemany("INSERT INTO PATIENT (name, age, gender, phone) VALUES (?, ?, ?, ?)", [
            ("Rahul Kumar", 32, "Male", "9876543210"),
            ("Priya Singh", 28, "Female", "9123456780")
        ])
        cur.executemany("INSERT INTO MEDICINE (name, stock_qty, unit_price) VALUES (?, ?, ?)", [
            ("Paracetamol 650", 100, 30.0),
            ("Atorvastatin 10mg", 50, 120.0),
            ("Amoxicillin 500", 80, 85.0)
        ])

    conn.commit()
    conn.close()

@app.route("/")
def home():
    return render_template("index.html")

@app.route("/api/dashboard")
def dashboard_data():
    conn = get_db()
    cur = conn.cursor()

    patients = [dict(r) for r in cur.execute("SELECT * FROM PATIENT ORDER BY patient_id DESC").fetchall()]
    doctors = [dict(r) for r in cur.execute("""
        SELECT d.*, dept.dept_name, h.name AS hospital_name
        FROM DOCTOR d
        JOIN DEPARTMENT dept ON d.dept_id = dept.dept_id
        JOIN HOSPITAL h ON dept.hospital_id = h.hospital_id
    """).fetchall()]
    appointments = [dict(r) for r in cur.execute("""
        SELECT a.appointment_id, p.name AS patient_name, d.name AS doctor_name,
               a.app_date, a.time_slot, a.status,
               COALESCE(b.total_amount, 0) AS total_amount
        FROM APPOINTMENT a
        JOIN PATIENT p ON a.patient_id = p.patient_id
        JOIN DOCTOR d ON a.doctor_id = d.doctor_id
        LEFT JOIN BILL b ON a.appointment_id = b.appointment_id
        ORDER BY a.appointment_id DESC
    """).fetchall()]
    medicines = [dict(r) for r in cur.execute("SELECT * FROM MEDICINE ORDER BY med_id").fetchall()]
    stats = [dict(r) for r in cur.execute("SELECT * FROM dept_stats_view ORDER BY dept_id").fetchall()]

    conn.close()
    return jsonify({
        "patients": patients,
        "doctors": doctors,
        "appointments": appointments,
        "medicines": medicines,
        "stats": stats
    })

@app.route("/api/register_patient", methods=["POST"])
def register_patient():
    data = request.json
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO PATIENT (name, age, gender, phone) VALUES (?, ?, ?, ?)",
            (data["name"].strip(), int(data["age"]), data["gender"], data["phone"].strip())
        )
        conn.commit()
        return jsonify({"success": True, "message": "Patient register ho gaya!"})
    except sqlite3.IntegrityError:
        return jsonify({"success": False, "message": "Yeh phone number already registered hai!"}), 400
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 400
    finally:
        conn.close()

@app.route("/api/book", methods=["POST"])
def book_appointment():
    data = request.json
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        doc = conn.execute("SELECT consultation_fee FROM DOCTOR WHERE doctor_id = ?", (data["doctor_id"],)).fetchone()
        if not doc:
            conn.rollback()
            return jsonify({"success": False, "message": "Doctor nahi mila."}), 404

        cur = conn.execute(
            "INSERT INTO APPOINTMENT (patient_id, doctor_id, app_date, time_slot) VALUES (?, ?, ?, ?)",
            (data["patient_id"], data["doctor_id"], data["app_date"], data["time_slot"])
        )
        app_id = cur.lastrowid
        conn.execute(
            "INSERT INTO BILL (appointment_id, total_amount) VALUES (?, ?)",
            (app_id, doc["consultation_fee"])
        )
        conn.commit()
        return jsonify({"success": True, "message": "Appointment book ho gaya aur initial bill ban gaya!"})
    except sqlite3.IntegrityError:
        conn.rollback()
        return jsonify({"success": False, "message": "Concurrent booking blocked: Is doctor ka yeh date aur slot already booked hai!"}), 400
    except Exception as e:
        conn.rollback()
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        conn.close()

@app.route("/api/prescribe", methods=["POST"])
def prescribe():
    data = request.json
    qty = int(data["quantity"])
    conn = get_db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        med = conn.execute("SELECT stock_qty FROM MEDICINE WHERE med_id = ?", (data["med_id"],)).fetchone()
        if not med or med["stock_qty"] < qty:
            conn.rollback()
            return jsonify({"success": False, "message": "Pharmacy mein itna stock available nahi hai!"}), 400

        conn.execute(
            "INSERT INTO PRESCRIPTION (appointment_id, med_id, quantity) VALUES (?, ?, ?)",
            (data["appointment_id"], data["med_id"], qty)
        )
        conn.commit()
        return jsonify({"success": True, "message": "Medicine issue ho gayi — Trigger ne stock aur bill dono update kar diye!"})
    except Exception as e:
        conn.rollback()
        return jsonify({"success": False, "message": str(e)}), 500
    finally:
        conn.close()

if __name__ == "__main__":
    init_db()
    app.run(debug=True)