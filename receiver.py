import serial
import random
from datetime import datetime
import firebase_admin
from firebase_admin import credentials, db

cred = credentials.Certificate(
    "fingerprintattendance-a98ed-firebase-adminsdk-fbsvc-debae11dea.json"
)

firebase_admin.initialize_app(cred, {
    "databaseURL": "https://fingerprintattendance-a98ed-default-rtdb.europe-west1.firebasedatabase.app/"
})

ser = serial.Serial("COM3", 115200, timeout=1)

print("Waiting for STM32 data...")


def send_to_stm32(message):
    ser.write((message + "\n").encode())
    print("Sent to STM32:", message)


def find_student_by_fingerprint(fingerprint_id):
    students = db.reference("students").get()

    if not students:
        return None, None

    for student_id, student_data in students.items():
        if str(student_data.get("fingerprint_id")) == str(fingerprint_id):
            return student_id, student_data

    return None, None


while True:
    data = ser.readline().decode(errors="ignore").strip()

    if not data:
        continue

    print("Received:", repr(data))

    # =========================
    # ATTENDANCE MODE
    # Expected from STM32:
    # VERIFY,1
    # =========================
    if data.startswith("VERIFY,"):
        parts = data.split(",")

        if len(parts) != 2:
            print("Invalid VERIFY format")
            send_to_stm32("UNKNOWN")
            continue

        fingerprint_id = "".join(filter(str.isdigit, parts[1]))

        if not fingerprint_id:
            print("Invalid fingerprint ID")
            send_to_stm32("UNKNOWN")
            continue

        student_id, student_data = find_student_by_fingerprint(fingerprint_id)

        if not student_id:
            print("Fingerprint not linked to any student")
            send_to_stm32("NOT_REGISTERED")
            continue

        session = db.reference("attendance/current_session").get()

        if not session or not isinstance(session, dict):
            print("No attendance session selected")
            send_to_stm32("NO_SESSION")
            continue

        if session.get("active") != True:
            print("Attendance session is not active")
            send_to_stm32("NO_SESSION")
            continue

        course_id = session.get("course_id")
        week = session.get("week")
        mode = session.get("mode")

        if not course_id or not week or not mode:
            print("Incomplete attendance session")
            send_to_stm32("NO_SESSION")
            continue

        registered_courses = student_data.get("registered_courses", {})

        if registered_courses and course_id not in registered_courses:
            print("Course not registered")
            send_to_stm32("NOT_REGISTERED")
            continue

        now = datetime.now().strftime("%H:%M")

        record_ref = db.reference(
            f"attendance/records/{course_id}/{week}/{student_id}"
        )

        record = record_ref.get()

        if mode == "checkin":

            if record and record.get("time_in"):
                print("Check-in already recorded")
                send_to_stm32("ALREADY_IN")
                continue

            record_ref.set({
                "stud_name": student_data.get("stud_name"),
                "fingerprint_id": int(fingerprint_id),
                "time_in": now,
                "time_out": "",
                "status": "Pending"
            })

            print("Check-in successful")
            send_to_stm32("CHECKIN_OK")
            continue

        elif mode == "checkout":

            if not record or not record.get("time_in"):
                print("No check-in found")
                send_to_stm32("NO_CHECKIN")
                continue

            if record.get("time_out"):
                print("Check-out already recorded")
                send_to_stm32("ALREADY_OUT")
                continue

            record_ref.update({
                "time_out": now,
                "status": "Attended"
            })

            print("Check-out successful")
            send_to_stm32("CHECKOUT_OK")
            continue

        else:
            print("Unknown attendance mode")
            send_to_stm32("UNKNOWN")
            continue

    # =========================
    # REGISTRATION MODE
    # Expected from STM32:
    # student_id,fingerprint_id
    # =========================
    if "," not in data:
        print("Invalid format")
        continue

    parts = data.split(",")

    if len(parts) != 2:
        print("Invalid data length")
        continue

    student_id = "".join(filter(str.isdigit, parts[0]))
    fingerprint_id = "".join(filter(str.isdigit, parts[1]))

    if not student_id:
        print("Invalid student ID")
        continue

    if not fingerprint_id:
        print("Invalid fingerprint ID")
        continue

    pending_ref = db.reference("pending_registration")
    students_ref = db.reference("students")
    last_registered_ref = db.reference("last_registered_student")

    pending_data = pending_ref.get()

    if not pending_data or not isinstance(pending_data, dict):
        print("No pending registration found")
        continue

    stud_name = pending_data.get("stud_name")
    stud_major = pending_data.get("stud_major")
    stud_cr = pending_data.get("stud_cr")

    if not stud_name or not stud_major or not stud_cr:
        print("Pending registration is incomplete")
        continue

    existing_student = students_ref.child(student_id).get()

    if existing_student:
        print("Student ID already exists in database")
        continue

    stud_pass = random.randint(1000, 9999)

    student_data = {
        "stud_name": stud_name,
        "stud_pass": str(stud_pass),
        "stud_major": stud_major,
        "stud_cr": stud_cr,
        "fingerprint_id": int(fingerprint_id),
        "registered_courses": {
            "CCE301": True,
            "CCE302": True,
            "CCE303": True
        }
    }

    students_ref.child(student_id).set(student_data)

    last_registered_ref.set({
        "student_id": student_id,
        "stud_name": stud_name,
        "stud_pass": str(stud_pass)
    })

    pending_ref.delete()

    print("Student registered successfully!")
    print("Student ID:", student_id)
    print("Student Name:", stud_name)
    print("Generated password:", stud_pass)