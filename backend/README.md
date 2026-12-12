# MediBook AI — Backend

Modular Django REST Framework backend for MediBook AI (Modules 1 & 2).

## Stack

- Python 3.13, Django 5.1, Django REST Framework 3.15
- SimpleJWT (HTTP-only cookies + CSRF protection, refresh rotation & blacklisting)
- PostgreSQL 17 (`pgvector/pgvector:pg17` via Docker Compose)
- `drf-spectacular` OpenAPI 3 documentation

---

## Module 2: Doctor & Schedule Models

### `Doctor` (`doctors_doctor`)

Doctors are database records only (no login accounts or dashboards).

| Field | Type | Notes |
|---|---|---|
| `id` | `UUIDField` (PK) | Auto-generated UUIDv4 |
| `full_name` | `CharField(200)` | Doctor's display name |
| `specialization` | `CharField(150)` | Medical specialty |
| `qualification` | `CharField(250)` | Degrees / certifications |
| `experience_years` | `PositiveSmallIntegerField` | `0..80`, DB `CheckConstraint >= 0` |
| `bio` | `TextField` | Optional biography |
| `consultation_fee` | `DecimalField(10, 2)` | Non-negative monetary value (`>= 0.00`) |
| `profile_image` | `URLField(500)` | Optional image URL |
| `is_active` | `BooleanField` | Soft-deactivation flag (`default=True`) |
| `created_at` / `updated_at` | `DateTimeField` | Managed timestamps |

Indexes: `(is_active, specialization)` (`idx_doctor_active_spec`), `(is_active, full_name)` (`idx_doctor_active_name`).

### `DoctorSchedule` (`doctors_schedule`)

| Field | Type | Notes |
|---|---|---|
| `id` | `UUIDField` (PK) | Auto-generated UUIDv4 |
| `doctor` | `ForeignKey(Doctor)` | `CASCADE`, `related_name="schedules"` |
| `weekday` | `PositiveSmallIntegerField` | `0=Monday .. 6=Sunday` (matches `date.weekday()`) |
| `start_time` / `end_time` | `TimeField` | `end_time > start_time` |
| `slot_duration_minutes` | `PositiveSmallIntegerField` | `1..480`, DB `CheckConstraint > 0` |
| `break_start` / `break_end` | `TimeField` (nullable) | Both provided or both null; within working hours |
| `is_active` | `BooleanField` | Soft-deactivation flag (`default=True`) |
| `created_at` / `updated_at` | `DateTimeField` | Managed timestamps |

Index: `(doctor, weekday, is_active)` (`idx_sched_doc_day_active`).

### Validation & Concurrency

- Enforced in both `DoctorSchedule.clean()` (called by `full_clean()` and Django Admin) and database `CheckConstraint`s:
  - `end_time > start_time`, `slot_duration_minutes > 0`.
  - `break_start` and `break_end` must both be set or both be null, with `start_time <= break_start < break_end <= end_time`.
  - Inactive doctors cannot receive new active schedules.
  - Overlapping active schedules for the same `(doctor, weekday)` are rejected.
- `create_schedule` and `update_schedule` run inside `transaction.atomic()` and lock the parent `Doctor` row (`select_for_update()`) to serialize concurrent schedule writes for the same doctor. (Note: a PostgreSQL `EXCLUDE USING gist` constraint is not used in order to keep migrations portable.)

---

## API Endpoints (`/api/v1/`)

| Method | Endpoint | Access | Notes |
|---|---|---|---|
| `GET` | `/api/v1/health/` | Public | App & DB health check |
| `GET` | `/api/v1/docs/` | Public | Swagger UI |
| `POST` | `/api/v1/auth/register/` | Public | Creates `PATIENT` + `PatientProfile` |
| `POST` | `/api/v1/auth/login/` | Public | Sets HTTP-only JWT cookies + `csrftoken` |
| `POST` | `/api/v1/auth/logout/` | Public | Blacklists refresh token & clears cookies |
| `POST` | `/api/v1/auth/token/refresh/` | Public | Rotates refresh token & blacklists old token |
| `GET` / `PATCH` | `/api/v1/auth/me/` | Authenticated | Read/update own allowed profile fields |
| `GET` | `/api/v1/patients/` | `ADMIN` | Paginated patient list |
| `GET` | `/api/v1/patients/{id}/` | `ADMIN` or `IsOwner` | Patient profile detail |
| `GET` | `/api/v1/doctors/` | Public | Active doctors only (Admin sees all; supports `specialization`, `search`, `is_active`) |
| `POST` | `/api/v1/doctors/` | `ADMIN` | Create doctor |
| `GET` | `/api/v1/doctors/{id}/` | Public | Active doctor detail (Admin sees inactive too) |
| `PATCH` | `/api/v1/doctors/{id}/` | `ADMIN` | Update doctor |
| `DELETE` | `/api/v1/doctors/{id}/` | `ADMIN` | Soft-deactivates doctor (`is_active=False`) |
| `GET` | `/api/v1/doctors/{id}/schedules/` | Public | Active schedules of active doctor (Admin sees all) |
| `POST` | `/api/v1/doctors/{id}/schedules/` | `ADMIN` | Create schedule for `{id}` |
| `PATCH` | `/api/v1/schedules/{id}/` | `ADMIN` | Update schedule |
| `DELETE` | `/api/v1/schedules/{id}/` | `ADMIN` | Soft-deactivates schedule (`is_active=False`) |
| `GET` | `/api/v1/doctors/{id}/availability/?date=YYYY-MM-DD` | Public | Schedule-derived candidate slots |

---

## Availability Calculation Behaviour & Limitation

`GET /api/v1/doctors/{id}/availability/?date=YYYY-MM-DD`:
1. Validates `date` (`YYYY-MM-DD`) and rejects past dates using `timezone.localdate()` (`Asia/Kolkata`).
2. Requires an active `Doctor` (returns `404` if missing or inactive).
3. Queries active `DoctorSchedule` rows for `target_date.weekday()` and generates slots of `slot_duration_minutes`, excluding any slot overlapping `[break_start, break_end)`.
4. **Module 2 Limitation**: `Appointment` and `SlotReservation` models do not exist until Module 3. The endpoint returns `"availability_type": "schedule_candidates"` with `"candidate_slots"`, not confirmed available slots.

### Example Request & Response

```http
GET /api/v1/doctors/11111111-1111-1111-1111-111111111111/availability/?date=2026-12-21
```

```json
{
  "doctor_id": "11111111-1111-1111-1111-111111111111",
  "date": "2026-12-21",
  "weekday": 0,
  "timezone": "Asia/Kolkata",
  "availability_type": "schedule_candidates",
  "note": "Candidate slots generated from the doctor's active schedule. Existing appointments and slot reservations are not subtracted yet.",
  "candidate_slots": [
    {"start_time": "09:00", "end_time": "09:30"},
    {"start_time": "09:30", "end_time": "10:00"}
  ]
}
```

---

## Running Migrations & Tests

```powershell
cd backend
docker compose up -d --wait
.venv\Scripts\python.exe manage.py migrate
.venv\Scripts\python.exe manage.py check --database default
$env:DJANGO_SETTINGS_MODULE='config.settings.development'
.venv\Scripts\pytest.exe -v
.venv\Scripts\ruff.exe check .
.venv\Scripts\ruff.exe format --check .
```
