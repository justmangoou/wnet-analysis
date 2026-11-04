#import "constants.typ": *

#heading(level: 2, numbering: none)[Phụ lục A: Cấu trúc mã nguồn và dữ liệu]
#table(columns: (50mm, 1fr),
  [Tệp], [Chức năng],
  [`src/iot_benchmark.cpp`], [Firmware ESP32: gửi cùng một bản tin qua HTTP, MQTT, CoAP và ghi log RTT.],
  [`include/iot_benchmark.h`], [Cấu hình thí nghiệm (Wi-Fi, địa chỉ máy thu, số chu kỳ, khoảng nghỉ).],
  [`host_receivers.py`], [Máy thu HTTP, CoAP và client đăng ký topic MQTT.],
  [`analyze_serial.py`], [Đọc cổng Serial của ESP32, thống kê RTT và vẽ biểu đồ.],
  [`analyze_wire.py`], [Phân tích file bắt gói bằng tshark: byte/khung mỗi bản tin, bản tin mất, bản sao.],
  [`serial.log`, `benchmark.pcapng`], [Dữ liệu thô của lần đo.],
  [`benchmark_audit/`], [Kết quả phân tích: `rtt_summary.csv`, `wire_summary.csv` và các biểu đồ.],
)

#heading(level: 2, numbering: none)[Phụ lục B: Lệnh chạy thí nghiệm]
```bash
# 1. Máy thu: broker MQTT và HTTP/CoAP server
mosquitto -c mosq.conf          # listener 1883 0.0.0.0, allow_anonymous true
python host_receivers.py

# 2. Bắt gói (khởi động trước khi ESP32 chạy)
sudo tshark -i en0 -f "tcp port 8080 or tcp port 1883 or udp port 5683" -w benchmark.pcapng

# 3. Nạp firmware rồi đọc Serial, phân tích RTT
pio run -t upload
python analyze_serial.py --port /dev/cu.usbserial-0001 --reset

# 4. Phân tích file bắt gói
python analyze_wire.py benchmark.pcapng --esp-ip 10.11.68.45
```
