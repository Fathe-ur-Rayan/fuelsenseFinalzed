import os
import time, threading
import cv2, numpy as np, mss, requests
from ultralytics import YOLO

BACKEND_URL = "https://fuelsense.pythonanywhere.com/api/update_queue/"
API_KEY = os.environ.get("DETECTION_API_KEY")
if not API_KEY:
    raise RuntimeError("Set the DETECTION_API_KEY environment variable before running the detector.")
VEHICLE_CLASSES = [2, 3, 5, 7]   # car, motorcycle, bus, truck
SEND_EVERY = 5                   # seconds

# Left se right ka order. Har cell ek station hai.
CELLS = [
    {"id": 2, "name": "Attock"},        # left
    {"id": 1, "name": "Total Petrol"},  # right
]

# None = poori screen. Agar CCTV software sirf screen ke ek hisse mein hai,
# to yahan sirf us hisse ka region do, grid usi ke andar baantega:
# AREA = {"top": 200, "left": 300, "width": 1400, "height": 600}
AREA = None

model = YOLO("yolov8n.pt")
last_sent = {c["id"]: 0 for c in CELLS}


def send(station_id, count):
    try:
        requests.post(BACKEND_URL, json={
            "station_id": station_id,
            "vehicle_count": count,
            "api_key": API_KEY,
        }, timeout=5)
    except Exception as e:
        print("Backend error:", e)


with mss.mss() as sct:
    area = AREA or sct.monitors[1]
    while True:
        shot = np.array(sct.grab(area))
        screen = cv2.cvtColor(shot, cv2.COLOR_BGRA2BGR)

        h, w = screen.shape[:2]
        cell_w = w // len(CELLS)

        # screen ko barabar hisson mein kaato
        crops = [screen[:, i * cell_w:(i + 1) * cell_w] for i in range(len(CELLS))]

        results = model(crops, conf=0.35, imgsz=640, verbose=False)

        panels = []
        for cell, res in zip(CELLS, results):
            count = sum(int(b.cls[0]) in VEHICLE_CLASSES for b in res.boxes)

            panel = cv2.resize(res.plot(), (640, 480))
            color = (0, 255, 0) if count <= 10 else (0, 165, 255) if count <= 25 else (0, 0, 255)
            cv2.rectangle(panel, (0, 0), (640, 45), (0, 0, 0), -1)
            cv2.putText(panel, f"{cell['name']}: {count}", (10, 32),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2)
            panels.append(panel)

            sid = cell["id"]
            if time.time() - last_sent[sid] >= SEND_EVERY:
                threading.Thread(target=send, args=(sid, count), daemon=True).start()
                last_sent[sid] = time.time()

        cv2.imshow("FuelSense - Attock | Total", np.hstack(panels))
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

cv2.destroyAllWindows()