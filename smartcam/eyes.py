"""
Jarvis's eyes: the EyeToy watches the room all the time, the laptop camera is opened only when asked.

- EyeToy thread: keeps the latest picture, finds faces every half second, recognises learned people
  (smartcam/faces/*.npy from `app.py --enroll NAME`), and reports arrivals and an empty room.
- Laptop camera: one picture on request ("what am I holding"), then it is closed again (light off).
- enhance(): lifts shadows and evens out the dim EyeToy / dark-room picture before anything looks at it.

Pictures never leave the laptop: they go to the local vision model (Ollama) only.
"""
import os
import sys
import threading
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "posture"))
EYETOY_LIBS = "C:/Users/jasme/eyetoy-pylibs"            # usb1 (libusb) for the EyeToy lives here
if os.path.isdir(EYETOY_LIBS) and EYETOY_LIBS not in sys.path:
    sys.path.append(EYETOY_LIBS)

LOOK_EVERY = 0.5                       # seconds between face checks on the EyeToy
CAPTURES = os.path.join(os.path.dirname(HERE), "captures")


def enhance(frame):
    """Brightens dark pictures without blowing out bright ones: CLAHE on lightness plus a gamma lift."""
    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(l)
    out = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)
    mean = float(out.mean())
    if mean < 90:                                         # still dark: gamma lift towards a mid-grey average
        gamma = max(0.45, min(1.0, np.log(110 / 255) / np.log(max(mean, 5) / 255)))
        table = (np.linspace(0, 1, 256) ** gamma * 255).astype(np.uint8)
        out = cv2.LUT(out, table)
    return out


def looks_corrupt(frame):
    """The EyeToy sometimes delivers a garbled picture (pink/green stripes). True for those."""
    small = cv2.resize(frame, (64, 48))
    b, g, r = small[..., 0].astype(int), small[..., 1].astype(int), small[..., 2].astype(int)
    magenta = ((r > 150) & (b > 150) & (g < 100)).mean()
    stripes = np.abs(np.diff(small.astype(int), axis=1)).mean()      # vertical striping = huge column jumps
    return magenta > 0.30 or (magenta > 0.15 and stripes > 45)


MIN_FACE = 40                           # pixels; smaller "faces" are usually shadows or objects
STRANGER_CHECKS = 3                     # unrecognised face in this many checks in a row (~1.5 s) before alarming
MOTION_HOLD = 10.0                      # CCTV keeps recording this long after the last movement
MOTION_PIXELS = 0.004                   # share of the picture that must change to count as movement


class MotionCheck:
    """Says whether something moved since the last picture (small greyscale compare, ignores light flicker)."""
    def __init__(self):
        self.prev = None

    def moved(self, frame):
        g = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(frame, (160, 120)), cv2.COLOR_BGR2GRAY), (5, 5), 0)
        prev, self.prev = self.prev, g
        if prev is None:
            return False
        changed = cv2.threshold(cv2.absdiff(prev, g), 25, 255, cv2.THRESH_BINARY)[1]
        return cv2.countNonZero(changed) > MOTION_PIXELS * changed.size


SEGMENT = 60.0                          # CCTV video is saved in 1-minute files, so a crash loses at most a minute


def jpeg(frame, width=640):
    h, w = frame.shape[:2]
    if w > width:
        frame = cv2.resize(frame, (width, int(h * width / w)))
    return cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


def laptop_picture():
    """One enhanced picture from the laptop's own camera, or None."""
    cam = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    try:
        frame = None
        for _ in range(8):                                 # first frames are dark while exposure settles
            ok, f = cam.read()
            if ok:
                frame = f
        return enhance(frame) if frame is not None else None
    finally:
        cam.release()


class LaptopCam:
    """The laptop's own camera with the same poll()/close() shape as the EyeToy reader."""

    def __init__(self):
        self.cam = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        if not self.cam.isOpened():
            raise OSError("laptop camera not available")

    def poll(self, wait=0.02):
        ok, frame = self.cam.read()
        return frame if ok else None

    def close(self):
        self.cam.release()


class EyeToyWatcher(threading.Thread):
    """Reads the EyeToy continuously, keeps the latest picture and who is in it.
    on_event(kind, name) is called for "arrived" (a known person after being away) and "empty"."""

    AWAY = 60.0                         # gone this long before coming back counts as arriving
    STRANGER_EVERY = 30.0               # report someone unrecognised at most this often
    EMPTY = 180.0                       # nobody seen or heard this long = room empty (EyeToy only sees faces
                                        # turned towards it, so this is generous)

    def __init__(self, on_event=None, feed=None, record_path=None, source="eyetoy"):  # noqa: C901
        super().__init__(daemon=True)
        self.source = source                    # "eyetoy", or "laptop" when the EyeToy isn't connected
        self.on_event = on_event or (lambda kind, name: None)
        self.feed = feed                        # feed(picture) about 3 times a second, for the live panel
        self.record_path = record_path          # mp4 file to record to (CCTV)
        self._halt = threading.Event()
        self.recorded = None
        self.frame = None
        self.people = []                # names currently in view ("unknown" for strangers)
        self.status = "starting"
        self.last_seen = {}
        self.last_anyone = None
        self.occupied = False
        self.boxes = []                 # [(x, y, w, h), name] for the newest picture
        self.last_stranger = 0.0
        self.stranger_run = 0

    def stop(self):
        """Stops watching: closes the stream, which turns the EyeToy's red light off."""
        self._halt.set()

    def run(self):
        try:
            import usb1
            import engine                        # posture coach's EyeToy reader (handles stalls and reconnects)
            import importlib.util               # smartcam/app.py by path: posture/ has its own app.py
            spec = importlib.util.spec_from_file_location("camapp", os.path.join(HERE, "app.py"))
            camapp = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(camapp)     # face detector + recogniser + learned faces
            det, rec, _ = self._models(camapp)
            known = camapp.load_known()
            if self.source == "laptop":
                cam = LaptopCam()
            else:
                cam, last_err = None, None
                for attempt in range(4):
                    try:
                        ctx = usb1.USBContext()
                        cam = engine.SideCamera(ctx)
                        break
                    except (Exception, SystemExit) as e:
                        last_err = e
                        if "not found" in str(e).lower() or self._halt.is_set():
                            break
                        time.sleep(1.5)              # released a moment ago by another program: try again
                if cam is None:
                    raise last_err
        except (Exception, SystemExit) as e:     # EyeToy unplugged or busy (EyeToy Camera app / posture coach open)
            msg = str(e)
            if "ACCESS" in msg:
                msg = "busy: another app (EyeToy Camera or the posture coach) has it open"
            elif "not found" in msg.lower():
                msg = "not connected"
            self.status = f"EyeToy {msg[:90]}"
            print(self.status, flush=True)
            return
        self.status = "watching"
        print("Eyes: EyeToy on", flush=True)
        import eyetoy
        recorder, part, self.recorded_files = None, 0, []

        def new_recorder():
            nonlocal part
            part += 1
            return eyetoy.Recorder(f"{self.record_path}_part{part:02d}.mp4")
        motion, last_move = MotionCheck(), 0.0             # CCTV records only while something moves
        bad_run = 0
        next_look = next_feed = 0.0
        try:
            while not self._halt.is_set():
                try:
                    frame = cam.poll(0.02)
                except OSError as e:
                    self.status = f"EyeToy lost: {e}"
                    print(self.status, flush=True)
                    return
                if frame is None:
                    continue
                if self.source == "eyetoy" and looks_corrupt(frame):                 # garbled picture: skip it, restart the stream if it keeps up
                    bad_run += 1
                    if bad_run >= 15:
                        print("EyeToy picture garbled, restarting the stream", flush=True)
                        cam.close()
                        time.sleep(1)
                        cam = engine.SideCamera(usb1.USBContext())
                        bad_run = 0
                    continue
                bad_run = 0
                self.frame = frame
                now = time.time()
                if self.record_path:
                    if motion.moved(frame):
                        last_move = now
                        if recorder is None:
                            print(f"CCTV {self.source}: movement, recording", flush=True)
                            recorder = new_recorder()
                    elif recorder is not None and now - last_move > MOTION_HOLD:
                        path, frames = recorder.stop()
                        if frames:
                            self.recorded_files.append(path)
                        recorder = None
                        print(f"CCTV {self.source}: still, stopped recording", flush=True)
                if recorder is not None:
                    try:
                        recorder.add(frame, now)
                        if recorder.seconds(now) >= SEGMENT:        # close this minute's file (playable now)
                            self.recorded_files.append(recorder.stop()[0])
                            recorder = new_recorder()
                    except OSError as e:
                        print("recording failed:", e, flush=True)
                        recorder = None
                if self.feed and now >= next_feed:
                    next_feed = now + 0.33
                    try:
                        self.feed(draw_boxes(enhance(frame), self.boxes))
                    except Exception:
                        pass
                self._look(now, frame, det, rec, camapp, known)
        finally:
            if recorder is not None:
                path, frames = recorder.stop()
                if frames:
                    self.recorded_files.append(path)
                elif os.path.exists(path):
                    os.remove(path)
            self.recorded = (self.recorded_files[-1], len(self.recorded_files)) if getattr(self, "recorded_files", None) else None
            cam.close()                          # red light off
            self.status = "off"
            print("Eyes: EyeToy off", flush=True)

    def _look(self, now, frame, det, rec, camapp, known):
        if True:
            if now < getattr(self, "_next_look", 0.0):
                return
            self._next_look = now + LOOK_EVERY
            names, boxes = [], []
            for box, emb in camapp.faces_in(det, rec, enhance(frame)):
                if min(box[2], box[3]) < MIN_FACE:          # too small to be a real face at this range
                    continue
                name = camapp.who(emb, known) or "unknown"
                names.append(name)
                boxes.append((box, name))
            self.people, self.boxes = names, boxes
            self._update(now, names)

    @staticmethod
    def _models(camapp):
        import cv2 as _cv2
        m = camapp.MODELS
        det = _cv2.FaceDetectorYN.create(os.path.join(m, "face_detection_yunet_2023mar.onnx"), "", (640, 480), 0.85)
        rec = _cv2.FaceRecognizerSF.create(os.path.join(m, "face_recognition_sface_2021dec.onnx"), "")
        return det, rec, None

    def _update(self, now, names):
        if names:
            self.last_anyone, self.occupied = now, True
        elif self.occupied and self.last_anyone and now - self.last_anyone >= self.EMPTY:
            self.occupied = False
            self.last_seen.clear()
            self.on_event("empty", "")
        self.stranger_run = self.stranger_run + 1 if "unknown" in names else 0
        if self.stranger_run >= STRANGER_CHECKS and now - self.last_stranger > self.STRANGER_EVERY:
            self.last_stranger = now
            self.on_event("stranger", "unknown")
        for name in names:
            if name == "unknown":
                continue
            was = self.last_seen.get(name)
            self.last_seen[name] = now
            if was is None or now - was > self.AWAY:
                self.on_event("arrived", name)

    def heard_someone(self):
        """Someone spoke to Jarvis: the room is occupied even if no face is turned to the EyeToy."""
        self.last_anyone, self.occupied = time.time(), True

    def picture(self, boxes=False):
        if self.frame is None:
            return None
        img = enhance(self.frame)
        return draw_boxes(img, self.boxes) if boxes else img


def save(frame, tag):
    os.makedirs(CAPTURES, exist_ok=True)
    path = os.path.join(CAPTURES, time.strftime(f"jarvis_{tag}_%Y%m%d_%H%M%S.jpg"))
    cv2.imwrite(path, frame)
    return path


def draw_boxes(frame, boxes):
    """Squares around faces with their names (cyan for people Jarvis knows, amber for strangers)."""
    out = frame.copy()
    for (x, y, w, h), name in boxes:
        colour = (249, 232, 103) if name != "unknown" else (36, 191, 251)       # BGR
        cv2.rectangle(out, (int(x), int(y)), (int(x + w), int(y + h)), colour, 2)
        label = name if name != "unknown" else "not recognised"
        cv2.putText(out, label, (int(x), max(14, int(y) - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(out, label, (int(x), max(14, int(y) - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, colour, 1, cv2.LINE_AA)
    return out


_face_models = None


def annotate(frame):
    """Finds and names faces in any picture (e.g. the laptop camera). Returns (picture with squares, names)."""
    global _face_models
    import importlib.util
    if _face_models is None:
        spec = importlib.util.spec_from_file_location("camapp_annotate", os.path.join(HERE, "app.py"))
        camapp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(camapp)
        det, rec, _ = EyeToyWatcher._models(camapp)
        _face_models = (camapp, det, rec, camapp.load_known())
    camapp, det, rec, known = _face_models
    boxes = [(box, camapp.who(emb, known) or "unknown") for box, emb in camapp.faces_in(det, rec, frame)]
    return draw_boxes(frame, boxes), [n for _, n in boxes]


def data_url(frame, width=360):
    import base64
    return "data:image/jpeg;base64," + base64.b64encode(jpeg(frame, width)).decode()


def eyetoy_picture(timeout=6.0):
    """Switches the EyeToy on just long enough for one good picture, then off again (red light off). Or None."""
    w = EyeToyWatcher()
    w.start()
    end = time.time() + timeout
    frame, good = None, 0
    while time.time() < end and w.is_alive():
        if w.frame is not None and w.frame is not frame:
            frame, good = w.frame, good + 1
            if good >= 6:                        # first frames are dark while exposure settles
                break
        time.sleep(0.05)
    w.stop()
    w.join(3)
    return enhance(frame) if frame is not None else None
