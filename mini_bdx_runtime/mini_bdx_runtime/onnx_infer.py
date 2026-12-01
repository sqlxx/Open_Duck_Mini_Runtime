import onnxruntime


class OnnxInfer:
    def __init__(self, onnx_model_path, input_name="obs", awd=False):
        self.onnx_model_path = onnx_model_path
        self.ort_session = onnxruntime.InferenceSession(
            self.onnx_model_path, providers=["CPUExecutionProvider"]
        )
        self.input_name = input_name
        self.awd = awd

    def infer(self, inputs):
        if self.awd:
            outputs = self.ort_session.run(None, {self.input_name: [inputs]})
            return outputs[0][0]
        else:
            outputs = self.ort_session.run(
                None, {self.input_name: inputs.astype("float32")}
            )
            return outputs[0]


if __name__ == "__main__":
    import argparse
    import numpy as np
    import time

    parser = argparse.ArgumentParser()
    parser.add_argument("-o", "--onnx_model_path", type=str, required=True)
    args = parser.parse_args()

    oi = OnnxInfer(args.onnx_model_path, awd=True)
    # awd=True adds the batch axis, so a model input of (1, 101) needs a vector of 101.
    shape = oi.ort_session.get_inputs()[0].shape
    dims = [dim if isinstance(dim, int) and dim > 0 else 1 for dim in shape]
    if len(dims) > 1 and dims[0] == 1:
        dims = dims[1:]
    obs_size = int(np.prod(dims))
    inputs = np.zeros(obs_size, dtype=np.float32)

    action = oi.infer(inputs)
    print("model input", shape, "obs", inputs.shape, "action", np.shape(action))
    print(action)

    times = []
    for _ in range(1000):
        start = time.time()
        oi.infer(inputs)
        times.append(time.time() - start)

    print("Average time: ", sum(times) / len(times))
    print("Average fps: ", 1 / (sum(times) / len(times)))
