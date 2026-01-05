# app.py - HealthPersona Agent+ Ultra (FINAL - FULLY WORKING VERSION)

from fastapi import FastAPI, Form, Request, HTTPException, Depends, Cookie
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from passlib.context import CryptContext
import jwt
from jwt import PyJWTError
import sqlite3
import json
import numpy as np
import random
from datetime import datetime, timedelta
from pathlib import Path
import requests
import os

app = FastAPI(title="HealthPersona Agent+ Ultra", version="2.0")
app.mount("/static", StaticFiles(directory="frontend"), name="static")
templates = Jinja2Templates(directory="frontend")

# ====================== AUTHENTICATION SETUP ======================
SECRET_KEY = "kug2hTsgEQeIsMdb4Ds+xzSsbNAeNyw9AgsFoF+BZRU="  # CHANGE IN PRODUCTION!
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Database
DB_PATH = Path("healthpersona_users.db")
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
c = conn.cursor()
c.execute('''
    CREATE TABLE IF NOT EXISTS users (
        username TEXT PRIMARY KEY,
        hashed_password TEXT NOT NULL,
        data TEXT DEFAULT '{}'
    )
''')
conn.commit()

# ====================== JWT HELPERS ======================
def create_access_token(data: dict, expires_delta: timedelta = None):
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=15))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

async def get_current_user(token: str = Cookie(None)):
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise HTTPException(status_code=401, detail="Invalid token")
        return username
    except PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

# ====================== USER DATA (SAFE DEFAULTS) ======================
def load_user_data(username: str) -> dict:
    c.execute("SELECT data FROM users WHERE username = ?", (username,))
    row = c.fetchone()
    if row and row[0]:
        try:
            data = json.loads(row[0])
            # Ensure required keys exist
            data.setdefault("history", [])
            data.setdefault("persona_setup", False)
            data.setdefault("today", None)
            return data
        except:
            pass
    # Default structure for new users
    return {
        "history": [],
        "persona_setup": False,
        "today": None
    }

def save_user_data(username: str, data: dict):
    c.execute("UPDATE users SET data = ? WHERE username = ?", (json.dumps(data), username))
    conn.commit()

# ====================== SIMULATED MODELS ======================
class SimulatedModel:
    def __init__(self, name, base_score, variance=2.0):
        self.name = name
        self.base_score = base_score
        self.variance = variance

    def predict(self, features):
        try:
            feats = features[0]
            sleep_hours, sq_bad, wu_tired, caff_late, screen, stress, food_late, alc_heavy = feats
            score = self.base_score
            score += (8 - sleep_hours) * 1.6
            score += (sq_bad + wu_tired + caff_late) * 1.8
            score += screen * 0.4 + stress * 0.9
            score += food_late * 2.2 + alc_heavy * 3.2
            score += random.uniform(-self.variance, self.variance)
            return np.array([max(0.0, min(10.0, score))])
        except:
            return np.array([5.0])

fatigue_model = SimulatedModel("fatigue", 4.0, 1.9)
acidity_model = SimulatedModel("acidity", 3.2, 2.0)
stability_model = SimulatedModel("stability", 7.8, 1.7)

# ====================== HELPERS ======================
def calculate_stability_score(predictions: dict, inputs: dict) -> float:
    score = 100.0
    if inputs["sleep_hours"] < 5: score -= 35
    elif inputs["sleep_hours"] < 6: score -= 25
    elif inputs["sleep_hours"] < 7: score -= 15
    if inputs["heavy_food_late"]: score -= 22
    if inputs["alcohol_intake"] == "heavy": score -= 32
    elif inputs["alcohol_intake"] == "moderate": score -= 16
    score -= predictions["fatigue"] * 5.0
    score -= predictions["acidity"] * 4.2
    score -= (10 - predictions["stability"]) * 3.8
    return max(0, min(100, round(score, 1)))

def generate_recommendations(predictions: dict, inputs: dict, score: float, health_goal: str) -> dict:
    recs = []
    if predictions["fatigue"] > 6.8: recs.append("High fatigue – try a short walk or power nap.")
    if predictions["acidity"] > 6.0: recs.append("Acidity risk high – avoid spicy foods and hydrate.")
    if inputs["sleep_hours"] < 7: recs.append("Aim for 7–9 hours of quality sleep tonight.")
    if score < 60: recs.append("Focus on rest and routine today.")
    if score >= 85: recs.append("Excellent balance! Keep it up.")

    exercise = "30 min brisk walking" if predictions["fatigue"] < 5 else "Light 15 min walk"
    foods = ["Almonds (30g)", "Banana", "Greek Yogurt"]
    challenges = ["10,000 steps", "Drink 8 glasses of water"]

    return {
        "general": recs or ["Your habits are balanced today."],
        "exercise": exercise,
        "foods": foods,
        "challenges": challenges
    }

def generate_dashboard_insights(history: list) -> dict:
    if not history:
        return {"summary": "Complete your first survey to see personalized insights!"}
    scores = np.array([h["stability_score"] for h in history[-7:]])
    avg = np.mean(scores)
    trend = "Improving" if len(scores) > 1 and scores[-1] > scores[-2] else "Stable"
    return {"summary": f"Weekly Avg: {avg:.1f}/100 | Trend: {trend}"}

# ====================== OLLAMA ======================
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.1")
OLLAMA_API_URL = f"{OLLAMA_BASE_URL}/api/chat"

def get_ollama_response(system_prompt: str, user_message: str) -> str:
    try:
        payload = {
            "model": OLLAMA_MODEL,
            "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_message}],
            "stream": False
        }
        response = requests.post(OLLAMA_API_URL, json=payload, timeout=30)
        response.raise_for_status()
        return response.json()["message"]["content"]
    except:
        return "Assistant unavailable. Try again later."

# ====================== ROUTES ======================

@app.get("/login")
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})

@app.post("/login")
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    c.execute("SELECT hashed_password FROM users WHERE username = ?", (form_data.username,))
    row = c.fetchone()
    if not row or not pwd_context.verify(form_data.password, row[0]):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = create_access_token({"sub": form_data.username})
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(key="token", value=token, httponly=True, max_age=86400, samesite="lax")
    return response

@app.get("/signup")
async def signup_page(request: Request):
    return templates.TemplateResponse("signup.html", {"request": request})

@app.post("/signup")
async def signup(username: str = Form(...), password: str = Form(...)):
    if len(username) < 3 or len(username) > 30:
        raise HTTPException(status_code=400, detail="Username must be 3–30 characters")
    if len(password.encode()) > 72:
        raise HTTPException(status_code=400, detail="Password too long (max 72 characters)")
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Password too short (min 8 characters)")

    hashed = pwd_context.hash(password)
    try:
        c.execute("INSERT INTO users (username, hashed_password, data) VALUES (?, ?, '{}')", (username, hashed))
        conn.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=400, detail="Username already exists")
    return RedirectResponse("/login?msg=Account created!", status_code=303)

@app.get("/logout")
async def logout():
    response = RedirectResponse("/login")
    response.delete_cookie("token")
    return response

@app.get("/")
async def dashboard(request: Request, username: str = Depends(get_current_user)):
    user_data = load_user_data(username)

    # Redirect if persona not set up
    if not user_data.get("persona_setup", False):
        return RedirectResponse("/persona", status_code=303)

    today = user_data.get("today")
    history = user_data.get("history", [])[-7:]
    insights = generate_dashboard_insights(history)

    # Safe defaults for template
    today_inputs = today.get("inputs", {}) if today else {}
    recommendations = today.get("recommendations", {}) if today else {
        "general": ["Complete your morning survey to get personalized recommendations!"],
        "exercise": "Fill today's survey for your daily plan",
        "foods": ["Apple", "Banana", "Yogurt"],
        "challenges": ["Complete morning survey", "Stay hydrated"]
    }

    dates = [e["date"] for e in history]
    scores = [e["stability_score"] for e in history]
    fatigues = [e["predictions"]["fatigue"] for e in history]
    acidities = [e["predictions"]["acidity"] for e in history]
    stabilities = [e["predictions"]["stability"] for e in history]
    sleeps = [e["inputs"]["sleep_hours"] for e in history]

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "username": username,
        "user": user_data,
        "today": today,
        "recommendations": recommendations,
        "insights": insights,
        "heart_rate": today_inputs.get("heart_rate_bpm", "—"),
        "sleep_hours": today_inputs.get("sleep_hours", "—"),
        "water": today_inputs.get("water_litres", "—"),
        "calories": today_inputs.get("calories", "—"),
        "history_dates": json.dumps(dates),
        "history_scores": json.dumps(scores),
        "history_fatigues": json.dumps(fatigues),
        "history_acidities": json.dumps(acidities),
        "history_stabilities": json.dumps(stabilities),
        "history_sleeps": json.dumps(sleeps)
    })

@app.get("/persona")
async def persona_page(request: Request, username: str = Depends(get_current_user)):
    return templates.TemplateResponse("persona.html", {"request": request})

@app.post("/persona")
async def save_persona(
    age: int = Form(...), gender: str = Form(...), work_type: str = Form(...),
    usual_sleep: float = Form(...), caffeine_habit: str = Form(...), health_goal: str = Form(...),
    username: str = Depends(get_current_user)
):
    user_data = load_user_data(username)
    user_data["persona"] = {
        "age": age, "gender": gender, "work_type": work_type,
        "usual_sleep": usual_sleep, "caffeine_habit": caffeine_habit, "health_goal": health_goal
    }
    user_data["persona_setup"] = True
    save_user_data(username, user_data)
    return RedirectResponse("/", status_code=303)

@app.get("/survey/morning")
async def morning_survey_page(request: Request, username: str = Depends(get_current_user)):
    return templates.TemplateResponse("morning_survey.html", {"request": request})

@app.post("/survey/morning")
async def morning_survey_submit(
    sleep_hours: float = Form(...), sleep_quality: str = Form(...), wake_up_condition: str = Form(...),
    caffeine_late: str = Form("no"), screen_time_evening: float = Form(1.5), stress_level: float = Form(5.0),
    username: str = Depends(get_current_user)
):
    user_data = load_user_data(username)
    
    # Ensure history exists
    if "history" not in user_data:
        user_data["history"] = []

    inputs = {
        "sleep_hours": sleep_hours,
        "sleep_quality_bad": 1 if sleep_quality == "bad" else 0,
        "wake_up_tired": 1 if wake_up_condition in ["tired", "very_tired"] else 0,
        "caffeine_late": 1 if caffeine_late == "yes" else 0,
        "screen_time_evening": screen_time_evening,
        "stress_level": stress_level,
        "heavy_food_late": 0,
        "alcohol_intake": "none"
    }
    user_data["temp_inputs"] = inputs

    features = np.array([[
        inputs["sleep_hours"], inputs["sleep_quality_bad"], inputs["wake_up_tired"],
        inputs["caffeine_late"], inputs["screen_time_evening"], inputs["stress_level"],
        inputs["heavy_food_late"], 0
    ]])

    predictions = {
        "fatigue": float(fatigue_model.predict(features)[0]),
        "acidity": float(acidity_model.predict(features)[0]),
        "stability": float(stability_model.predict(features)[0])
    }
    score = calculate_stability_score(predictions, inputs)
    health_goal = user_data.get("persona", {}).get("health_goal", "general_fitness")
    recommendations = generate_recommendations(predictions, inputs, score, health_goal)

    today_entry = {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "inputs": inputs,
        "predictions": predictions,
        "stability_score": score,
        "recommendations": recommendations
    }
    user_data["today"] = today_entry
    user_data["history"].append(today_entry)
    save_user_data(username, user_data)
    return RedirectResponse("/", status_code=303)

@app.get("/survey/night")
async def night_survey_page(request: Request, username: str = Depends(get_current_user)):
    return templates.TemplateResponse("night_survey.html", {"request": request})

@app.post("/survey/night")
async def night_survey_submit(
    heavy_food_late: str = Form("no"), alcohol_intake: str = Form("none"),
    username: str = Depends(get_current_user)
):
    user_data = load_user_data(username)
    if "temp_inputs" not in user_data:
        raise HTTPException(status_code=400, detail="Complete morning survey first")
    
    inputs = user_data["temp_inputs"]
    inputs["heavy_food_late"] = 1 if heavy_food_late == "yes" else 0
    inputs["alcohol_intake"] = alcohol_intake

    features = np.array([[
        inputs["sleep_hours"], inputs["sleep_quality_bad"], inputs["wake_up_tired"],
        inputs["caffeine_late"], inputs["screen_time_evening"], inputs["stress_level"],
        inputs["heavy_food_late"], 1 if alcohol_intake == "heavy" else 0
    ]])

    predictions = {
        "fatigue": float(fatigue_model.predict(features)[0]),
        "acidity": float(acidity_model.predict(features)[0]),
        "stability": float(stability_model.predict(features)[0])
    }
    score = calculate_stability_score(predictions, inputs)
    health_goal = user_data.get("persona", {}).get("health_goal", "general_fitness")
    recommendations = generate_recommendations(predictions, inputs, score, health_goal)

    today_entry = user_data["today"]
    today_entry.update({"inputs": inputs, "predictions": predictions, "stability_score": score, "recommendations": recommendations})
    user_data["history"][-1] = today_entry
    del user_data["temp_inputs"]
    save_user_data(username, user_data)
    return RedirectResponse("/", status_code=303)

@app.get("/chat")
async def chat_page(request: Request, username: str = Depends(get_current_user)):
    return templates.TemplateResponse("chat.html", {"request": request, "username": username})

@app.post("/chat")
async def chat_submit(message: str = Form(...), username: str = Depends(get_current_user)):
    user_data = load_user_data(username)
    today = user_data.get("today", {})
    persona = user_data.get("persona", {})

    system_prompt = f"""
You are HealthPersona, a warm and insightful personal health assistant.
User: {persona.get('gender', '').title()} aged {persona.get('age', '?')}, goal: {persona.get('health_goal', 'wellness')}
Today: Stability {today.get('stability_score', '?')}/100, Fatigue {today.get('predictions', {}).get('fatigue', '?')}, Sleep {today.get('inputs', {}).get('sleep_hours', '?')}h
Be encouraging, practical, and reference their actual data.
"""
    response = get_ollama_response(system_prompt, message)
    return JSONResponse({"response": response})

@app.get("/test")
async def test_models(username: str = Depends(get_current_user)):
    results = []
    for _ in range(10):
        synth = np.array([[random.uniform(4,10), random.choice([0,1]), random.choice([0,1]),
                          random.choice([0,1]), random.uniform(0,6), random.uniform(0,10),
                          random.choice([0,1]), random.choice([0,1])]])
        results.append({
            "fatigue": float(fatigue_model.predict(synth)[0]),
            "acidity": float(acidity_model.predict(synth)[0]),
            "stability": float(stability_model.predict(synth)[0])
        })
    return JSONResponse({"tests": results})