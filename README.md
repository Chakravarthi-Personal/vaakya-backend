# Vaakya Backend — Python FastAPI

Translation API for South Indian Languages (Telugu, Kannada, Malayalam, Tamil, Hindi, English).

---

## Quick Start (Local)

```bash
# 1. Navigate to backend folder
cd vaakya_backend

# 2. Create virtual environment
python -m venv venv

# 3. Activate it
# Windows:
venv\Scripts\activate
# Mac/Linux:
source venv/bin/activate

# 4. Install dependencies
pip install -r requirements.txt

# 5. Copy env file and configure
copy .env.example .env      # Windows
cp .env.example .env        # Mac/Linux

# 6. Start the server
python main.py
# OR
uvicorn main:app --reload --port 8000
```

Server starts at: http://localhost:8000
API docs (Swagger): http://localhost:8000/docs
Health check: http://localhost:8000/health

---

## Translation Providers

Edit `.env` to choose your provider:

### Option 1: google_free (Default — No setup needed)
```env
TRANSLATION_PROVIDER=google_free
```
- Completely free, no API key
- Uses Google Translate via deep-translator
- Rate limited to ~100 requests/hour per IP
- **Best for development and personal use**

### Option 2: google_cloud (Best quality)
```env
TRANSLATION_PROVIDER=google_cloud
GOOGLE_CLOUD_API_KEY=your_key_here
```
- Official Google Cloud Translation API
- Free tier: 500,000 characters/month
- Best translation quality
- Get key at: https://console.cloud.google.com/apis/library/translate.googleapis.com
- **Best for production**

### Option 3: mymemory (Free with limits)
```env
TRANSLATION_PROVIDER=mymemory
MYMEMORY_EMAIL=your@email.com   # optional — increases limit to 50K/day
```
- Free: 5,000 chars/day without email
- Free: 50,000 chars/day with email
- No API key needed

---

## API Reference

### POST /api/translate
```json
Request:
{
  "text": "Hello, how are you?",
  "source_lang": "en",
  "target_lang": "te"
}

Response:
{
  "translated": "హలో, మీరు ఎలా ఉన్నారు?",
  "source_lang": "en",
  "target_lang": "te",
  "detected_lang": null,
  "provider": "google_free",
  "char_count": 19
}
```

### Supported language codes
| Code | Language  |
|------|-----------|
| en   | English   |
| hi   | Hindi     |
| te   | Telugu    |
| kn   | Kannada   |
| ml   | Malayalam |
| ta   | Tamil     |

Use `"source_lang": "auto"` for automatic language detection.

### GET /api/languages
Returns list of all supported languages with native names and speech locales.

### GET /health
Returns server status and active provider.

---

## Deploy to Railway (Free)

1. Go to https://railway.app and sign in with GitHub
2. Click "New Project" → "Deploy from GitHub repo"
3. Select your repo (push the `vaakya_backend` folder to GitHub first)
4. Railway auto-detects Python and uses `Procfile`
5. Add environment variables in Railway dashboard:
   - `TRANSLATION_PROVIDER` = `google_free`
   - `ALLOWED_ORIGINS` = `https://your-netlify-app.netlify.app`
6. Copy the Railway URL (e.g. `https://vaakya-backend.railway.app`)
7. Update Flutter `lib/services/api_service.dart`:
   ```dart
   if (kIsWeb) return 'https://vaakya-backend.railway.app/api';
   ```

## Deploy to Render (Free)

1. Go to https://render.com
2. New → Web Service → Connect GitHub repo
3. Build command: `pip install -r requirements.txt`
4. Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
5. Add environment variables same as Railway above

---

## Project Structure

```
vaakya_backend/
├── main.py               # FastAPI app, routes, request models
├── translation_service.py # Translation logic, provider implementations
├── requirements.txt      # Python dependencies
├── .env.example          # Environment variable template
├── .env                  # Your config (git-ignored)
├── Procfile              # For Railway/Render deployment
└── runtime.txt           # Python version for deployment
```
