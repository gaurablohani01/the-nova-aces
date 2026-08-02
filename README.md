# The Nova Aces

A Django-based agricultural marketplace and AI assistant platform for farmers and suppliers.

## Features

- User signup and authentication
- Farmer / supplier profiles
- Crop listings and order management
- Order status tracking, reviews, and price negotiation
- AI-powered crop recommendations, soil insights, weather alerts, and chat assistant
- Image-aware AI chat using Groq multimodal support
- Dashboard and public order/review views

## Requirements

- Python 3.11+ (recommended)
- Django 6.0.7
- SQLite (default development database)

## Setup

1. Clone the repository:

```bash
git clone <repo-url>
cd config
```

2. Create and activate a Python virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

3. Install dependencies:

```bash
pip install -r requirements.txt
```

4. Copy and configure environment variables:

```bash
cp .env.example .env
```

Set values for:

- `SECRET_KEY`
- `OPENWEATHER_API_KEY`
- `GROQ_API_KEY`
- `GEMINI_API_KEY` (optional)
- `GEMINI_MODEL` (optional, default: `gemini-1.5-flash`)
- `SOIL_API_BASE_URL` (optional)
- `NARC_API_BASE_URL` (optional)

5. Run migrations:

```bash
python manage.py migrate
```

6. Create a superuser:

```bash
python manage.py createsuperuser
```

7. Start the development server:

```bash
python manage.py runserver
```

Open `http://127.0.0.1:8000` in your browser.

## Important Notes

- `DEBUG` is enabled by default in `config/settings.py`. Disable this in production.
- The project uses SQLite by default via `db.sqlite3`.
- AI features depend on valid API keys and external services.

## Project Structure

- `config/` - Django project settings and URLs
- `marketplace/` - core app with models, views, forms, services, and templates
- `templates/` - HTML templates for the marketplace UI
- `static/` - static assets
- `media/` - uploaded file storage

## Contact

For questions or improvements, update this README and document the configuration or deployment steps.
