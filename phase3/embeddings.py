from phase3.resources import WEIGHTS, digest, locked, new_run, read, save, time, weight
import numpy as np
from vr.index import passages


class Encoder:
    def __init__(self, name):
        self.name = name
        if name == "mini":
            from tokenizers import Tokenizer
            import onnxruntime as ort

            self.tokenizer = Tokenizer.from_file(weight("tokenizer"))
            self.tokenizer.enable_truncation(max_length=128)
            self.tokenizer.enable_padding(
                pad_id=self.tokenizer.token_to_id("<pad>"), pad_token="<pad>"
            )
            config = ort.SessionOptions()
            config.intra_op_num_threads = 5
            self.session = ort.InferenceSession(
                weight("mini"), config, providers=["CPUExecutionProvider"]
            )
        elif name == "bge":
            from local_runtime import activate, EMBED

            weight("bge")
            self.cfg = activate().RAGLiteConfig(
                embedder=f"llama-cpp-python/{EMBED}@512", llm="local", reranker=None
            )
        else:
            raise ValueError(name)

    def encode(self, texts, query=False):
        if self.name == "mini":
            encoded = self.tokenizer.encode_batch(texts)
            inputs = {
                key: np.array([getattr(x, attr) for x in encoded], dtype=np.int64)
                for key, attr in [
                    ("input_ids", "ids"),
                    ("attention_mask", "attention_mask"),
                    ("token_type_ids", "type_ids"),
                ]
            }
            states = self.session.run(None, inputs)[0]
            mask = inputs["attention_mask"][:, :, None]
            v = (states * mask).sum(1) / mask.sum(1)
        else:
            from raglite._embed import embed_strings, embed_strings_without_late_chunking

            fn = embed_strings if query else embed_strings_without_late_chunking
            v = np.vstack([fn([s], config=self.cfg) for s in texts])
        v = v.astype("float32")
        v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)
        if not np.isfinite(v).all():
            raise ValueError("invalid embedding")
        return v


def build(run):
    locked()
    cat = read("results/main-chunks.json")
    pairs = [(i, s) for i, c in cat.items() for s in passages(c)]
    info = {
        "models": {k: dict(file=p.name, sha256=h) for k, (p, h) in WEIGHTS.items()},
        "indexes": {},
    }
    for name in ["mini", "bge"]:
        t = time.perf_counter()
        enc = Encoder(name)
        ready = time.perf_counter()
        rows = []
        for i in range(0, len(pairs), 12):
            rows.append(enc.encode([s for _, s in pairs[i : i + 12]]))
            if i % 120 == 0:
                print(name, i, flush=True)
        mat = np.vstack(rows)
        assert mat.shape == (1069, 384)
        path = run / (name + ".npz")
        np.savez(
            path,
            vectors=mat,
            ids=np.asarray([i for i, _ in pairs]),
            model=name,
            sha=WEIGHTS[name][1],
        )
        info["indexes"][name] = dict(
            load_s=ready - t,
            build_s=time.perf_counter() - ready,
            shape=mat.shape,
            bytes=path.stat().st_size,
            sha=digest(path.read_bytes()),
        )
        save(run / "index.json", info)
        print(info["indexes"][name], flush=True)


if __name__ == "__main__":
    import sys

    build(new_run(sys.argv[1]))
