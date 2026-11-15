"""Speech the resonance scale templates are trained on."""

from benchmarks.models import ArchiveSpec

ARCHIVES = {
    "librispeech_dev_clean": ArchiveSpec(
        key="librispeech_dev_clean",
        url="https://www.openslr.org/resources/12/dev-clean.tar.gz",
        format="tar.gz",
        expected_digest="76f87d090650617fca0cac8f88b9416e0ebf80350acb97b343a85fa903728ab3",
        license_spdx="CC-BY-4.0",
        commercial_use=True,
        redistribution="attribution",
        note=(
            "LibriSpeech dev-clean, 40 speakers of read English (Panayotov et al. 2015, "
            "openslr.org/12, 337 MB)."
        ),
    ),
}
