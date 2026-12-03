# Changelog
## [v1.0.0] - 2026-12-03
### Added
- Complete 3-layer sensor fusion firmware (`radar_node.ino` & `cam_node.ino`).
- Persistent static IP (`192.168.137.197`) and BMP/JPEG frame conversion on ESP32-CAM.
- Multi-threaded Python host bridge with live web dashboard, SMTP snapshot emails, and WhatsApp alerts.
- Automated test suite (`tests/test_fusion.py`) and complete capstone documentation (`A1`–`A10`).
### Fixed
- Filtered out-of-range I2C thermal spikes outside `[5.0°C, 80.0°C]`.
- Decoupled network notification threads from UART serial listener to prevent buffer overflows.
