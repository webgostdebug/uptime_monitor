import smtplib
from email.mime.text import MIMEText
from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import HTMLResponse # <-- ADD THIS
from pathlib import Path
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List
from datetime import datetime, timedelta
import asyncio
import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import database

app = FastAPI(title="Uptime Monitor API")

# --- DATABASE SETUP ---
def get_db():
    db = database.SessionLocal()
    try:
        yield db
    finally:
        db.close()

# --- PYDANTIC SCHEMAS ---
class MonitorCreate(BaseModel):
    url: str
    interval_minutes: int = 5

class MonitorResponse(BaseModel):
    id: int
    url: str
    interval_minutes: int
    is_up: bool
    
    class Config:
        from_attributes = True
# Add this under your other schemas
class PingResponse(BaseModel):
    id: int
    checked_at: datetime
    status_code: int | None
    response_time_ms: float | None

    class Config:
        from_attributes = True

class MonitorHistory(BaseModel):
    monitor_id: int
    uptime_percentage: float
    recent_pings: List[PingResponse]

# --- EMAIL CONFIGURATION ---
# IMPORTANT: Never upload this file to GitHub with your real password in it!
SENDER_EMAIL = "raghulmythrii@gmail.com"     # Put your Gmail address here
SENDER_PASSWORD = "kulv hgow nskh dsnq" # Put the App Password here (no spaces)
RECEIVER_EMAIL = "sujathavsuresh@gmail.com"   # Send the alert to yourself for now

def send_email_alert(url: str, status: str):
    """Sends a real email notification via Gmail"""
    try:
        # 1. Create the email message
        msg = MIMEText(f"Hello,\n\nYour monitor for {url} has detected a state change.\n\nCurrent Status: {status.upper()}\n\nPlease check your system.")
        msg['Subject'] = f"🚨 Uptime Alert: {url} is {status.upper()}!"
        msg['From'] = SENDER_EMAIL
        msg['To'] = RECEIVER_EMAIL

        # 2. Connect to Gmail's server and send it
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls() # This encrypts the connection
        server.login(SENDER_EMAIL, SENDER_PASSWORD)
        server.send_message(msg)
        server.quit()
        
        print(f"✅ Real email successfully sent to {RECEIVER_EMAIL}")
    except Exception as e:
        print(f"❌ Failed to send email: {e}")

# --- BACKGROUND WORKER LOGIC ---
async def ping_monitors():
    """This function runs in the background and checks websites."""
    db = database.SessionLocal()
    try:
        monitors = db.query(database.Monitor).all()
        now = datetime.utcnow()
        
        for monitor in monitors:
            if monitor.last_checked_at is None or (now - monitor.last_checked_at) >= timedelta(minutes=monitor.interval_minutes):
                
                print(f"[{now.strftime('%H:%M:%S')}] Pinging {monitor.url}...")
                start_time = datetime.now()
                is_up = False
                status_code = None
                
                try:
                    async with httpx.AsyncClient() as client:
                        response = await client.get(monitor.url, timeout=10.0)
                        status_code = response.status_code
                        is_up = (200 <= status_code < 400) 
                except Exception as e:
                    is_up = False
                    
                end_time = datetime.now()
                response_time = (end_time - start_time).total_seconds() * 1000
                
                # --- ALERTING LOGIC ---
                previous_status = monitor.is_up
                
                # If it was UP and now it is DOWN
                if previous_status is True and is_up is False:
                    send_email_alert(monitor.url, "DOWN")
                
                # If it was DOWN and now it is UP
                elif previous_status is False and is_up is True:
                    send_email_alert(monitor.url, "BACK UP")
                # ----------------------
                
                # Save the ping history
                new_ping = database.Ping(
                    monitor_id=monitor.id,
                    status_code=status_code,
                    response_time_ms=response_time
                )
                db.add(new_ping)
                
                # Update the monitor's current status
                monitor.is_up = is_up
                monitor.last_checked_at = now
                
                if is_up:
                    print(f"  -> UP ({response_time:.0f}ms)")
                else:
                    print(f"  -> DOWN!")

        db.commit()
    finally:
        db.close()

# --- SCHEDULER SETUP ---
scheduler = AsyncIOScheduler()
# Run the ping_monitors function every 1 minute
scheduler.add_job(ping_monitors, 'interval', minutes=1)

@app.on_event("startup")
def start_scheduler():
    scheduler.start()
    print("Background scheduler started!")

# --- API ENDPOINTS ---
@app.post("/monitors/", response_model=MonitorResponse)
def create_monitor(monitor: MonitorCreate, db: Session = Depends(get_db)):
    db_monitor = database.Monitor(
        url=monitor.url, 
        interval_minutes=monitor.interval_minutes,
        user_id=1 
    )
    db.add(db_monitor)
    db.commit()
    db.refresh(db_monitor)
    return db_monitor

@app.get("/monitors/", response_model=List[MonitorResponse])
def get_monitors(db: Session = Depends(get_db)):
    monitors = db.query(database.Monitor).all()
    return monitors

@app.get("/monitors/{monitor_id}/history", response_model=MonitorHistory)
def get_monitor_history(monitor_id: int, db: Session = Depends(get_db)):
    # 1. Check if the monitor actually exists
    monitor = db.query(database.Monitor).filter(database.Monitor.id == monitor_id).first()
    if not monitor:
        raise HTTPException(status_code=404, detail="Monitor not found")
    
    # 2. Fetch the last 100 pings for this specific monitor, newest first
    pings = (
        db.query(database.Ping)
        .filter(database.Ping.monitor_id == monitor_id)
        .order_by(database.Ping.checked_at.desc())
        .limit(100)
        .all()
    )
    
    # 3. Calculate the uptime percentage
    if len(pings) == 0:
        uptime = 0.0
    else:
        # Count how many pings had a successful status code (200-399)
        successful_pings = sum(1 for p in pings if p.status_code and 200 <= p.status_code < 400)
        uptime = (successful_pings / len(pings)) * 100
        
    return {
        "monitor_id": monitor_id,
        "uptime_percentage": round(uptime, 2), # Round to 2 decimal places (e.g., 99.50)
        "recent_pings": pings
    }
@app.get("/", response_class=HTMLResponse)
def read_root():
    # Reads the HTML file from your hard drive and sends it to the browser
    html_content = Path("index.html").read_text()
    return HTMLResponse(content=html_content)
@app.delete("/monitors/{monitor_id}")
def delete_monitor(monitor_id: int, db: Session = Depends(get_db)):
    # 1. Find the monitor in the database
    monitor = db.query(database.Monitor).filter(database.Monitor.id == monitor_id).first()
    
    if not monitor:
        raise HTTPException(status_code=404, detail="Monitor not found")
    
    # 2. Delete all the ping history for this monitor first (to keep the database clean)
    db.query(database.Ping).filter(database.Ping.monitor_id == monitor_id).delete()
    
    # 3. Delete the monitor itself
    db.delete(monitor)
    db.commit()
    
    return {"message": f"Successfully deleted monitor {monitor.url}"}