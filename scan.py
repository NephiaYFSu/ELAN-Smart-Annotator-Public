"""Local video detection; track proposals are not observations."""
import json
import os
from pathlib import Path
from tracking import Detection, Tracker


def signature(frame, box):
    """Normalized coarse color histogram; transient and never serialized."""
    import cv2
    import numpy as np
    x1, y1, x2, y2 = map(int, box)
    # Central crop reduces background contamination. No biometric embedding.
    w, h = x2-x1, y2-y1
    x1, x2 = max(0, x1+w//5), min(frame.shape[1], x2-w//5)
    y1, y2 = max(0, y1+h//4), min(frame.shape[0], y2-h//5)
    if x2 <= x1 or y2 <= y1:
        return ()
    hsv = cv2.cvtColor(frame[y1:y2, x1:x2], cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [12, 4], [0, 180, 0, 256]).ravel()
    return tuple((hist/max(float(hist.sum()), 1)).tolist())


def scan_video(video, roi, progress):
    os.environ.setdefault("YOLO_OFFLINE", "true")
    import cv2
    from ultralytics import YOLO, settings
    settings.update({"sync": False})
    weight = Path(__file__).with_name("yolo11n.pt")
    model = YOLO(str(weight) if weight.exists() else "yolo11n.pt")
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        raise ValueError("Cannot open video")
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not fps or fps <= 0:
            raise ValueError("Video FPS unknown")
        step = max(1, round(fps/10))
        interval = round(step/fps*1000)
        tracker = Tracker()
        k = 0
        rx, ry, rw, rh = roi
        while cap.grab():
            if k % step:
                k += 1
                continue
            ok, frame = cap.retrieve()
            if not ok:
                break
            crop = frame[ry:ry+rh, rx:rx+rw]
            if crop.size == 0:
                raise ValueError("Empty scan region")
            result = model.predict(crop, classes=[0], conf=.15, imgsz=640, verbose=False)[0]
            detections = []
            if result.boxes is not None:
                for box, score in zip(result.boxes.xyxy.cpu().tolist(), result.boxes.conf.cpu().tolist()):
                    x1,y1,x2,y2 = box
                    if y2-y1 < 24:
                        continue
                    rect = (round(rx+x1),round(ry+y1),round(rx+x2),round(ry+y2))
                    detections.append(Detection(round(k/fps*1000),rect,float(score),signature(frame,rect)))
            tracker.step(round(k/fps*1000),detections)
            if k % (step*15) == 0:
                progress(k,n)
            k += 1
        tracks = tracker.result()
        rows = []
        for ident,p in tracks.items():
            a = p[0][0]
            b = min(round(n/fps*1000),p[-1][0]+interval) if n else p[-1][0]+interval
            if b <= a:
                continue
            rows.append(dict(track_id=int(ident),start_ms=a,end_ms=b,label="",status="REVIEW",quality=tracker.quality(ident)))
        rows.sort(key=lambda r:(r["start_ms"],r["track_id"]))
        return rows,{str(r["track_id"]):tracks[str(r["track_id"])] for r in rows}
    finally:
        cap.release()


def save_session(path, video, rows, tracks):
    path = Path(path)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps({"format":1,"video":str(video),"rows":rows,"tracks":tracks},ensure_ascii=False),encoding="utf-8")
    temp.replace(path)
