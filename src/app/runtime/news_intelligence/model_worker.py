from __future__ import annotations

import argparse
from itertools import islice
import json
from pathlib import Path
import sys
import time
from typing import Any


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="M1 frozen-model JSONL worker.")
    subparsers = parser.add_subparsers(dest="stage", required=True)
    embedding = subparsers.add_parser("embedding")
    embedding.add_argument("--model-path", required=True, type=Path)
    embedding.add_argument(
        "--max-tokens", type=int, default=512, choices=range(1, 513), metavar="1..512"
    )
    embedding.add_argument("--batch-size", type=int, choices=range(1, 9), default=1)
    embedding.add_argument("--profile", action="store_true")
    nli = subparsers.add_parser("nli")
    nli.add_argument("--model-path", required=True, type=Path)
    nli.add_argument("--onnx-path", required=True, type=Path)
    nli.add_argument(
        "--max-tokens", type=int, default=512, choices=range(1, 513), metavar="1..512"
    )
    nli.add_argument(
        "--batch-size", type=int, default=16, choices=range(1, 17), metavar="1..16"
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if args.stage == "embedding":
        return _run_embedding(args.model_path, args.max_tokens, args.batch_size, args.profile)
    if args.stage == "nli":
        return _run_nli(
            args.model_path, args.onnx_path, args.max_tokens, args.batch_size
        )
    raise AssertionError(f"unsupported stage: {args.stage}")


def _run_embedding(model_path: Path, max_tokens: int, batch_size: int, profile: bool) -> int:
    started = time.monotonic()
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(str(model_path), local_files_only=True, device="cpu")
    model.max_seq_length = max_tokens
    load_seconds = time.monotonic() - started
    encode_seconds = 0.0
    requests = iter(_requests())
    while batch := list(islice(requests, batch_size)):
        started = time.monotonic()
        vectors = model.encode(
            [_required_text(request, "text") for request in batch],
            batch_size=batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        encode_seconds += time.monotonic() - started
        for request, vector in zip(batch, vectors, strict=True):
            _respond({"request_id": request.get("request_id"),
                      "embedding": [float(value) for value in vector]})
    if profile:
        _respond({"profile": {"load_seconds": load_seconds, "encode_seconds": encode_seconds}})
    return 0


def _run_nli(
    model_path: Path, onnx_path: Path, max_tokens: int, batch_size: int
) -> int:
    import numpy as np
    import onnxruntime as ort
    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(str(model_path), local_files_only=True)
    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    input_names = {item.name for item in session.get_inputs()}
    entailment_index, contradiction_index = _nli_label_indices(model_path)
    for request in _requests():
        premise = _required_text(request, "premise")
        hypotheses = request.get("hypotheses")
        if (
            not isinstance(hypotheses, list)
            or not hypotheses
            or not all(isinstance(value, str) for value in hypotheses)
        ):
            raise ValueError("hypotheses must be a non-empty string list")
        if len(hypotheses) > batch_size:
            raise ValueError(f"hypotheses exceed frozen batch size {batch_size}")
        encoded = tokenizer(
            [premise] * len(hypotheses),
            hypotheses,
            padding=True,
            truncation=True,
            max_length=max_tokens,
            return_tensors="np",
        )
        inputs = {
            name: np.asarray(value, dtype=np.int64)
            for name, value in encoded.items()
            if name in input_names
        }
        logits = session.run(None, inputs)[0]
        entailment_scores = _zero_shot_multi_label_scores(
            logits,
            entailment_index=entailment_index,
            contradiction_index=contradiction_index,
        )
        _respond(
            {
                "request_id": request.get("request_id"),
                "entailment_scores": [
                    float(value) for value in entailment_scores
                ],
            }
        )
    return 0


def _requests():
    for line_number, line in enumerate(sys.stdin, start=1):
        if not line.strip():
            continue
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError(f"request line {line_number} must be an object")
        yield value


def _required_text(request: dict[str, Any], key: str) -> str:
    value = request.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _respond(value: dict[str, object]) -> None:
    print(json.dumps(value, ensure_ascii=False, separators=(",", ":")), flush=True)


def _softmax(values):
    import numpy as np

    shifted = values - np.max(values, axis=-1, keepdims=True)
    exponentials = np.exp(shifted)
    return exponentials / np.sum(exponentials, axis=-1, keepdims=True)


def _zero_shot_multi_label_scores(
    logits, *, entailment_index: int, contradiction_index: int
):
    """Match Transformers' multi-label zero-shot NLI normalization.

    Neutral is intentionally excluded: each candidate label is scored by a
    binary softmax over contradiction versus entailment.
    """
    pair_logits = logits[:, [contradiction_index, entailment_index]]
    return _softmax(pair_logits)[:, 1]


def _nli_label_indices(model_path: Path) -> tuple[int, int]:
    config = json.loads((model_path / "config.json").read_text(encoding="utf-8"))
    labels: dict[str, int] = {}
    label_to_id = config.get("label2id")
    if isinstance(label_to_id, dict):
        for label, index in label_to_id.items():
            normalized = str(label).casefold()
            if normalized in {"entailment", "contradiction"} and isinstance(index, int):
                labels[normalized] = index
    id_to_label = config.get("id2label")
    if isinstance(id_to_label, dict):
        for index, label in id_to_label.items():
            normalized = str(label).casefold()
            if normalized in {"entailment", "contradiction"}:
                labels.setdefault(normalized, int(index))
    if set(labels) != {"entailment", "contradiction"}:
        raise ValueError(
            "frozen NLI config must define entailment and contradiction labels"
        )
    if labels["entailment"] == labels["contradiction"]:
        raise ValueError("entailment and contradiction labels must use distinct indices")
    return labels["entailment"], labels["contradiction"]


if __name__ == "__main__":
    raise SystemExit(main())
