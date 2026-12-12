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
| `GET` | `/api/v1/doctors/{id}/availability/?date=YYYY-MM-DD` | Public | Real-time available slots (excludes booked/completed appointments & active reservations) |
| `POST` | `/api/v1/appointments/` | `PATIENT` | Book appointment for authenticated patient |
| `GET` | `/api/v1/appointments/my/` | `PATIENT` | Paginated list of own appointments |
| `GET` | `/api/v1/appointments/{id}/` | `ADMIN` or `IsOwner` | Appointment detail |
| `POST` | `/api/v1/appointments/{id}/cancel/` | `ADMIN` or `IsOwner` | Cancel `BOOKED` appointment & release slot |
| `GET` | `/api/v1/admin/appointments/` | `ADMIN` | List all clinic appointments |
| `POST` | `/api/v1/admin/appointments/` | `ADMIN` | Book for an existing patient (`PAY_AT_COUNTER`) |
| `PATCH` | `/api/v1/admin/appointments/{id}/` | `ADMIN` | Update `patient_note` or `payment_status` |
| `POST` | `/api/v1/admin/appointments/{id}/complete/` | `ADMIN` | Mark `BOOKED` appointment as `COMPLETED` |

---

## Module 3: Appointments, Reservations & Availability

### `Appointment` (`appointments_appointment`)

- Stores `patient`, `doctor`, `appointment_date`, `start_time`, `end_time`, `status` (`BOOKED`, `CANCELLED`, `COMPLETED`), `booking_source` (`PATIENT_MANUAL`, `PATIENT_AI`, `ADMIN_MANUAL`, `ADMIN_AI`), `payment_method` (`RAZORPAY`, `PAY_AT_COUNTER`), `payment_status` (`PENDING`, `PAID`, `FAILED`, `REFUNDED`), `consultation_fee_snapshot` (`DecimalField(10, 2)`), `patient_note`, `created_by`, `cancelled_at`, `cancellation_reason`.
- **State transitions**: `BOOKED -> CANCELLED` (via `/cancel/`) or `BOOKED -> COMPLETED` (Admin only via `/complete/`). `CANCELLED` and `COMPLETED` are terminal states.

### `SlotReservation` (`appointments_slot_reservation`) & Future Razorpay Flow

- Holds a slot temporarily (`ACTIVE`, `CONVERTED`, `EXPIRED`, `RELEASED`) with `expires_at`.
- Expired reservations (`expires_at <= now()`) never block availability even before `expire_slot_reservations()` updates their status.
- In a future Razorpay module, checkout will call `create_slot_reservation(...)`, create the Razorpay order, and upon webhook/verification call `convert_reservation_to_appointment(...)` inside a transaction.

### Centralized Booking & Double-Booking Prevention

- All booking, reservation, cancellation, and completion logic lives in `apps/appointments/services.py`.
- **Concurrency strategy**: Every booking/reservation operation runs inside `transaction.atomic()` and acquires a row lock on the parent `Doctor` via `Doctor.objects.select_for_update()`. While holding the lock, the service validates the schedule slot, checks overlapping `BOOKED`/`COMPLETED` appointments, and checks overlapping `ACTIVE` unexpired reservations.
- A partial unique constraint `uq_appt_active_slot` on `(doctor, appointment_date, start_time)` where `status IN ('BOOKED', 'COMPLETED')` provides database-level defense-in-depth (mapped to HTTP `409 Conflict`).
- **Limitation**: A PostgreSQL `EXCLUDE USING gist` constraint (which requires `btree_gist`) is not used so migrations stay portable; overlapping-range prevention relies on `Doctor.objects.select_for_update()` serialization.

### Availability Calculation

- `get_doctor_availability` in `apps/doctors/services.py` generates slots from active `DoctorSchedule`s for `target_date.weekday()`, excludes breaks, excludes `BOOKED`/`COMPLETED` appointments, and excludes `ACTIVE` unexpired `SlotReservation`s.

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
