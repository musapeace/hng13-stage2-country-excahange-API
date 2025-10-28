# hng13-stage2-country-excahange-API
# Country Currency Exchange API

Live API: https://your-app-name.up.railway.app
Documentation: https://your-app-name.up.railway.app/docs

## Local Setup

1. Clone the repository
2. Create virtual environment: `python3 -m venv venv`
3. Activate: `source venv/bin/activate`
4. Install dependencies: `pip install -r requirements.txt`
5. Create MySQL database: `CREATE DATABASE countries_db;`
6. Create `.env` file with `DATABASE_URL`
7. Run: `python -m uvicorn main:app --reload`

## API Endpoints

- POST /countries/refresh
- GET /countries
- GET /countries/{name}
- DELETE /countries/{name}
- GET /status
- GET /countries/image

## Environment Variables

- `DATABASE_URL` - MySQL connection string

## Testing

Visit http://localhost:8000/docs for interactive API documentation.