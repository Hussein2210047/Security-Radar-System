// --- 1. LIBRARIES ---
#include <Servo.h>             // Servo Motor library
#include <Wire.h>              // I2C communication (LCD & AMG88xx)
#include <LiquidCrystal_I2C.h> // I2C LCD screen library
#include <Adafruit_AMG88xx.h>  // Thermal sensor library

// --- 2. ORIGINAL HARDWARE PIN DEFINITIONS (Exact match to your wiring) ---
const int TRIG_PIN    = 9;   // Ultrasonic Trigger Pin
const int ECHO_PIN    = 10;  // Ultrasonic Echo Pin
const int SERVO_PIN   = 5;   // Servo Motor Signal Pin
const int ALARM_PIN   = 7;   // Controls BOTH Red LEDs and Passive Buzzer
const int GREEN_PIN   = 8;   // Controls the Green LEDs

// --- 3. DETECTION THRESHOLDS ---
const int   DIST_LIMIT_CM = 125;   // Alert if object <= 125 cm (Original threshold)
const float TEMP_LIMIT_C  = 31.0;  // Alert if thermal sensor >= 31.0°C

// --- 4. OBJECT INITIALIZATION ---
Servo myServo;
LiquidCrystal_I2C lcd(0x27, 16, 2);
Adafruit_AMG88xx amg;

// --- 5. GLOBAL VARIABLES ---
int servoPos = 0;
int servoDir = 1;

unsigned long lastServoMove   = 0;
int servoSpeed                = 15;

unsigned long lastSensorRead  = 0;
int sensorInterval            = 40;

unsigned long lastFlashTime   = 0;
unsigned long lastLCDUpdate   = 0;
unsigned long lastSerialPrint = 0;

bool alarmActive    = false;
bool objectDetected = false;
bool heatDetected   = false;
bool alertSent      = false;
bool amgAvailable   = false;

long currentDist    = 200;
float maxTemp       = 0.0;
float pixels[AMG88xx_PIXEL_ARRAY_SIZE];

// --- 6. SETUP FUNCTION ---
void setup() {
  Serial.begin(9600);
  Wire.begin();

  // Set Pin Modes (Exact original pins)
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  pinMode(ALARM_PIN, OUTPUT);
  pinMode(GREEN_PIN, OUTPUT);

  // Attach Servo on Pin 5
  myServo.attach(SERVO_PIN);
  myServo.write(0);

  // Initialize I2C LCD Screen
  lcd.init();
  lcd.backlight();
  lcd.setCursor(0, 0);
  lcd.print("Radar Security");
  lcd.setCursor(0, 1);
  lcd.print("Initializing...");

  // Initialize AMG88xx Thermal Sensor safely
  if (amg.begin()) {
    amgAvailable = true;
    delay(100);
    lcd.setCursor(0, 1);
    lcd.print("Thermal: READY  ");
  } else {
    amgAvailable = false;
    lcd.setCursor(0, 1);
    lcd.print("Thermal: N/A    ");
  }

  delay(1000);
  lcd.clear();
}

// --- 7. MAIN LOOP ---
void loop() {
  unsigned long currentMillis = millis();

  // TASK 1: READ ULTRASONIC & THERMAL SENSORS
  if (currentMillis - lastSensorRead >= sensorInterval) {
    lastSensorRead = currentMillis;

    currentDist = readUltrasonic();
    maxTemp     = readValidThermalTemp();

    objectDetected = (currentDist > 1 && currentDist <= DIST_LIMIT_CM);
    heatDetected   = (amgAvailable && maxTemp >= TEMP_LIMIT_C && maxTemp < 80.0);
  }

  // TASK 2: ALERT VS NORMAL SCANNING LOGIC
  if (objectDetected || heatDetected) {
    // === ALERT MODE (Intruder or Heat Detected) ===
    digitalWrite(GREEN_PIN, LOW); // Turn OFF Green LEDs

    // Flash Red LEDs and Sound Buzzer on Pin 7 every 300ms
    if (currentMillis - lastFlashTime > 300) {
      lastFlashTime = currentMillis;
      alarmActive = !alarmActive;

      if (alarmActive) {
        tone(ALARM_PIN, 1000);       // Buzzer + Red LEDs ON
      } else {
        noTone(ALARM_PIN);
        digitalWrite(ALARM_PIN, LOW); // Buzzer + Red LEDs OFF
      }
    }

    // Update LCD Screen
    if (currentMillis - lastLCDUpdate > 200) {
      lastLCDUpdate = currentMillis;
      lcd.setCursor(0, 0);
      if (heatDetected && !objectDetected) {
        lcd.print("Heat Detected!  ");
      } else {
        lcd.print("Object Detected!");
      }
      lcd.setCursor(0, 1);
      lcd.print("D:" + String(currentDist) + "cm T:" + String(maxTemp, 1) + "C  ");
    }

    // Trigger Python Camera Capture ONCE per detection
    if (!alertSent) {
      Serial.print("ALERT | Angle: ");
      Serial.print(servoPos);
      Serial.print(" deg | Distance: ");
      Serial.print(currentDist);
      Serial.print(" cm | Temp: ");
      Serial.print(maxTemp, 1);
      Serial.println(" C");
      alertSent = true;
    }

    lastServoMove = currentMillis;

    // Keep sending radar coordinates to PC visualization
    if (currentMillis - lastSerialPrint > 50) {
      lastSerialPrint = currentMillis;
      sendSerialData(servoPos, currentDist);
    }

  } else {
    // === NORMAL MODE (Scanning) ===
    moveServoAndSendSerial(currentMillis);

    noTone(ALARM_PIN);
    digitalWrite(ALARM_PIN, LOW);  // Red LEDs & Buzzer OFF
    alarmActive = false;

    digitalWrite(GREEN_PIN, HIGH); // Green LEDs ON

    if (currentMillis - lastLCDUpdate > 250) {
      lastLCDUpdate = currentMillis;
      lcd.setCursor(0, 0);
      lcd.print("Radar Scanning..");
      lcd.setCursor(0, 1);
      lcd.print("Ang:" + String(servoPos) + " T:" + String(maxTemp, 1) + "C   ");
    }

    alertSent = false;
  }
}

// --- 8. HELPER FUNCTIONS ---
void moveServoAndSendSerial(unsigned long now) {
  if (now - lastServoMove >= servoSpeed) {
    lastServoMove = now;
    servoPos += servoDir;

    if (servoPos >= 180) {
      servoPos = 180;
      servoDir = -1;
    }
    if (servoPos <= 0) {
      servoPos = 0;
      servoDir = 1;
    }
    myServo.write(servoPos);
    sendSerialData(servoPos, currentDist);
  }
}

void sendSerialData(int angle, long distance) {
  Serial.print(angle);
  Serial.print(",");
  Serial.print(distance);
  Serial.println(".");
}

long readUltrasonic() {
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);

  long duration = pulseIn(ECHO_PIN, HIGH, 15000);
  if (duration == 0) return 200;
  return duration * 0.034 / 2;
}

float readValidThermalTemp() {
  if (!amgAvailable) return 0.0;
  amg.readPixels(pixels);

  float highest = 0.0;
  for (int i = 0; i < AMG88xx_PIXEL_ARRAY_SIZE; i++) {
    // Filter out invalid I2C spikes (valid sensor range is 5°C to 80°C)
    if (pixels[i] > 5.0 && pixels[i] < 80.0) {
      if (pixels[i] > highest) {
        highest = pixels[i];
      }
    }
  }
  return highest;
}