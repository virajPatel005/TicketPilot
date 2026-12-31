"""Checks on the UI's built-in demo sample tickets."""
import re

from ui.main import SAMPLES

EXPECTED_SUBJECTS = {
    "VPN disconnects every few minutes",
    "Forgot my password",
    "Printer not printing",
    "Clicked a phishing link",
    "Intern needs patient-level data",
    "What food is in the canteen today?",
    "Files encrypted and ransom note",
}


def test_every_sample_has_subject_description_and_caption():
    assert len(SAMPLES) == 7
    for label, (subject, description, caption) in SAMPLES.items():
        assert label.strip()
        assert isinstance(subject, str) and subject.strip(), label
        assert isinstance(description, str) and description.strip(), label
        assert isinstance(caption, str) and caption.strip(), label
        assert "\n" not in caption, label
    assert {v[0] for v in SAMPLES.values()} == EXPECTED_SUBJECTS


def test_sample_descriptions_have_no_first_name_signoff():
    for label, (_, description, _) in SAMPLES.items():
        assert not re.search(r"Thanks,\s+[A-Z][a-z]+\s*$", description), label
