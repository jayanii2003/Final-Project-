import csv
import io

def generate_exam_csv(attempts: list) -> str:
    """Generate CSV report for exam attempts."""
    if not attempts:
        return ""
    
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=attempts[0].keys())
    writer.writeheader()
    for attempt in attempts:
        writer.writerow(attempt)
    
    return output.getvalue()

def generate_student_csv(students: list) -> str:
    """Generate CSV report for students."""
    if not students:
        return ""
    
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=students[0].keys())
    writer.writeheader()
    for student in students:
        writer.writerow(student)
    
    return output.getvalue()
