# Database reference

Core tables are represented by Django models:
- User: authentication identity and role.
- Department, AcademicYear, Course, Semester, Subject: academic hierarchy.
- Student and Faculty: one-to-one profiles linked to User.
- Attendance: unique student + subject + date attendance record.
- Examination and Mark: exam definitions and per-student marks.
- FeeInvoice and FeePayment: fee ledger and payment entries.
- Classroom and TimetableEntry: room and class schedule.
- Book and BookLoan: catalog and borrowing records.
- Notice, Message and AuditLog: campus communication and activity records.

Foreign keys use CASCADE where dependent records should be removed with their owner, and PROTECT for reference data whose deletion could invalidate records.
