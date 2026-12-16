# ASMS URL Routes Reference

| Route | View | Auth Required |
| --- | --- | --- |
| `/` | `portals.views.home` | No |
| `/dashboard/` | `portals.views.dashboard` | Yes |
| `/accounts/login/` | `LoginView` | No |
| `/accounts/register/` | `accounts.views.register` | No |
| `/accounts/profile/` | `accounts.views.profile` | Yes |
| `/academics/students/` | `academics.views.students` | Yes |
| `/academics/students/add/` | `academics.views.student_add` | Yes |
| `/academics/attendance/` | `academics.views.attendance` | Yes |
| `/academics/results/` | `academics.views.results` | Yes |
| `/operations/fees/` | `operations.views.fees` | Yes |
| `/operations/fees/new/` | `operations.views.create_invoice` | Yes |
| `/operations/library/` | `operations.views.books` | Yes |
| `/operations/library/add/` | `operations.views.add_book` | Yes |
| `/operations/notices/` | `operations.views.notices` | Yes |
| `/operations/timetable/` | `operations.views.timetable` | Yes |
| `/reports/attendance.csv` | `reports.views.attendance_csv` | Yes |
| `/reports/results.csv` | `reports.views.results_csv` | Yes |
