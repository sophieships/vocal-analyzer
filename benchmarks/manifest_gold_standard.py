"""External-reference benchmark suite.

The gold-standard suite carries rows with ``expected_values`` backed by
licensed, externally sourced, or project-generated acoustic references.
PTDB-TUG anchors acoustic pitch against paired laryngograph-derived REF F0
tracks, and CMU ARCTIC bdl, jmk and slt rows score the 0.95 release audio
against an EGG F0 reference derived from the WAVEGG originals. SpAA-LAB
anchors licensed sustained vowel formants against review-pinned acoustic
benchmark references. Synthetic KlattGrid vowels add
known-resonance formant checks across F0/ceiling stressors, and seeded-noise
KlattGrid variants add acoustic voice-quality smoke checks. These are
acoustic reproducibility anchors, not perceptual validation.
"""

from __future__ import annotations

from benchmarks.manifest_public import ARCHIVES as PUBLIC_ARCHIVES
from benchmarks.manifest_public import CMU_JMK_ARCHIVE
from benchmarks.manifest_sustained_vowel import ARCHIVES as SUSTAINED_VOWEL_ARCHIVES
from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.tolerances import MetricTolerance
from benchmarks.validation import (
    arctic_egg,
    comparators,
    ptdb_tug,
    spaa_vowels,
    synthetic_formants,
)

ARCHIVES: dict[str, ArchiveSpec] = {
    "ptdb_tug_speech_data": ArchiveSpec(
        key="ptdb_tug_speech_data",
        url=ptdb_tug.PTDB_TUG_BASE_URL,
        format="ptdb_tug_http",
        license_spdx=ptdb_tug.PTDB_TUG_LICENSE,
        commercial_use=True,
        redistribution="attribution",
        note=(
            "PTDB-TUG official per-file HTTP tree; downloads selected MIC WAVs "
            "and paired REF F0 sidecars on demand."
        ),
    ),
    "cmu_bdl": PUBLIC_ARCHIVES["cmu_bdl"],
    "cmu_jmk": CMU_JMK_ARCHIVE,
    "cmu_slt": PUBLIC_ARCHIVES["cmu_slt"],
    "spaa_vowels": SUSTAINED_VOWEL_ARCHIVES["spaa_vowels"],
    "synthetic_formants": ArchiveSpec(
        key="synthetic_formants",
        url=synthetic_formants.SYNTHETIC_FORMANT_SOURCE_URL,
        format="synthetic_formants",
        license_spdx=synthetic_formants.SYNTHETIC_FORMANT_LICENSE,
        commercial_use=True,
        redistribution="free",
        note=(
            "Project-generated Praat KlattGrid vowels and seeded-noise voice-quality "
            "fixtures; WAVs are generated deterministically on demand."
        ),
    ),
}

PITCH_ANCHORS: tuple[ptdb_tug.PTDBPitchAnchor, ...] = (
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="F01",
        utterance_id="sa1",
        reference_mean_hz=194.5530332315,
        reference_median_hz=192.057136536,
        reference_voiced_fraction=0.24968474148802017,
        reference_sha256="947f6bfcbb38776e7730aca30784aac16d6ec1c06c72803d9985af56181a21ea",
        reference_size_bytes=31605,
        tags=("female", "read_speech", "sa", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="F01",
        utterance_id="si455",
        reference_mean_hz=191.3704938327647,
        reference_median_hz=190.252983093,
        reference_voiced_fraction=0.17346938775510204,
        reference_sha256="03579d40d477b050ee29979d4132a317ed5db9243921c64bb22de9262b317b43",
        reference_size_bytes=29896,
        tags=("female", "read_speech", "si", "low_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="F02",
        utterance_id="sa2",
        reference_mean_hz=188.83547660768704,
        reference_median_hz=201.577651978,
        reference_voiced_fraction=0.20381231671554254,
        reference_sha256="d2886a2e92da41b27142389d34de69904bd4633fe69feb361a4152ae638b6ba4",
        reference_size_bytes=27018,
        tags=("female", "read_speech", "sa", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="F02",
        utterance_id="sx48",
        reference_mean_hz=223.12606471292565,
        reference_median_hz=228.04017639149998,
        reference_voiced_fraction=0.2019099590723056,
        reference_sha256="137e2c4b2de6c86b2ba2557576ac26f563b0a96a00e9cc19c4cbbae871572775",
        reference_size_bytes=28939,
        tags=("female", "read_speech", "sx", "high_f0", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="F03",
        utterance_id="sa1",
        reference_mean_hz=206.85322966807001,
        reference_median_hz=205.7442016605,
        reference_voiced_fraction=0.2734375,
        reference_sha256="a43b638ae98414aee20df5d6bee2ef8bb3b315381e5614c8a3ac017379ebeae9",
        reference_size_bytes=29499,
        tags=("female", "read_speech", "sa", "high_f0", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="F03",
        utterance_id="si831",
        reference_mean_hz=198.95847513327047,
        reference_median_hz=198.548217773,
        reference_voiced_fraction=0.3087912087912088,
        reference_sha256="059fee1a87bd5b2f25dbbde17f47a7894dda7d1bf01d213cdde0106a19bd58b3",
        reference_size_bytes=34117,
        tags=("female", "read_speech", "si", "high_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="F04",
        utterance_id="sa2",
        reference_mean_hz=177.29009765427517,
        reference_median_hz=178.05619812,
        reference_voiced_fraction=0.20454545454545456,
        reference_sha256="fcfe28024543fbb2b7e172f787a74aac9215e8be3c332099cb92f89961cc553b",
        reference_size_bytes=27228,
        tags=("female", "read_speech", "sa", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="F04",
        utterance_id="sx138",
        reference_mean_hz=187.79169317392947,
        reference_median_hz=180.6824646,
        reference_voiced_fraction=0.195,
        reference_sha256="a6453f702c425c2ae2fc095208c298864cdc45562bf42d06fc5dc5be076aeb95",
        reference_size_bytes=28475,
        tags=("female", "read_speech", "sx", "low_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="F05",
        utterance_id="sa1",
        reference_mean_hz=204.24630225400645,
        reference_median_hz=200.384414673,
        reference_voiced_fraction=0.189718482252142,
        reference_sha256="8e83eddd7b69dadb61168498dc35914a8b57a5ef9532811e71ab6bab8ebf3474",
        reference_size_bytes=28388,
        tags=("female", "read_speech", "sa", "high_f0", "low_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="F05",
        utterance_id="si1209",
        reference_mean_hz=187.36354289808105,
        reference_median_hz=189.4491729735,
        reference_voiced_fraction=0.2592087312414734,
        reference_sha256="f81b84764304389dac9cb40bbb0db5b858d089110938fa4292c9b26906f28290",
        reference_size_bytes=27363,
        tags=("female", "read_speech", "si", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="F06",
        utterance_id="sa2",
        reference_mean_hz=160.05120094871128,
        reference_median_hz=176.260398865,
        reference_voiced_fraction=0.27153284671532846,
        reference_sha256="e67d678d4ad71b8835fd5d894a9cea1faae7183dcace0edbd79dae7883d7e69e",
        reference_size_bytes=26835,
        tags=(
            "female",
            "read_speech",
            "sa",
            "mid_voiced_fraction",
            "octave_risk",
            "laryngograph_ref",
        ),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="F06",
        utterance_id="sx228",
        reference_mean_hz=191.62835372121353,
        reference_median_hz=197.872207642,
        reference_voiced_fraction=0.216260162601626,
        reference_sha256="fd6afbcbb53367084ded17ead72ff8af0c32d1581fbbd40bb6932d2b09d8180e",
        reference_size_bytes=24139,
        tags=("female", "read_speech", "sx", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="M01",
        utterance_id="sa1",
        reference_mean_hz=114.02935492812792,
        reference_median_hz=112.940910339,
        reference_voiced_fraction=0.23564593301435408,
        reference_sha256="58d67bbedc5d870a9fdbb13baca19b6be9adb1201e27f5895e5a699163522bc7",
        reference_size_bytes=31774,
        tags=("male", "read_speech", "sa", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="M01",
        utterance_id="sx8",
        reference_mean_hz=107.38096450546611,
        reference_median_hz=106.683158875,
        reference_voiced_fraction=0.24147339699863574,
        reference_sha256="0390f995e5a0962b0a286cc4ed698e3a9dc6eb58f89903238cdbe8ade171b39c",
        reference_size_bytes=28563,
        tags=("male", "read_speech", "sx", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="M02",
        utterance_id="sa2",
        reference_mean_hz=99.40129965926879,
        reference_median_hz=96.2472610474,
        reference_voiced_fraction=0.20674486803519063,
        reference_sha256="4e84a59ec7360ddf69c418aa0df0ea3609f7d61b15c22fea0d6ae4bdc638519e",
        reference_size_bytes=24239,
        tags=("male", "read_speech", "sa", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="M02",
        utterance_id="si642",
        reference_mean_hz=98.37002292835946,
        reference_median_hz=100.231628418,
        reference_voiced_fraction=0.2173274596182085,
        reference_sha256="6675cebaf5f60f8dfb2cbed010c91b055cf580599f9d0d79c8139d699a7b502a",
        reference_size_bytes=23196,
        tags=("male", "read_speech", "si", "mid_voiced_fraction", "low_recall", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="M03",
        utterance_id="sa1",
        reference_mean_hz=78.78108570973073,
        reference_median_hz=78.88366699215001,
        reference_voiced_fraction=0.24150943396226415,
        reference_sha256="c3a14dd8fbb545cba1bb47c23fecf5b560970e38b55274c8e7d7cf4263f5859e",
        reference_size_bytes=30742,
        tags=("male", "read_speech", "sa", "low_f0", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="M03",
        utterance_id="sx93",
        reference_mean_hz=83.61783690093657,
        reference_median_hz=83.1485137939,
        reference_voiced_fraction=0.15196078431372548,
        reference_sha256="7aeee962fa1ea07c146d7d62fb05866becc7416fb7f549ae06a057ae1685b762",
        reference_size_bytes=23002,
        tags=("male", "read_speech", "sx", "low_f0", "low_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="M04",
        utterance_id="sa2",
        reference_mean_hz=106.62223766051308,
        reference_median_hz=106.947982788,
        reference_voiced_fraction=0.22109826589595374,
        reference_sha256="585a2b7c00c75a7fde5d2ad9f8467a21e57d3fe1e5343641b8153d98fa76089c",
        reference_size_bytes=25548,
        tags=("male", "read_speech", "sa", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="M04",
        utterance_id="si1020",
        reference_mean_hz=111.55546749340529,
        reference_median_hz=110.7586288455,
        reference_voiced_fraction=0.24963289280469897,
        reference_sha256="9daf4681e35ed90b324f64c103787cc75d9b7f640462f404130747b0052fb6d7",
        reference_size_bytes=25694,
        tags=("male", "read_speech", "si", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="M05",
        utterance_id="sa1",
        reference_mean_hz=127.94722050366616,
        reference_median_hz=127.4044570925,
        reference_voiced_fraction=0.2886297376093295,
        reference_sha256="a56a0877ee0462acb4b0a869ed7cfa05065210de0def494d54f26cc54bac582b",
        reference_size_bytes=24992,
        tags=("male", "read_speech", "sa", "high_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="M05",
        utterance_id="sx183",
        reference_mean_hz=120.76420557655601,
        reference_median_hz=117.095333099,
        reference_voiced_fraction=0.234375,
        reference_sha256="98e50c97151864244f46b9165acbd0ce645162145b7ce800ac4ab025e0dca9ab",
        reference_size_bytes=22390,
        tags=("male", "read_speech", "sx", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="M06",
        utterance_id="sa2",
        reference_mean_hz=117.8288221660342,
        reference_median_hz=116.831691742,
        reference_voiced_fraction=0.2679830747531735,
        reference_sha256="0363d9c9ed9939286a30434d883506412c047b3516312cd389e9eba9c1e2a531",
        reference_size_bytes=27138,
        tags=("male", "read_speech", "sa", "mid_voiced_fraction", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="M06",
        utterance_id="si1398",
        reference_mean_hz=120.81471631167625,
        reference_median_hz=116.598571777,
        reference_voiced_fraction=0.2115677321156773,
        reference_sha256="89dcd693de64b7397d975068ea58b13191f18a44002252de799ffdcb6dc8b515",
        reference_size_bytes=23395,
        tags=("male", "read_speech", "si", "mid_voiced_fraction", "laryngograph_ref"),
    ),
)


def _pitch_entry(anchor: ptdb_tug.PTDBPitchAnchor) -> CorpusEntry:
    return CorpusEntry(
        entry_id=f"ptdb-tug-{anchor.speaker_id.lower()}-{anchor.utterance_id}",
        dataset="ptdb_tug",
        archive_key="ptdb_tug_speech_data",
        source_name=ptdb_tug.audio_source_name(anchor.speaker_id, anchor.utterance_id),
        speaker_id=anchor.speaker_id,
        language="en",
        bucket="external_pitch_anchor",
        expected_stressor="laryngograph-derived F0 reference",
        tags=("gold_standard", "pitch_anchor", "ptdb_tug", *anchor.tags),
        license_note="PTDB-TUG ODbL-1.0",
        expected_values=ptdb_tug.expected_values(anchor),
        reference_source=ptdb_tug.reference_source(anchor),
    )


def _arctic_egg_entry(anchor: arctic_egg.ArcticEggAnchor) -> CorpusEntry:
    return CorpusEntry(
        entry_id=anchor.entry_id,
        dataset="cmu_arctic",
        archive_key=f"cmu_{anchor.speaker_id}",
        source_name=anchor.source_name,
        speaker_id=anchor.speaker_id,
        language="en",
        bucket="external_pitch_anchor",
        expected_stressor="EGG-derived F0 reference",
        tags=(
            "gold_standard",
            "pitch_anchor",
            "arctic_egg",
            arctic_egg.ARCTIC_EGG_SPEAKER_SEX[anchor.speaker_id],
            "read_speech",
            "egg_ref",
        ),
        license_note="CMU ARCTIC",
        expected_values=arctic_egg.expected_values(anchor),
        reference_source=arctic_egg.reference_source(anchor),
    )


def _formant_entry(anchor: spaa_vowels.SpAAFormantAnchor) -> CorpusEntry:
    return CorpusEntry(
        entry_id=f"gold-standard-{anchor.entry_id}",
        dataset="spaa_vowels",
        archive_key="spaa_vowels",
        source_name=anchor.source_name,
        speaker_id=anchor.speaker_id,
        language="und",
        bucket="external_formant_anchor",
        expected_stressor="licensed sustained-vowel formant reference",
        tags=("gold_standard", "formant_anchor", "spaa_vowels", *anchor.tags),
        relation_group=anchor.relation_group,
        relation_role=anchor.relation_role,
        license_note="CC-BY 4.0 via Zenodo",
        expected_values=spaa_vowels.expected_values(anchor),
        reference_source=spaa_vowels.reference_source(anchor),
    )


def _synthetic_formant_entry(anchor: synthetic_formants.SyntheticFormantAnchor) -> CorpusEntry:
    return CorpusEntry(
        entry_id=anchor.entry_id,
        dataset="synthetic_formants",
        archive_key="synthetic_formants",
        source_name=f"{anchor.entry_id}.wav",
        speaker_id=anchor.profile,
        language="und",
        bucket="synthetic_formant_anchor",
        expected_stressor="known KlattGrid formant targets across F0 and ceiling stressors",
        tags=("gold_standard", "formant_anchor", "synthetic", *anchor.tags),
        license_note="Project-generated fixture under MIT",
        expected_values=synthetic_formants.expected_values(anchor),
        reference_source=synthetic_formants.reference_source(anchor),
    )


def _synthetic_voice_quality_entry(
    anchor: synthetic_formants.SyntheticVoiceQualityAnchor,
) -> CorpusEntry:
    return CorpusEntry(
        entry_id=anchor.entry_id,
        dataset="synthetic_voice_quality",
        archive_key="synthetic_formants",
        source_name=f"{anchor.entry_id}.wav",
        speaker_id="synthetic-vq",
        language="und",
        bucket="synthetic_voice_quality_anchor",
        expected_stressor="seeded acoustic noise stressor for voice-quality metrics",
        tags=("gold_standard", "voice_quality_anchor", "synthetic", *anchor.tags),
        relation_group="synthetic-vq-a-noise",
        relation_role=anchor.relation_role,
        license_note="Project-generated fixture under MIT",
        reference_source=synthetic_formants.voice_quality_reference_source(anchor),
        comparator_metadata=comparators.voice_quality_offline_reference(anchor.entry_id),
    )


PITCH_ENTRIES: tuple[CorpusEntry, ...] = tuple(_pitch_entry(anchor) for anchor in PITCH_ANCHORS)
ARCTIC_EGG_ENTRIES: tuple[CorpusEntry, ...] = tuple(
    _arctic_egg_entry(anchor) for anchor in arctic_egg.ANCHORS
)
FORMANT_ENTRIES: tuple[CorpusEntry, ...] = tuple(
    _formant_entry(anchor) for anchor in spaa_vowels.FORMANT_ANCHORS
)
SYNTHETIC_FORMANT_ENTRIES: tuple[CorpusEntry, ...] = tuple(
    _synthetic_formant_entry(anchor) for anchor in synthetic_formants.FORMANT_ANCHORS
)
SYNTHETIC_VOICE_QUALITY_ENTRIES: tuple[CorpusEntry, ...] = tuple(
    _synthetic_voice_quality_entry(anchor) for anchor in synthetic_formants.VOICE_QUALITY_ANCHORS
)
ENTRIES: tuple[CorpusEntry, ...] = (
    *PITCH_ENTRIES,
    *ARCTIC_EGG_ENTRIES,
    *FORMANT_ENTRIES,
    *SYNTHETIC_FORMANT_ENTRIES,
    *SYNTHETIC_VOICE_QUALITY_ENTRIES,
)

GOLD_STANDARD_MANIFEST = SuiteManifest(
    name="gold-standard",
    version="v0.6-arctic-egg-anchor",
    archives=ARCHIVES,
    entries=ENTRIES,
    metric_tolerances={
        "pitch.mean": MetricTolerance(absolute=30.0, relative=0.15),
        "pitch.median": MetricTolerance(absolute=15.0, relative=0.08),
        # KlattGrid targets are exact at synthesis time, but Burg formant
        # extraction shifts with high F0 and formant-ceiling stressors. Suite
        # overrides also apply to the SpAA rows that share this manifest.
        "formants.f1_median": MetricTolerance(absolute=120.0, relative=0.08),
        "formants.f2_median": MetricTolerance(absolute=180.0, relative=0.08),
        "formants.f3_median": MetricTolerance(absolute=220.0, relative=0.08),
    },
)
