#include "esp_camera.h"
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <WebServer.h>

const char* ssid     = "WIFI_NAME";
const char* password = "WIFI_PASSWORD";
const String botToken = "NEW_BOT_TOKEN";
const String chatID   = "YOUR_CHAT_ID";

// جرّب أولاً المباشر، وإن فشل ضع عنوان الوسيط مثل: my-relay.name.workers.dev
const char* TG_HOST = "api.telegram.org";

// IP ثابت للكامرة: غيّره ليناسب شبكتك (نفس أول ثلاث أرقام للراوتر)
IPAddress localIP(192, 168, 1, 50);
IPAddress gateway(192, 168, 1, 1);
IPAddress subnet(255, 255, 255, 0);
IPAddress dns1(8, 8, 8, 8);
IPAddress dns2(1, 1, 1, 1);

// AI Thinker pins
#define PWDN_GPIO_NUM 32
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM 0
#define SIOD_GPIO_NUM 26
#define SIOC_GPIO_NUM 27
#define Y9_GPIO_NUM 35
#define Y8_GPIO_NUM 34
#define Y7_GPIO_NUM 39
#define Y6_GPIO_NUM 36
#define Y5_GPIO_NUM 21
#define Y4_GPIO_NUM 19
#define Y3_GPIO_NUM 18
#define Y2_GPIO_NUM 5
#define VSYNC_GPIO_NUM 25
#define HREF_GPIO_NUM 23
#define PCLK_GPIO_NUM 22

WebServer server(80);
String pendingMsg = "";
bool pending = false;
unsigned long lastSend = 0;

bool initCamera() {
  camera_config_t c;
  c.ledc_channel = LEDC_CHANNEL_0;
  c.ledc_timer   = LEDC_TIMER_0;
  c.pin_d0 = Y2_GPIO_NUM; c.pin_d1 = Y3_GPIO_NUM;
  c.pin_d2 = Y4_GPIO_NUM; c.pin_d3 = Y5_GPIO_NUM;
  c.pin_d4 = Y6_GPIO_NUM; c.pin_d5 = Y7_GPIO_NUM;
  c.pin_d6 = Y8_GPIO_NUM; c.pin_d7 = Y9_GPIO_NUM;
  c.pin_xclk = XCLK_GPIO_NUM; c.pin_pclk = PCLK_GPIO_NUM;
  c.pin_vsync = VSYNC_GPIO_NUM; c.pin_href = HREF_GPIO_NUM;
  c.pin_sccb_sda = SIOD_GPIO_NUM; c.pin_sccb_scl = SIOC_GPIO_NUM;
  c.pin_pwdn = PWDN_GPIO_NUM; c.pin_reset = RESET_GPIO_NUM;
  c.xclk_freq_hz = 20000000;
  c.pixel_format = PIXFORMAT_JPEG;
  c.frame_size   = FRAMESIZE_SVGA;
  c.jpeg_quality = 12;
  c.fb_count     = 1;
  c.fb_location  = CAMERA_FB_IN_PSRAM;
  c.grab_mode    = CAMERA_GRAB_LATEST;
  return esp_camera_init(&c) == ESP_OK;
}

bool sendPhoto(String caption) {
  // نتخلص من الصورة القديمة في الذاكرة لنأخذ لقطة حديثة
  camera_fb_t* old = esp_camera_fb_get();
  if (old) esp_camera_fb_return(old);

  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) { Serial.println("Capture failed"); return false; }

  WiFiClientSecure client;
  client.setInsecure();
  client.setTimeout(10);
  if (!client.connect(TG_HOST, 443)) {
    Serial.println("Connection to Telegram failed (blocked?)");
    esp_camera_fb_return(fb);
    return false;
  }

  String b = "----ESP32CAM";
  String head = "--" + b + "\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n" + chatID +
                "\r\n--" + b + "\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n" + caption +
                "\r\n--" + b + "\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"alert.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n";
  String tail = "\r\n--" + b + "--\r\n";

  client.println("POST /bot" + botToken + "/sendPhoto HTTP/1.1");
  client.println("Host: " + String(TG_HOST));
  client.println("Content-Length: " + String(head.length() + fb->len + tail.length()));
  client.println("Content-Type: multipart/form-data; boundary=" + b);
  client.println();
  client.print(head);

  uint8_t* p = fb->buf;
  size_t n = fb->len;
  while (n > 0) {
    size_t chunk = n > 1024 ? 1024 : n;
    client.write(p, chunk);
    p += chunk; n -= chunk;
  }
  client.print(tail);

  unsigned long t = millis();
  while (!client.available() && millis() - t < 10000) delay(10);
  String status = client.readStringUntil('\n');
  Serial.println("Telegram response: " + status);  // يجب أن ترى 200 OK

  client.stop();
  esp_camera_fb_return(fb);
  return status.indexOf("200") > 0;
}

void handleAlert() {
  pendingMsg = server.arg("msg");
  pending = true;
  server.send(200, "text/plain", "OK");  // نرد فوراً حتى لا ينتظر الـ UNO
}

void setup() {
  Serial.begin(115200);

  if (!initCamera()) Serial.println("Camera init failed");

  WiFi.mode(WIFI_STA);
  WiFi.config(localIP, gateway, subnet, dns1, dns2);
  WiFi.setAutoReconnect(true);
  WiFi.begin(ssid, password);
  while (WiFi.status() != WL_CONNECTED) { delay(500); Serial.print("."); }
  Serial.println("\nWiFi connected, IP: " + WiFi.localIP().toString());

  server.on("/alert", handleAlert);
  server.begin();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) WiFi.reconnect();
  server.handleClient();

  // لا نرسل أكثر من صورة كل 10 ثوانٍ حتى لا يمتلئ البوت
  if (pending && millis() - lastSend > 10000) {
    pending = false;
    lastSend = millis();
    sendPhoto(pendingMsg);
  }
}