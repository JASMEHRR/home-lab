"""
Teaching Jarvis by voice:
- learn_face(name): ~20 pictures of one face from the laptop camera, saved as faces/<name>.npy (adds to an existing one).
- remember_object(name, picture, description): a reference picture plus a one-line description in objects/.
Both are used straight away (face recognition reloads, the vision model is told about known objects).
"""
import json
import os
import re
import shutil
import time

import cv2
import numpy as np

import eyes

HERE = os.path.dirname(os.path.abspath(__file__))
FACES = os.path.join(HERE, "faces")
OBJECTS = os.path.join(HERE, "objects")
INDEX = os.path.join(OBJECTS, "index.json")


def clean_name(text):
    """'rahul sharma.' -> 'Rahul Sharma' (letters, spaces and hyphens only)."""
    name = re.sub(r"[^A-Za-z \-]", "", text).strip()
    return " ".join(w.capitalize() for w in name.split()[:3])


# ------------------------------------------------------------------------------------------------ faces
def learn_face(name, samples=20, timeout=20.0, show=None):
    """Learns one face from BOTH cameras at once (EyeToy and laptop), taking samples from whichever sees exactly
    one face, so it works with the laptop lid closed. show(picture) gets boxed frames for the pop-up.
    Returns how many samples were saved (0 if no single clear face was seen)."""
    eyes.annotate(np.zeros((10, 10, 3), np.uint8))       # make sure the face models are loaded
    camapp, det, rec, _ = eyes._face_models
    toy = eyes.EyeToyWatcher()                           # EyeToy on just for this (red light on while learning)
    toy.start()
    lap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    got, last, shown, end = [], 0.0, 0.0, time.time() + timeout
    seen_toy = None
    try:
        for _ in range(6):                               # let the laptop camera's exposure settle
            lap.read()
        while len(got) < samples and time.time() < end:
            frames = []
            ok, f = lap.read()
            if ok:
                frames.append(eyes.enhance(f))
            if toy.frame is not None and toy.frame is not seen_toy:
                seen_toy = toy.frame
                frames.append(eyes.enhance(seen_toy))
            for frame in frames:
                found = camapp.faces_in(det, rec, frame)
                if show and found and time.time() - shown > 0.3:
                    show(eyes.draw_boxes(frame, [(b, name) for b, _ in found]))
                    shown = time.time()
                if len(found) == 1 and time.time() - last > 0.2:   # one clear face, a moment apart (head moving)
                    got.append(found[0][1])
                    last = time.time()
            time.sleep(0.03)
    finally:
        lap.release()
        toy.stop()
        toy.join(4)
    if len(got) < 5:
        return 0
    os.makedirs(FACES, exist_ok=True)
    path = os.path.join(FACES, name + ".npy")
    data = np.array(got)
    if os.path.isfile(path):
        data = np.concatenate([np.load(path), data])
    np.save(path, data)
    eyes._face_models = None                             # reload so he recognises them right away
    return len(got)


def forget_face(name):
    path = os.path.join(FACES, name + ".npy")
    if os.path.isfile(path):
        os.remove(path)
        eyes._face_models = None
        return True
    return False


def known_faces():
    return sorted(f[:-4] for f in os.listdir(FACES) if f.endswith(".npy")) if os.path.isdir(FACES) else []


# ------------------------------------------------------------------------------------------------ objects
def objects():
    try:
        with open(INDEX, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def remember_object(name, picture, description):
    os.makedirs(os.path.join(OBJECTS, name), exist_ok=True)
    cv2.imwrite(os.path.join(OBJECTS, name, time.strftime("%Y%m%d_%H%M%S.jpg")), picture)
    index = objects()
    index[name] = description
    with open(INDEX, "w", encoding="utf-8") as f:
        json.dump(index, f, indent=1)


def forget_object(name):
    index = objects()
    key = next((k for k in index if k.lower() == name.lower()), None)
    if key is None:
        return False
    index.pop(key)
    with open(INDEX, "w", encoding="utf-8") as f:
        json.dump(index, f, indent=1)
    shutil.rmtree(os.path.join(OBJECTS, key), ignore_errors=True)
    return True


def objects_for_prompt():
    index = objects()
    return "; ".join(f"{k}: {v}" for k, v in index.items())
