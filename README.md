# PRAVAAH 360 – Intelligent Pilgrim Transportation Management System

**Godavari Pushkaralu 2027 • Rajamahendravaram (Rajahmundry) & Kovvur**  
*Milestone 1: Spatial Foundation, Central PostGIS/SQLite Schema, JWT RBAC, Seeded 10 Temporary Complexes & 54-Bus Fleet, and Leaflet/Pilgrim Skeleton.*

## Quick Start (Docker – Recommended for PostgreSQL + PostGIS)
```bash
docker compose up --build
```
- Backend API & Swagger: `http://localhost:8000/docs`
- Frontend UI: `http://localhost:5173`

## Local Development (Windows PowerShell without Docker)
### 1. Backend (FastAPI)
```powershell
cd backend
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```
Run Milestone 1 tests:
```powershell
cd backend
.\.venv\Scripts\python -m pytest tests\test_milestone1.py -v
```

### 2. Frontend (React + Vite + Leaflet)
```powershell
cd frontend
npm.cmd run dev
```

## Demo Credentials
- **Admin:** `ADMIN-01` / `pravaah@admin`
- **RTO Supervisor:** `RTO-01` / `pravaah@rto`
- **Conductor (PRV-001):** `CON-001` / `pravaah@con`
- **Driver (PRV-001):** `DRV-001` / `pravaah@drv`
