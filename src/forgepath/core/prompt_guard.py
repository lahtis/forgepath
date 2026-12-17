"""Optional local text classification for prompt injection warnings."""

from __future__ import annotations

from collections.abc import Iterator
from itertools import islice
from pathlib import Path


class PromptGuard:
    def __init__(self, model_path: Path) -> None:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.tokenizer = AutoTokenizer.from_pretrained(
            model_path, local_files_only=True, trust_remote_code=False, use_fast=True
        )
        self.model = AutoModelForSequenceClassification.from_pretrained(
            model_path, local_files_only=True, trust_remote_code=False, use_safetensors=True
        ).eval()
        self.torch = torch
        labels = {str(label).upper(): int(index) for index, label in self.model.config.id2label.items()}
        attack_labels = {"MALICIOUS", "INJECTION", "JAILBREAK"}
        self.attack_ids = [index for label, index in labels.items() if label in attack_labels]
        if set(labels) == {"LABEL_0", "LABEL_1"}:
            self.attack_ids = [labels["LABEL_1"]]
        if not self.tokenizer.is_fast or not 0 < len(self.attack_ids) < len(labels):
            raise ValueError("Unsupported tokenizer or classifier labels")
        self.window_size = min(
            self.tokenizer.model_max_length,
            getattr(self.model.config, "max_position_embeddings", 512),
            512,
        ) - self.tokenizer.num_special_tokens_to_add(pair=False)
        if self.window_size < 2:
            raise ValueError("Classifier window is too small")

    def scores(self, text: str) -> Iterator[tuple[int, int, float]]:
        tokens = self.tokenizer(
            text, add_special_tokens=False, return_offsets_mapping=True, verbose=False
        )
        ids = tokens["input_ids"]
        offsets = tokens["offset_mapping"]
        step = self.window_size - min(64, self.window_size // 2)

        def windows() -> Iterator[tuple[int, int, list[int]]]:
            for start in range(0, len(ids), step):
                end = min(start + self.window_size, len(ids))
                yield offsets[start][0], offsets[end - 1][1], ids[start:end]
                if end == len(ids):
                    break

        remaining = windows()
        while batch := list(islice(remaining, 8)):
            features = [
                self.tokenizer.prepare_for_model(ids, add_special_tokens=True)
                for _, _, ids in batch
            ]
            inputs = self.tokenizer.pad(features, padding=True, return_tensors="pt")
            with self.torch.inference_mode():
                logits = self.model(**inputs).logits
                risks = logits.softmax(dim=-1)[:, self.attack_ids].sum(dim=-1).tolist()
            for (start, end, _), risk in zip(batch, risks, strict=True):
                yield start, end, risk
