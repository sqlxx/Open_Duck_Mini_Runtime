import time
from collections import defaultdict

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

        # (op, exception type, message) -> list of (first_s, retry_s, retry_ok)
        self.bus_failures = defaultdict(list)

    def _bus_call(self, fn, op):
        # rustypot keeps the UART open exclusively, so a second open of
        # /dev/ttyS4 returns EBUSY. The next call flushes leftover replies
        # itself before sending.
        # Failures are only recorded here: printing inside the 50 Hz loop
        # costs more than the failure itself. See print_bus_stats().
        t0 = time.perf_counter()
        try:
            return fn()
        except KeyboardInterrupt:
            raise
        except Exception as first:
            first_s = time.perf_counter() - t0
            t1 = time.perf_counter()
            try:
                result = fn()
                retry_ok = True
            except KeyboardInterrupt:
                raise
            except Exception:
                result = None
                retry_ok = False
            key = (op, type(first).__name__, str(first))
            self.bus_failures[key].append(
                (first_s, time.perf_counter() - t1, retry_ok)
            )
            return result

    def print_bus_stats(self):
        if not self.bus_failures:
            print("bus: no failures")
            return
        total = sum(len(v) for v in self.bus_failures.values())
        print(f"bus: {total} failures")
        for (op, name, msg), rows in sorted(
            self.bus_failures.items(), key=lambda kv: -len(kv[1])
        ):
            first_ms = sorted(r[0] * 1000 for r in rows)
            retry_ms = sorted(r[1] * 1000 for r in rows)
            ok = sum(r[2] for r in rows)
            print(f"  {len(rows)}x {op} {name}: {msg}")
            print(
                f"     first median {first_ms[len(rows) // 2]:.1f} ms, "
                f"max {first_ms[-1]:.1f} ms | "
                f"retry median {retry_ms[len(rows) // 2]:.1f} ms, "
                f"max {retry_ms[-1]:.1f} ms | "
                f"retry ok {ok}/{len(rows)}"
            )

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
        self._bus_call(
            lambda: self.io.sync_write_goal_position(ids, positions), "write_pos"
        )

    def get_present_positions(self, ignore=[]):
        """
        Returns the present positions in radians
        """

        present_positions = self._bus_call(
            lambda: self.io.sync_read_present_position(_ids(self.joints.values())),
            "read_pos",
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
            lambda: self.io.sync_read_present_velocity(_ids(self.joints.values())),
            "read_vel",
        )
        if present_velocities is None:
            return None

        present_velocities = [
            vel
            for joint, vel in zip(self.joints.keys(), present_velocities)
            if joint not in ignore
        ]

        return np.array(np.around(present_velocities, 3))

    def get_bus_voltage(self):
        """Median servo-bus voltage in volts. The register unit is 0.1 V."""
        raw = self._bus_call(
            lambda: self.io.sync_read_present_voltage(_ids(self.joints.values())),
            "read_voltage",
        )
        if raw is None or len(raw) == 0:
            return None
        return float(np.median([float(v) * 0.1 for v in raw]))
