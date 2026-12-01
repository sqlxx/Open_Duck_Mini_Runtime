import time
from queue import Queue
from threading import Thread

import adafruit_bno08x
import numpy as np
from scipy.spatial.transform import Rotation as R

from mini_bdx_runtime.zero3 import open_bno085, remap_matrix

# Standing accel is about this magnitude. calibrate_imu.py stores only the X and Y
# leftovers, so Z is recovered from it.
_GRAVITY = 9.81


def mount_rotation(accel_x_offset, accel_y_offset):
    """Tilt that takes policy-frame +Z onto the standing accelerometer direction.

    The offsets are the X and Y acceleration measured while the duck stands still,
    in the same frame as the remapped quaternion. Right-multiplying that quaternion
    by this rotation makes the standing pose read upright.
    """
    offset_xy = np.array([accel_x_offset, accel_y_offset], dtype=float)
    remaining = _GRAVITY * _GRAVITY - float(offset_xy @ offset_xy)
    if remaining <= 0.0:
        return R.identity()

    up = np.array([offset_xy[0], offset_xy[1], np.sqrt(remaining)])
    up /= np.linalg.norm(up)
    if np.linalg.norm(up[:2]) < 1e-8:
        return R.identity()

    rotation, _ = R.align_vectors([up], [[0.0, 0.0, 1.0]])
    return rotation


class Imu:
    def __init__(
        self,
        sampling_freq,
        user_pitch_bias=0,
        calibrate=False,
        upside_down=True,
        accel_x_offset=0.0,
        accel_y_offset=0.0,
    ):
        self.sampling_freq = sampling_freq
        self.user_pitch_bias = user_pitch_bias
        self.nominal_pitch_bias = 0
        self.calibrate = calibrate
        self.upside_down = upside_down
        self.accel_x_offset = accel_x_offset
        self.accel_y_offset = accel_y_offset

        self.imu = open_bno085()
        self.imu.enable_feature(adafruit_bno08x.BNO_REPORT_GAME_ROTATION_VECTOR)
        self._remap = R.from_matrix(remap_matrix(upside_down))
        self._mount = mount_rotation(accel_x_offset, accel_y_offset)

        if self.calibrate:
            print("BNO085 calibrates inside the chip. imu_calib_data.pkl is not used.")

        self.pitch_bias = self.nominal_pitch_bias + self.user_pitch_bias

        identity = np.array([0.0, 0.0, 0.0, 1.0])
        self.last_imu_data = {"before": identity.copy(), "after": identity.copy()}
        self.imu_queue = Queue(maxsize=1)
        Thread(target=self.imu_worker, daemon=True).start()

    def convert_axes(self, euler):
        euler = [np.pi + euler[1], euler[0], euler[2]]
        return euler

    def imu_worker(self):
        while True:
            s = time.time()
            try:
                # BNO085 game quaternion is (i, j, k, real): scalar last.
                raw_orientation = self.imu.game_quaternion
                if raw_orientation is None:
                    continue
                orientation = R.from_quat(raw_orientation) * self._remap.inv()
                euler = orientation.as_euler("xyz").copy()
            except Exception as e:
                print("[IMU]:", e)
                continue

            euler[1] -= np.deg2rad(self.pitch_bias)

            # scalar last, which is what isaac wants
            before = R.from_euler("xyz", euler)
            after = before * self._mount

            self.imu_queue.put(
                {"before": before.as_quat().copy(), "after": after.as_quat().copy()}
            )
            took = time.time() - s
            time.sleep(max(0, 1 / self.sampling_freq - took))

    def get_data(self, euler=False, mat=False):
        try:
            self.last_imu_data = self.imu_queue.get(False)  # non blocking
        except Exception:
            pass

        try:
            if not euler and not mat:
                return self.last_imu_data
            rotation = R.from_quat(self.last_imu_data["after"])
            if euler:
                return rotation.as_euler("xyz")
            return rotation.as_matrix()

        except Exception as e:
            print("[IMU]: ", e)
            return None


if __name__ == "__main__":
    from mini_bdx_runtime.duck_config import DuckConfig

    config = DuckConfig(ignore_default=True)
    imu = Imu(
        50,
        calibrate=True,
        upside_down=config.imu_upside_down,
        accel_x_offset=config.imu_accel_x_offset,
        accel_y_offset=config.imu_accel_y_offset,
    )
    while True:
        data = imu.get_data()
        print("before", np.around(data["before"], 3))
        print("after ", np.around(data["after"], 3))
        print("---")
        time.sleep(1 / 25)
