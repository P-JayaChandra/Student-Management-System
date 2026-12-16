# Advanced Student Management System (ASMS)

A local-first Django 5.2 starter ERP for an engineering college. It includes role-aware accounts, academic records, attendance, examination marks, fee invoices, timetable records, library catalog, announcements, CSV reports and Django administration.

## Requirements
- Python 3.11+
- Windows 10/11, macOS or Linux
- Internet only for installing Python packages (the app itself has no external API dependency).

## Windows quick start
1. Extract the ZIP.
2. Double-click `scripts/start_windows.bat`.
3. Create the first superuser when prompted.
4. Open http://127.0.0.1:8000/ and sign in.

## Linux/macOS
```bash
chmod +x scripts/start_linux.sh
./scripts/start_linux.sh
```

## Manual setup
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
mkdir -p database
python manage.py makemigrations accounts academics operations
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Optional demo seed:
`python scripts/seed_demo.py` (creates `asmsadmin` / `ChangeMe123!`; change this password immediately).

## Main routes
- `/accounts/login/`, `/accounts/register/`, `/accounts/profile/`
- `/dashboard/`
- `/academics/students/`, `/academics/students/add/`
- `/academics/attendance/`, `/academics/results/`
- `/operations/fees/`, `/operations/fees/new/`
- `/operations/library/`, `/operations/library/add/`
- `/operations/timetable/`, `/operations/notices/`
- `/reports/attendance.csv`, `/reports/results.csv`
- `/admin/` Django admin console

## Roles
The custom account role choices are Super Administrator, College Administrator, Faculty, Student and Parent. Django admin permissions are still authoritative for admin-site access. Assign staff/superuser privileges only to trusted administrators. Student accounts can see their own marks and fee invoices on the student portal.

## Important implementation notes
This is a functional foundation, not a finished enterprise deployment. Some items in the original specification are not implemented yet: parent-student linking, automated timetable generation, online/offline payment reconciliation workflows, book issue/return UI, direct mark-entry UI, full SGPA/CGPA, machine-learning predictions, PDF report templates, database restore UI, and comprehensive notification/messaging center. These are documented as future work rather than represented as complete. The generated migration files are created on first startup using the included commands.

## Security
`DEBUG=True` and the development secret key are for local development only. Before deployment set a private `SECRET_KEY`, set `DEBUG=False`, configure `ALLOWED_HOSTS`, enforce HTTPS, and review password/session settings. Do not expose the development server publicly.

## Tests
Run `python manage.py test`. Basic model and workflow tests are in `apps/*/tests.py`.

## Additional Documentation
- [API Routes](documentation/API_ROUTES.md)
- [Roles & Permissions](documentation/ROLES_AND_PERMISSIONS.md)
- [Models Reference](documentation/MODELS_REFERENCE.md)
- [Deployment Checklist](documentation/DEPLOYMENT.md)
- [FAQ](documentation/FAQ.md)

## Docker quick start

From the extracted archive's top-level directory, run:

```bash
docker compose up --build
```

Then open http://localhost:8000/. The database is persisted in a Docker
named volume. Stop with `docker compose down`.
