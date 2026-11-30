"""
Smart camera: the EyeToy recognises who walks in and reads hand gestures, and drives the Tapo L900 strip.

  py smartcam/app.py --enroll JasMehr   learn a face (look at the camera, turn your head a little, ~15 s)
  py smartcam/app.py                    run it (q or Esc to quit)
  py smartcam/app.py --no-lights        camera only, for testing
  py smartcam/app.py --no-echo          do not run Alexa routines

What does what is in rules.py (gestures) and lights.py (scene colours).
"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "posture"))   # reuses the posture coach's EyeToy reader and libraries

import engine                    # noqa: E402  (adds the library folders to the path)
import cv2                       # noqa: E402
import mediapipe as mp           # noqa: E402
import numpy as np               # noqa: E402
import usb1                      # noqa: E402

from rules import Rules          # noqa: E402
import echo                       # noqa: E402

MODELS = os.path.join(ROOT, "posture", "models")
FACES = os.path.join(HERE, "faces")
MATCH = 0.40                     # SFace cosine score needed to call it a match (OpenCV suggests 0.363)
WINDOW = "Smart Camera"
GESTURE_SCORE = 0.45            # how sure the hand model must be (the EyeToy picture is soft)


def load_models():
    det = cv2.FaceDetectorYN.create(os.path.join(MODELS, "face_detection_yunet_2023mar.onnx"), "", (640, 480), 0.8)
    rec = cv2.FaceRecognizerSF.create(os.path.join(MODELS, "face_recognition_sface_2021dec.onnx"), "")
    v = mp.tasks.vision
    gest = v.GestureRecognizer.create_from_options(v.GestureRecognizerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=os.path.join(MODELS, "gesture_recognizer.task")),
        running_mode=v.RunningMode.IMAGE, num_hands=1, min_hand_detection_confidence=0.4, min_hand_presence_confidence=0.4))
    return det, rec, gest


def faces_in(det, rec, frame):
    h, w = frame.shape[:2]
    det.setInputSize((w, h))
    _, found = det.detect(frame)
    out = []
    for f in (found if found is not None else []):
        emb = rec.feature(rec.alignCrop(frame, f)).flatten()
        out.append((f[:4].astype(int), emb / np.linalg.norm(emb)))
    return out


def load_known():
    known = {}
    if os.path.isdir(FACES):
        for name in os.listdir(FACES):
            if name.endswith(".npy"):
                known[name[:-4]] = np.load(os.path.join(FACES, name))
    return known


def who(emb, known):
    best, score = None, MATCH
    for name, embs in known.items():
        s = float(np.max(embs @ emb))
        if s >= score:
            best, score = name, s
    return best


_last_raw = [None]


def gesture_in(gest, frame):
    res = gest.recognize(mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
    raw = f"{res.gestures[0][0].category_name} {res.gestures[0][0].score:.2f}" if res.gestures else "no hand"
    if raw.split()[0] != (_last_raw[0] or "").split(" ")[0]:
        print(time.strftime("%H:%M:%S"), "hand seen:", raw, flush=True)
    _last_raw[0] = raw
    if res.gestures and res.gestures[0][0].score > GESTURE_SCORE:
        g = res.gestures[0][0].category_name
        return None if g == "None" else g
    return None


def label(img, text, y, color=(255, 255, 255)):
    cv2.putText(img, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(img, text, (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 1, cv2.LINE_AA)


def run(args):
    det, rec, gest = load_models()
    known = load_known()
    if not args.enroll and not known:
        print("No faces learned yet. Run: py smartcam/app.py --enroll JasMehr  (gestures still work)")
    lights = None
    if not args.enroll and not args.no_lights:
        from lights import Lights
        lights = Lights()
        lights.start()
    rules = Rules()
    samples, last_sample = [], 0.0
    event, event_at = "", 0.0

    ctx = usb1.USBContext()
    cam = engine.SideCamera(ctx)
    cv2.namedWindow(WINDOW)
    try:
        while True:
            frame = cam.poll(0.01)
            if frame is None:
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    break
                continue
            now = time.time()
            view = frame.copy()
            faces = faces_in(det, rec, frame)

            if args.enroll:
                if len(faces) == 1 and now - last_sample > 0.4:
                    samples.append(faces[0][1])
                    last_sample = now
                for box, _ in faces:
                    x, y, w, h = box
                    cv2.rectangle(view, (x, y), (x + w, y + h), (0, 200, 255), 2)
                label(view, f"Learning {args.enroll}: {len(samples)}/30  (turn your head slowly)", 25)
                if len(samples) >= 30:
                    os.makedirs(FACES, exist_ok=True)
                    np.save(os.path.join(FACES, args.enroll + ".npy"), np.array(samples))
                    print(f"Saved {args.enroll}. Now run: py smartcam/app.py")
                    break
            else:
                people = []
                for box, emb in faces:
                    name = who(emb, known)
                    x, y, w, h = box
                    color = (0, 220, 0) if name else (0, 0, 255)
                    cv2.rectangle(view, (x, y), (x + w, y + h), color, 2)
                    cv2.putText(view, name or "unknown", (x, y - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
                    if name:
                        people.append(name)
                g = gesture_in(gest, frame)
                scene, why = rules.update(now, people, g, bool(faces) or g is not None)
                if scene:
                    event, event_at = f"{why} -> {scene}", now
                    print(time.strftime("%H:%M:%S"), event, flush=True)
                    if lights:
                        lights.show(scene)
                    if not args.no_echo:
                        echo.fire(scene)
                label(view, f"hand: {g or '-'}", 25)
                if now - event_at < 3:
                    label(view, event, 50, (0, 255, 255))
                label(view, lights.status if lights else "lights off (--no-lights)", 470, (200, 200, 200))

            cv2.imshow(WINDOW, view)
            if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                break
    finally:
        cam.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--enroll", metavar="NAME")
    p.add_argument("--no-lights", action="store_true")
    p.add_argument("--no-echo", action="store_true")
    run(p.parse_args())
