"""
Measure how much gravity a slightly tilted IMU mount leaks into X and Y while
the duck stands still in its walking pose, and print the offsets to put in
duck_config.json. The walk subtracts them from every accelerometer sample.

Run it again only if the IMU is remounted, imu_upside_down changes, or the
standing pose (init_pos) changes.
"""

import argparse
import json
import os
import time

import numpy as np

from mini_bdx_runtime.duck_config import DuckConfig
from mini_bdx_runtime.raw_imu import Imu
from mini_bdx_runtime.rustypot_position_hwi import HWI

HOME_DIR = os.path.expanduser("~")

SAMPLING_FREQ = 50
NUM_SAMPLES = 100
MAX_STD = 0.05  # m/s^2, the duck must be still
REMOUNT_DEG = 5.0


def wait_for_imu(imu):
    while np.linalg.norm(imu.get_data()["accelero"]) < 1.0:
        time.sleep(0.05)


def measure(imu):
    samples = []
    for _ in range(NUM_SAMPLES):
        samples.append(np.array(imu.get_data()["accelero"], dtype=float))
        time.sleep(1 / SAMPLING_FREQ)
    samples = np.array(samples)
    return samples.mean(axis=0), samples.std(axis=0)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--duck_config_path", type=str, default=f"{HOME_DIR}/duck_config.json"
    )
    args = parser.parse_args()

    duck_config = DuckConfig(config_json_path=args.duck_config_path)

    print("This script turns the motors on and moves the duck to its standing pose.")
    print("Hold the duck while it moves. Press Ctrl-C at any time to turn the motors off.")
    input("Press Enter to start.")

    hwi = HWI(duck_config)
    interrupted = False
    try:
        hwi.turn_on()
        imu = Imu(SAMPLING_FREQ, upside_down=duck_config.imu_upside_down)
        wait_for_imu(imu)

        while True:
            input(
                "\nPut the duck on flat, level ground and let go. "
                "Press Enter when it stands still."
            )
            time.sleep(1.0)
            mean, std = measure(imu)
            if std[0] < MAX_STD and std[1] < MAX_STD:
                break
            print(
                f"The duck moved during the measurement "
                f"(std x {std[0]:.3f}, y {std[1]:.3f} m/s^2). Try again."
            )

        g = np.linalg.norm(mean)
        print(f"\nMean acceleration: {np.around(mean, 3)} m/s^2, |a| = {g:.2f}")

        if mean[2] <= 0:
            print("Z is not positive, so imu_upside_down is probably wrong. No offsets.")
            return
        if abs(g - 9.81) > 1.0:
            print("|a| is far from 9.81 m/s^2. Check the IMU before using these offsets.")

        x_deg = np.degrees(np.arcsin(mean[0] / g))
        y_deg = np.degrees(np.arcsin(mean[1] / g))
        print(
            f"Mount tilt: {x_deg:+.2f} deg front/back (negative is nose down), "
            f"{y_deg:+.2f} deg sideways (negative is left side down)"
        )
        if max(abs(x_deg), abs(y_deg)) > REMOUNT_DEG:
            print(
                f"The mount is tilted more than {REMOUNT_DEG:.0f} deg. "
                "Remount the IMU flatter instead of compensating this much."
            )

        print("\nAdd these to ~/duck_config.json:\n")
        print(
            json.dumps(
                {
                    "imu_accel_x_offset": round(float(mean[0]), 4),
                    "imu_accel_y_offset": round(float(mean[1]), 4),
                },
                indent=4,
            )
        )
    except KeyboardInterrupt:
        interrupted = True
        print("\nStopped.")
    finally:
        if not interrupted:
            print("\nHold the duck securely. Turning the motors off will make it fall.")
            try:
                input("Press Enter when you have it.")
            except (KeyboardInterrupt, EOFError):
                print()
        hwi.turn_off()
        print("Motors off.")


if __name__ == "__main__":
    main()
