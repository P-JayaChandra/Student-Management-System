# Architecture

ASMS is a Django monolith divided into bounded apps:
- accounts: custom user, role field, registration, profile and authentication.
- academics: departments, academic years, courses, semesters, subjects, students, faculty, attendance and marks.
- operations: fee invoices/payments, classrooms, timetable entries, library inventory/loans, notices, messaging and audit records.
- portals: role-aware dashboard and landing page.
- reports: CSV exports.

SQLite is configured under `database/asms.sqlite3`. Django ORM foreign keys and uniqueness constraints provide relational integrity. Templates are server-rendered and styled with a responsive local CSS file. No API keys or third-party hosted services are required at runtime.
