import socket
import time
import numpy as np
import pickle
from queue import Queue
from threading import Thread
from scipy.spatial.transform import Rotation as R
from FramesViewer.viewer import Viewer
import argparse


class IMUClient:
    def __init__(self, host, port=1234, freq=30):
        self.host = host
        self.port = port
        self.freq = freq
        self.client_socket = socket.socket()
        self.connected = False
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

    fv = Viewer()
    fv.start()
    print("orange frame: before the accel-offset correction")
    print("green frame:  after the accel-offset correction")

    before_pose = np.eye(4)
    after_pose = np.eye(4)
    before_pose[:3, 3] = [-0.12, 0.0, 0.12]
    after_pose[:3, 3] = [0.12, 0.0, 0.12]
    push_frame = fv.push_frame if hasattr(fv, "push_frame") else fv.pushFrame
    try:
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
    except KeyboardInterrupt:
        pass
