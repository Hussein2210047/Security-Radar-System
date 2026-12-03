# Multi-Sensor Security Radar & Thermal Intrusion Detection System (Release v1.0)

**CSC 499 Senior Capstone Project — Fall 2026**  
**Institution:** American University of Iraq, Baghdad (AUIB) — College of Engineering (BSc Computer Science)  
**Author:** Hussein Sameer Hussein (`ID: 2210047`) — *Advisor-Approved Individual Team (100% Contribution)*  
**Faculty Advisors:** Dr. Adil Ghidan & Dr. Dhrgam Alkafaf  

---

## 1. Project Overview
This system is a three-tier cyber-physical intrusion detection prototype that fuses **180° ultrasonic ranging** with **8×8 infrared thermal array sensing** and **wireless visual verification**. By requiring both physical proximity and human-range thermal confirmation across consecutive frames before triggering alerts, the system eliminates false alarms caused by non-living moving objects while preserving privacy through event-driven camera capture.

## 2. Three-Tier System Architecture
1. **Edge Sensor Node (`firmware/radar_node`):** Arduino Uno R4 WiFi driving an SG90 servo sweep (`15°–165°`), an `HC-SR04` ultrasonic sensor, and a `Panasonic AMG88xx` 8×8 I2C thermal array with hardware outlier rejection (`[5.0°C, 80.0°C]`).
2. **Wireless Optical Node (`firmware/cam_node`):** `ESP32-CAM` configured with a persistent static IP (`192.168.137.197`) serving on-demand snapshots via `/capture` only when triggered by confirmed threats.
3. **Host Monitoring & Alerting Bridge (`host_bridge/app.py`):** Multi-threaded Python 3 application featuring real-time serial parsing, dual-sensor fusion, a live browser dashboard (`http://127.0.0.1:8080`), cooldown rate-limiting (`15s–30s`), and non-blocking WhatsApp (`TextMeBot API`) and TLS SMTP email notifications with attached snapshots.

## 3. Hardware Bill of Materials (BOM)
* **Microcontroller:** Arduino Uno R4 WiFi
* **Thermal Sensor:** Panasonic AMG8833 / AMG88xx 8×8 Grid-EYE IR Array (I2C)
* **Ultrasonic Sensor:** HC-SR04 (TRIG: D9, ECHO: D10)
* **Actuator:** SG90 Micro Servo Motor (PWM: D6)
* **Camera Module:** AI-Thinker ESP32-CAM with external regulated 5V supply

## 4. Quick Start & Deployment
### Step 1: Flash Edge & Camera Firmware
* Upload `firmware/radar_node/radar_node.ino` to Arduino Uno R4 WiFi (`9600 baud`).
* Update Wi-Fi credentials in `firmware/cam_node/cam_node.ino` and upload to ESP32-CAM (`115200 baud`).

### Step 2: Run Python Host Bridge
```bash
cd host_bridge
pip install -r requirements.txt
python app.py
