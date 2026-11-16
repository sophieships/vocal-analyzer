import json

import pytest

tokenizers = pytest.importorskip("tokenizers")

from benchmarks.phone_aligner.whisper_forced import with_first_merge  # noqa: E402


def test_with_first_merge_encodes_a_leading_space_and_t_as_one_token() -> None:
    vocab = {"Ġ": 0, "t": 1, "h": 2, "e": 3, "Ġt": 4, "he": 5, "Ġthe": 6}
    spec = json.dumps(
        {
            "version": "1.0",
            "model": {"type": "BPE", "vocab": vocab, "merges": ["h e", "Ġt he"]},
            "pre_tokenizer": {
                "type": "ByteLevel",
                "add_prefix_space": False,
                "trim_offsets": True,
                "use_regex": True,
            },
        }
    )

    assert tokenizers.Tokenizer.from_str(spec).encode(" the").ids == [0, 1, 5]
    assert with_first_merge(spec).encode(" the").ids == [6]
