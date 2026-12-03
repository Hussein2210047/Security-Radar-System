import serial
import requests
import time
import os
import json
import threading
import webbrowser
import smtplib
from email.message import EmailMessage
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

# --- 1. HARDWARE & CAMERA CONFIGURATION ---
ARDUINO_PORT   = "COM3"                           # Arduino Uno R4 serial port
BAUD_RATE      = 9600                             # Serial baud rate matching Arduino sketch
CAM_IP         = "http://192.168.137.197"         # ESP32-CAM IP address
CAM_CAPTURE    = f"{CAM_IP}/capture"              # ESP32-CAM snapshot endpoint
COOLDOWN_SEC   = 15                               # Minimum delay (seconds) between alerts
WEB_PORT       = 8080                             # Local web dashboard port

# --- 2. TEXTMEBOT WHATSAPP API CONFIGURATION ---
WHATSAPP_PHONE = "+9647718811883"                 # Target WhatsApp number (with '+' prefix)
TEXTMEBOT_KEY  = "dp5fkDHL5Asj"                   # Your TextMeBot API key

# --- 3. EMAIL (SMTP) NOTIFICATION CONFIGURATION ---
RECEIVER_EMAIL = "Hussein.2210047@auib.edu.iq"    # Target email address for alerts & snapshots
SENDER_EMAIL   = "hussinzawy@gmail.com"           # Sender Gmail address
SENDER_APP_PWD = "ajqt gwuu qjdf avff"            # 16-character Gmail App Password

SAVE_DIR = "Radar_Captures"
os.makedirs(SAVE_DIR, exist_ok=True)

system_state = {
    "status": "Radar Scanning...",
    "latest_telemetry": "Waiting for target...",
    "alerts": []
}
state_lock = threading.Lock()


def capture_image():
    """Fetch a live snapshot from ESP32-CAM and save it locally."""
    try:
        response = requests.get(CAM_CAPTURE, timeout=6)
        if response.status_code == 200 and len(response.content) > 100:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"intruder_{timestamp}.bmp"
            img_path = os.path.abspath(os.path.join(SAVE_DIR, filename))
            with open(img_path, "wb") as f:
                f.write(response.content)
            print(f"[+] Snapshot captured: {img_path}")
            return img_path, f"/{SAVE_DIR}/{filename}"
        else:
            print(f"[!] Camera returned invalid response: HTTP {response.status_code}")
    except Exception as e:
        print(f"[!] Camera unreachable ({CAM_CAPTURE}): {e}")
    return None, None


def send_whatsapp_textmebot(telemetry_text, timestamp_str):
    """Send a silent background WhatsApp text alert via TextMeBot API."""
    try:
        msg = (
            f"🚨 *SECURITY RADAR ALERT* 🚨\n"
            f"🕒 Time: {timestamp_str}\n"
            f"📊 Telemetry: {telemetry_text}\n"
            f"📧 Snapshot emailed to: {RECEIVER_EMAIL}"
        )
        payload = {
            "recipient": WHATSAPP_PHONE,
            "apikey": TEXTMEBOT_KEY,
            "text": msg
        }
        res = requests.get("https://api.textmebot.com/send.php", params=payload, timeout=15)
        print(f"[WhatsApp API Response] Status: {res.status_code} | Body: {res.text.strip()}")
    except Exception as e:
        print(f"[!] Failed to send WhatsApp alert: {e}")


def send_email_with_snapshot(telemetry_text, timestamp_str, image_path):
    """Send telemetry data and attach the captured image via Gmail SMTP."""
    try:
        msg = EmailMessage()
        msg["Subject"] = f"🚨 Security Radar Alert - {timestamp_str}"
        msg["From"]    = SENDER_EMAIL
        msg["To"]      = RECEIVER_EMAIL

        body = (
            f"Security Radar & Thermal Detection System Alert\n"
            f"--------------------------------------------------\n"
            f"Timestamp : {timestamp_str}\n"
            f"Telemetry : {telemetry_text}\n"
            f"Camera IP : {CAM_IP}\n"
            f"--------------------------------------------------\n"
            f"The captured camera snapshot is attached to this email."
        )
        msg.set_content(body)

        if image_path and os.path.exists(image_path):
            with open(image_path, "rb") as img_file:
                img_data = img_file.read()
                img_name = os.path.basename(image_path)
            msg.add_attachment(img_data, maintype="image", subtype="bmp", filename=img_name)

        clean_pwd = SENDER_APP_PWD.replace(" ", "")
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as smtp:
            smtp.login(SENDER_EMAIL, clean_pwd)
            smtp.send_message(msg)

        print(f"[✓] Email with snapshot successfully sent to {RECEIVER_EMAIL}!")
    except Exception as e:
        print(f"[!] Email Error: {e}")


def dispatch_all_notifications(telemetry_text, timestamp_str, img_abs_path):
    """Send WhatsApp and Email alerts concurrently in background."""
    send_whatsapp_textmebot(telemetry_text, timestamp_str)
    send_email_with_snapshot(telemetry_text, timestamp_str, img_abs_path)


def arduino_reader_thread():
    """Continuously read serial telemetry from Arduino and trigger alerts."""
    try:
        ser = serial.Serial(ARDUINO_PORT, BAUD_RATE, timeout=1)
        time.sleep(2)
        print(f"[✓] Connected to Arduino on {ARDUINO_PORT}")
    except Exception as e:
        print(f"[X] Could not open {ARDUINO_PORT}: {e}")
        with state_lock:
            system_state["status"] = f"Port Error ({ARDUINO_PORT})"
        return

    last_alert_time = 0

    while True:
        try:
            if ser.in_waiting > 0:
                line = ser.readline().decode("utf-8", errors="ignore").strip()
                if not line:
                    continue

                if line.startswith("ALERT"):
                    print(f"\n[!] {line}")
                    now = time.time()
                    with state_lock:
                        system_state["status"] = "🚨 INTRUDER DETECTED!"
                        system_state["latest_telemetry"] = line

                    if now - last_alert_time >= COOLDOWN_SEC:
                        last_alert_time = now
                        timestamp_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        img_abs_path, img_web_url = capture_image()

                        alert_entry = {
                            "time": timestamp_str,
                            "telemetry": line,
                            "image_url": img_web_url
                        }
                        with state_lock:
                            system_state["alerts"].insert(0, alert_entry)
                            system_state["alerts"] = system_state["alerts"][:30]

                        threading.Thread(
                            target=dispatch_all_notifications,
                            args=(line, timestamp_str, img_abs_path),
                            daemon=True
                        ).start()
                else:
                    with state_lock:
                        if system_state["status"] != "Radar Scanning...":
                            system_state["status"] = "Radar Scanning..."

        except Exception as e:
            print(f"[!] Serial read error: {e}")
            time.sleep(1)


DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en" dir="ltr">
<head>
<meta charset="UTF-8">
<title>Security Radar & Thermal Monitoring Dashboard</title>
<style>
  body { background: #0d1117; color: #e6edf3; font-family: 'Segoe UI', Tahoma, sans-serif; margin: 0; padding: 20px; }
  .header { display: flex; justify-content: space-between; align-items: center; background: #161b22; padding: 15px 25px; border-radius: 10px; border: 1px solid #30363d; }
  .status-box { font-size: 1.1em; font-weight: bold; padding: 8px 16px; border-radius: 6px; background: #238636; }
  .status-alert { background: #da3633 !important; animation: blink 1s infinite; }
  @keyframes blink { 50% { opacity: 0.6; } }
  .telemetry-bar { margin-top: 15px; background: #161b22; padding: 12px 20px; border-radius: 8px; border: 1px solid #30363d; font-family: monospace; font-size: 1.1em; color: #58a6ff; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 20px; margin-top: 25px; }
  .card { background: #161b22; border: 1px solid #30363d; border-radius: 10px; overflow: hidden; box-shadow: 0 4px 12px rgba(0,0,0,0.4); }
  .card img { width: 100%; height: 240px; object-fit: cover; display: block; background: #000; }
  .no-img { height: 240px; display: flex; align-items: center; justify-content: center; color: #8b949e; background: #090c10; }
  .card-body { padding: 15px; }
  .card-time { color: #8b949e; font-size: 0.9em; margin-bottom: 6px; }
  .card-info { color: #ff7b72; font-weight: bold; font-family: monospace; font-size: 0.95em; }
</style>
</head>
<body>
  <div class="header">
    <h2>🛡️ Security Radar & Thermal Camera System</h2>
    <div id="status" class="status-box">Radar Scanning...</div>
  </div>
  <div id="telemetry" class="telemetry-bar">Waiting for target...</div>
  <h3 style="margin-top:25px;">📸 Live Intrusion Log & Captured Snapshots</h3>
  <div id="alerts-grid" class="grid"></div>

<script>
  let lastCount = 0;

  function playBeep() {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(880, ctx.currentTime);
      osc.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.25);
    } catch(e) {}
  }

  async function updateDashboard() {
    try {
      const res = await fetch('/api/status');
      const data = await res.json();

      const statusEl = document.getElementById('status');
      statusEl.textContent = data.status;
      if (data.status.includes('INTRUDER')) {
        statusEl.classList.add('status-alert');
      } else {
        statusEl.classList.remove('status-alert');
      }

      document.getElementById('telemetry').textContent = data.latest_telemetry;

      if (data.alerts.length > lastCount && lastCount !== 0) {
        playBeep();
      }
      lastCount = data.alerts.length;

      const grid = document.getElementById('alerts-grid');
      grid.innerHTML = data.alerts.map(a => `
        <div class="card">
          ${a.image_url ? `<img src="${a.image_url}" alt="Intruder Snapshot" />` : `<div class="no-img">Snapshot Unavailable</div>`}
          <div class="card-body">
            <div class="card-time">🕒 ${a.time}</div>
            <div class="card-info">${a.telemetry}</div>
          </div>
        </div>
      `).join('');
    } catch (err) {}
  }

  setInterval(updateDashboard, 1000);
  updateDashboard();
</script>
</body>
</html>
"""


class DashboardHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(DASHBOARD_HTML.encode("utf-8"))
        elif self.path == "/api/status":
            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            with state_lock:
                payload = json.dumps(system_state)
            self.wfile.write(payload.encode("utf-8"))
        else:
            super().do_GET()

    def log_message(self, format, *args):
        pass


def main():
    t = threading.Thread(target=arduino_reader_thread, daemon=True)
    t.start()

    server = ThreadingHTTPServer(("127.0.0.1", WEB_PORT), DashboardHandler)
    url = f"http://127.0.0.1:{WEB_PORT}"
    print("==========================================")
    print(f" Dashboard running at: {url}")
    print("==========================================")
    webbrowser.open(url)
    server.serve_forever()


if __name__ == "__main__":
    main()