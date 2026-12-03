import os
import signal
import socket
import sys
import time
import numpy as np
import pickle
from queue import Queue
from threading import Thread
from scipy.spatial.transform import Rotation as R
from FramesViewer.viewer import Viewer
import argparse


def _defer_camera_gl():
    """Skip Camera's first OpenGL calls until a context exists.

    FramesViewer sets the view matrix inside Camera.__init__, before it
    creates a window. macOS segfaults on those calls. The display loop
    calls update() again after GLUT is up, so the first one can be a no-op.
    """
    if sys.platform != "darwin":
        return None
    import FramesViewer.camera as camera_mod

    real_update = camera_mod.Camera.update

    def update(self, dt):
        if getattr(update, "ready", False):
            return real_update(self, dt)
        self._Camera__dt = dt
        pose = np.eye(4)
        pose[:3, 3] = list(self._Camera__pos)
        self._Camera__pose = pose

    camera_mod.Camera.update = update
    return update


def _quit_on_ctrl_c(fv):
    """Exit when the terminal sends SIGINT.

    On macOS the viewer runs Apple's GLUT loop on the main thread. That loop
    replaces the Python SIGINT handler and never returns, so the KeyboardInterrupt
    around glutMainLoop does not run. The display callback does run every frame,
    so reinstall the handler there and leave immediately.
    """

    def _quit(signum, frame):
        os._exit(0)

    real_run = fv._Viewer__run
    installed = False

    def run():
        nonlocal installed
        if not installed:
            signal.signal(signal.SIGINT, _quit)
            installed = True
        return real_run()

    fv._Viewer__run = run


class IMUClient:
    def __init__(self, host, port=1234, freq=30):
        self.host = host
        self.port = port
        self.freq = freq
        self.client_socket = socket.socket()
        self.connected = False
        print(f"connecting to {self.host}:{self.port}", flush=True)
        while not self.connected:
            try:
                self.client_socket.connect((self.host, self.port))
                self.connected = True
            except Exception as e:
                print(e)
                time.sleep(0.5)
        self.imu_queue = Queue(maxsize=1)
        identity = np.array([0.0, 0.0, 0.0, 1.0])
        self.last_imu = {"before": identity.copy(), "after": identity.copy()}

        Thread(target=self.imu_worker, daemon=True).start()

    def imu_worker(self):
        while True:
            try:
                data = self.client_socket.recv(1024)  # receive response
                data = pickle.loads(data)

                self.imu_queue.put(data)
            except:
                print("missed imu")

            time.sleep(1 / self.freq)

    def get_imu(self):
        try:
            self.last_imu = self.imu_queue.get(False)
        except:
            pass

        return self.last_imu


if __name__ == "__main__":

    parser = argparse.ArgumentParser()
    parser.add_argument("--ip", type=str, required=True, help="IP address of the robot")
    args = parser.parse_args()

    client = IMUClient(args.ip)
    print("connected", flush=True)

    # macOS kills the process if OpenGL runs before a window exists, and
    # GLUT has to stay on the main thread. Linux keeps the viewer thread.
    gl_update = _defer_camera_gl()
    fv = Viewer()
    print("orange frame: before the accel-offset correction", flush=True)
    print("green frame:  after the accel-offset correction", flush=True)

    before_pose = np.eye(4)
    after_pose = np.eye(4)
    before_pose[:3, 3] = [-0.12, 0.0, 0.12]
    after_pose[:3, 3] = [0.12, 0.0, 0.12]
    push_frame = fv.push_frame if hasattr(fv, "push_frame") else fv.pushFrame

    def pump():
        while True:
            sample = client.get_imu()
            try:
                if isinstance(sample, dict):
                    before_quat = sample["before"]
                    after_quat = sample["after"]
                else:
                    before_quat = sample
                    after_quat = sample
                before_pose[:3, :3] = R.from_quat(before_quat).as_matrix()
                after_pose[:3, :3] = R.from_quat(after_quat).as_matrix()
                push_frame(before_pose, "before offset", [0.95, 0.45, 0.1])
                push_frame(after_pose, "after offset", [0.2, 0.75, 0.3])
            except Exception as e:
                print("error", e)
                pass
            time.sleep(1 / 30)

    try:
        if gl_update is None:
            fv.start()
            pump()
        else:
            gl_update.ready = True
            Thread(target=pump, daemon=True).start()
            _quit_on_ctrl_c(fv)
            print("Ctrl-C 退出", flush=True)
            fv._Viewer__initGL()
    except KeyboardInterrupt:
        pass
