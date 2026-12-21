import pytest

from locker_tools.web.booking.class_systems.track import Track


class TestTrack:
    def test_track_label_is_canonicalized(self) -> None:
        assert Track("n").label == "N"

    @pytest.mark.parametrize("label", ["", "AB", "7", "Ä"])
    def test_invalid_track_labels_are_rejected(self, label: str) -> None:
        with pytest.raises(ValueError):
            Track(label)

    def test_non_string_track_label_is_rejected(self) -> None:
        with pytest.raises(TypeError):
            Track(7)  # type: ignore[arg-type]
