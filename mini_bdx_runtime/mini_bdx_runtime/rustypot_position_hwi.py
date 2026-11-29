import os
import termios
import time

import numpy as np
from rustypot import Sts3215PyController
from mini_bdx_runtime.duck_config import DuckConfig

# One sync read of the whole bus is a few milliseconds at 1 Mbps. This only
# bounds how long a silent servo can stall the control loop.
READ_TIMEOUT_S = 0.02


def _open_controller(port: str) -> Sts3215PyController:
    return Sts3215PyController(port, 1_000_000, READ_TIMEOUT_S)


def _ids(ids) -> list[int]:
    return [int(i) for i in ids]


class HWI:
    def __init__(self, duck_config: DuckConfig, usb_port: str = None):

        self.duck_config = duck_config
        if usb_port is None:
            usb_port = duck_config.serial_port

        # Order matters here
        self.joints = {
            "left_hip_yaw": 20,
            "left_hip_roll": 21,
            "left_hip_pitch": 22,
            "left_knee": 23,
            "left_ankle": 24,
            "neck_pitch": 30,
            "head_pitch": 31,
            "head_yaw": 32,
            "head_roll": 33,
            # "left_antenna": None,
            # "right_antenna": None,
            "right_hip_yaw": 10,
            "right_hip_roll": 11,
            "right_hip_pitch": 12,
            "right_knee": 13,
            "right_ankle": 14,
        }

        self.zero_pos = {
            "left_hip_yaw": 0,
            "left_hip_roll": 0,
            "left_hip_pitch": 0,
            "left_knee": 0,
            "left_ankle": 0,
            "neck_pitch": 0,
            "head_pitch": 0,
            "head_yaw": 0,
            "head_roll": 0,
            # "left_antenna":0,
            # "right_antenna":0,
            "right_hip_yaw": 0,
            "right_hip_roll": 0,
            "right_hip_pitch": 0,
            "right_knee": 0,
            "right_ankle": 0,
        }

        self.init_pos = {
            "left_hip_yaw": 0.002,
            "left_hip_roll": 0.053,
            "left_hip_pitch": -0.63,
            "left_knee": 1.368,
            "left_ankle": -0.784,
            "neck_pitch": 0.0,
            "head_pitch": 0.0,
            "head_yaw": 0,
            "head_roll": 0,
            # "left_antenna": 0,
            # "right_antenna": 0,
            "right_hip_yaw": -0.003,
            "right_hip_roll": -0.065,
            "right_hip_pitch": 0.635,
            "right_knee": 1.379,
            "right_ankle": -0.796,
        }

        self.joints_offsets = self.duck_config.joints_offset

        self.kps = np.ones(len(self.joints)) * 32  # default kp
        self.kds = np.ones(len(self.joints)) * 0  # default kd
        self.low_torque_kps = np.ones(len(self.joints)) * 2

        self.io = _open_controller(usb_port)

    def _drain_input(self):
        # A failed sync read leaves the other servos' replies in the UART.
        # 1.16.0 flushes and returns an error instead of panicking, but the
        # next transaction is still cleaner if those bytes are gone first.
        try:
            fd = os.open(
                self.duck_config.serial_port,
                os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK,
            )
        except OSError as exc:
            print(f"could not drain {self.duck_config.serial_port}: {exc}")
            self._reopen()
            return
        try:
            for _ in range(3):
                termios.tcflush(fd, termios.TCIFLUSH)
                time.sleep(0.005)
            termios.tcflush(fd, termios.TCIFLUSH)
        finally:
            os.close(fd)

    def _reopen(self):
        port = self.duck_config.serial_port
        if self.io is not None:
            self.io.close()
        self.io = None
        time.sleep(0.02)
        self.io = _open_controller(port)

    def _bus_call(self, fn):
        try:
            return fn()
        except KeyboardInterrupt:
            raise
        except BaseException as exc:
            print(exc)
            self._drain_input()
            try:
                return fn()
            except KeyboardInterrupt:
                raise
            except BaseException as exc:
                print(exc)
                self._reopen()
                return None

    def set_kps(self, kps):
        self.kps = kps
        ids = _ids(self.joints.values())
        self.io.sync_write_p_coefficient(ids, [int(kp) for kp in self.kps])

    def set_kds(self, kds):
        self.kds = kds
        ids = _ids(self.joints.values())
        self.io.sync_write_d_coefficient(ids, [int(kd) for kd in self.kds])

    def set_kp(self, id, kp):
        self.io.sync_write_p_coefficient([int(id)], [int(kp)])

    def turn_on(self):
        ids = _ids(self.joints.values())
        self.io.sync_write_p_coefficient(ids, [int(kp) for kp in self.low_torque_kps])
        print("turn on : low KPS set")
        time.sleep(1)

        self.set_position_all(self.init_pos)
        print("turn on : init pos set")

        time.sleep(1)

        self.io.sync_write_p_coefficient(ids, [int(kp) for kp in self.kps])
        print("turn on : high kps")

    def turn_off(self):
        ids = _ids(self.joints.values())
        self.io.sync_write_torque_enable(ids, [False] * len(ids))

    def set_position(self, joint_name, pos):
        """
        pos is in radians
        """
        id = self.joints[joint_name]
        pos = pos + self.joints_offsets[joint_name]
        self.io.sync_write_goal_position([int(id)], [float(pos)])

    def set_position_all(self, joints_positions):
        """
        joints_positions is a dictionary with joint names as keys and joint positions as values
        Warning: expects radians
        """
        ids_positions = {
            self.joints[joint]: position + self.joints_offsets[joint]
            for joint, position in joints_positions.items()
        }

        ids = _ids(self.joints.values())
        positions = [float(ids_positions[joint_id]) for joint_id in ids]
        self._bus_call(lambda: self.io.sync_write_goal_position(ids, positions))

    def get_present_positions(self, ignore=[]):
        """
        Returns the present positions in radians
        """

        present_positions = self._bus_call(
            lambda: self.io.sync_read_present_position(_ids(self.joints.values()))
        )
        if present_positions is None:
            return None

        present_positions = [
            pos - self.joints_offsets[joint]
            for joint, pos in zip(self.joints.keys(), present_positions)
            if joint not in ignore
        ]
        return np.array(np.around(present_positions, 3))

    def get_present_velocities(self, rad_s=True, ignore=[]):
        """
        Returns the present velocities in rad/s (default) or rev/min
        """
        present_velocities = self._bus_call(
            lambda: self.io.sync_read_present_velocity(_ids(self.joints.values()))
        )
        if present_velocities is None:
            return None

        present_velocities = [
            vel
            for joint, vel in zip(self.joints.keys(), present_velocities)
            if joint not in ignore
        ]

        return np.array(np.around(present_velocities, 3))
