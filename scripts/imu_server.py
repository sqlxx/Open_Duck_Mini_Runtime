import argparse
import os
import pickle
import socket
import time
from threading import Thread

from mini_bdx_runtime.duck_config import DuckConfig
from mini_bdx_runtime.imu import Imu

HOME_DIR = os.path.expanduser("~")


class IMUServer:
    def __init__(self, imu):
        self.host = "0.0.0.0"
        self.port = 1234

        self.server_socket = socket.socket()
        self.server_socket.setsockopt(
            socket.SOL_SOCKET, socket.SO_REUSEADDR, 1
        )  # enable address reuse

        self.server_socket.bind((self.host, self.port))

        self.imu = imu
        self.stop = False

        Thread(target=self.run, daemon=True).start()

    def run(self):
        while not self.stop:
            self.server_socket.listen(1)
            conn, address = self.server_socket.accept()  # accept new connection
            print("Connection from: " + str(address))
            try:
                while True:
                    data = self.imu.get_data()
                    data = pickle.dumps(data)
                    conn.send(data)  # send data to the client
                    time.sleep(1 / 30)
            except Exception:
                pass

        self.server_socket.close()
        print("thread closed")
        time.sleep(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--duck_config_path", type=str, default=f"{HOME_DIR}/duck_config.json"
    )
    parser.add_argument("--pitch_bias", type=float, default=0, help="deg")
    args = parser.parse_args()

    duck_config = DuckConfig(config_json_path=args.duck_config_path)
    print(
        "IMU upside_down="
        f"{duck_config.imu_upside_down} "
        f"accel offsets x={duck_config.imu_accel_x_offset} "
        f"y={duck_config.imu_accel_y_offset}"
    )
    imu = Imu(
        50,
        user_pitch_bias=args.pitch_bias,
        upside_down=duck_config.imu_upside_down,
        accel_x_offset=duck_config.imu_accel_x_offset,
        accel_y_offset=duck_config.imu_accel_y_offset,
    )
    imu_server = IMUServer(imu)
    try:
        while True:
            time.sleep(0.01)
    except KeyboardInterrupt:
        print("Closing server")
        imu_server.stop = True

    time.sleep(2)
