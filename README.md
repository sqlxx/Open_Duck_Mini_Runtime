# Open Duck Mini Runtime

This tree runs on a Radxa Zero 3W. The image attached to older releases is a Raspberry Pi Zero 2W image. Do not flash it onto the Radxa.

## Install

Install the system packages, then this repo with `uv`. GPIO comes from Debian's `python3-libgpiod` 1.x. Create the virtual environment with the system Python and `--system-site-packages` before `uv sync`, or the environment cannot see that package. The system Python must be 3.10, 3.11, or 3.12. Do not install `gpiod` with uv. A PyPI `gpiod` 2.x install uses a different API. If `.venv` was created without `--system-site-packages`, delete it and run the `uv venv` command again.

```bash
sudo apt update
sudo apt install -y python3-libgpiod i2c-tools gpiod device-tree-compiler alsa-utils curl ca-certificates
```

A camera, if fitted, uses OpenCV Video4Linux. Install it from apt so the system-site environment can import it:

```bash
sudo apt install -y python3-opencv
```

Add your user to the device groups, then log out and back in:

```bash
sudo usermod -aG dialout,i2c,gpio,pwm,audio,video,bluetooth "$USER"
```

`dialout` is `/dev/ttyS4`, `i2c` is the IMU, `gpio` is libgpiod, `pwm` is the ear servos after the udev rule exports them, `audio` is the speaker, `video` is the camera, and `bluetooth` is the gamepad.

### Header overlays

In `rsetup`, enable these overlays and reboot:

- `i2c4-m0` — IMU on pins 27 and 28 (`/dev/i2c-4`)
- `i2s3-m0` — MAX98357 and the I2S microphone, card name `dummysound`
- `pwm14-m0` — left ear, pin 7, controller `fe700020.pwm`
- `pwm12-m1` — right ear, pin 21, controller `fe700000.pwm` (M1, not M0)
- `uart4-m1` — Feetech bus. Pin 16 is the board RX and pin 18 is the board TX (`/dev/ttyS4`)

Other header pins used by this tree:

| Function | Header pin | Line |
| --- | --- | --- |
| Left eye | 19 | `gpiochip4` line 19 |
| Right eye | 24 | `gpiochip4` line 22 |
| Left foot switch | 29 | `gpiochip3` line 11, active low |
| Right foot switch | 31 | `gpiochip3` line 12, active low |

The foot switches need the pull-up overlay in this repo. The Rockchip GPIO driver ignores pull-up requests from libgpiod, so without it a released switch reads as pressed:

```bash
dtc -@ -I dts -O dtb -o duck-feet-pullup.dtbo radxa/duck-feet-pullup.dts
sudo cp duck-feet-pullup.dtbo /boot/dtbo/
sudo u-boot-update
sudo reboot
```

### Audio and ear PWM

Playback goes through `dmix` on `dummysound`. `i2s-keepalive.service` keeps writing silence so the I2S clock stays up and the MAX98357 does not pop when the card opens and closes. Copy the board files from this repo:

```bash
sudo cp radxa/asoundrc /etc/asound.conf
rm -f ~/.asoundrc
sudo cp radxa/60-duck-ear-pwm.rules /etc/udev/rules.d/
sudo cp radxa/i2s-keepalive.service /etc/systemd/system/
sudo udevadm control --reload
sudo udevadm trigger --subsystem-match=pwm
sudo systemctl daemon-reload
sudo systemctl enable --now i2s-keepalive.service
```

### Python environment

From a checkout of this repository:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
# open a new shell so `uv` is on PATH

cp example_config.json ~/duck_config.json
uv venv --python /usr/bin/python3 --system-site-packages
uv sync
uv run python scripts/check_zero3.py
```

`check_zero3.py` lights each eye, prints the foot switches, moves both ears through 1.2 / 1.5 / 1.8 ms, then prints one gyro and accelerometer sample.

`~/duck_config.json` uses `serial_port` `/dev/ttyS4` at 1_000_000 baud. The Feetech bus is half-duplex. Keep a 3.3V half-duplex adapter between UART4 and the servo wire. Do not connect a 5V data line directly to pins 16 or 18. If the bus is still the USB adapter, set `serial_port` to `/dev/ttyACM0`.

The IMU is a BNO085 at I2C address `0x4B`. It calibrates on the chip. `projector` stays off until `projector_pin` is set, for example `{"chip": "gpiochip3", "line": 1}`.

Run later commands from the repository root so `uv run` uses this `.venv`.

## Gamepad

Turn the controller on and hold its pairing button. On the board:

```bash
bluetoothctl
scan on
```

Wait for the controller to appear, then:

```bash
pair <controller_mac_address>
trust <controller_mac_address>
connect <controller_mac_address>
```

The LED should stop blinking. Check the axes and buttons with:

```bash
uv run python mini_bdx_runtime/mini_bdx_runtime/ps4_controller.py
```

The layout measured on this duck is a DualShock 4: Cross is A, Circle is B, Square is X, Triangle is Y, L1 is LB, R1 is RB. L2 and R2 sit at -1 at rest.

## duck_config.json

`example_config.json` is the template. Copy it to `~/duck_config.json` if you have not already.

In that file, set `expression_features` for the eyes, projector, antennas, speaker, microphone, and camera you actually fitted. Set `imu_upside_down` if the BNO085 is mounted the other way up. Joint offsets go in `joints_offsets`.

## Test the IMU

```bash
uv run python mini_bdx_runtime/mini_bdx_runtime/raw_imu.py
```

Flat on the table, acceleration should sit near `(0, 0, +g)`. Nose down makes X negative. Left side down makes Y negative.

To check the frame from another computer, run this on the robot:

```bash
uv run python scripts/imu_server.py
```

and this on the computer, with the robot's address from `ip addr`:

```bash
uv run python scripts/imu_client.py --ip <robot_ip>
```

## Calibrate the IMU mount

The walk policy expects the accelerometer to read close to `(0, 0, +g)` while the duck stands still. If the IMU is mounted a little tilted, gravity leaks into X and Y and the policy sees the body as leaning. Set the joint offsets first, then run:

```bash
uv run python scripts/calibrate_imu.py
```

The script moves the duck to its standing pose. Hold it while it moves, then put it on flat, level ground. It averages two seconds of accelerometer data and prints `imu_accel_x_offset` and `imu_accel_y_offset`. Write them into `~/duck_config.json`. The walk subtracts them from every sample. Run it again only if the IMU is remounted, `imu_upside_down` changes, or the standing pose changes. If it reports a tilt over 5°, remount the IMU instead.

## Test the motors

```bash
uv run python scripts/check_motors.py
```

## Find the joint offsets

The script moves the robot to its zero pose. Keep it supported, and press Ctrl-C to turn the motors off.

```bash
uv run python scripts/find_soft_offsets.py
```

Write the printed offsets into `joints_offsets` in `~/duck_config.json`.

## Run the walk

Put `BEST_WALK_ONNX_2.onnx` in the repository root. The current checkpoint is published with the [Open Duck Mini v2 policy](https://github.com/apirrone/Open_Duck_Mini/blob/v2/BEST_WALK_ONNX_2.onnx).

```bash
uv run python scripts/v2_rl_walk_mujoco.py --onnx_model_path BEST_WALK_ONNX_2.onnx
```

`scripts/walk.sh` runs that same command through `uv`.

Controls:

- Cross / A pauses and unpauses
- Square / X toggles the projector, when `projector` is enabled and `projector_pin` is set
- Circle / B plays a random sound, when `speaker` is enabled
- Triangle / Y toggles head control. Leave this off; it can drive the neck past a safe pose
- L2 and R2 move the ears, when `antennas` is enabled
- L1 / LB, held, raises the walking frequency
- D-pad up and down step `phase_frequency_factor_offset` by 0.05
