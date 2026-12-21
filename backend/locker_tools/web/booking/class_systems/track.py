from dataclasses import dataclass


@dataclass(frozen=True)
class Track:
    label: str

    def __post_init__(self) -> None:
        if not isinstance(self.label, str):
            raise TypeError("A track label must be a string.")
        if len(self.label) != 1 or not self.label.isascii() or not self.label.isalpha():
            raise ValueError("A track label must be one ASCII letter.")
        object.__setattr__(self, "label", self.label.upper())
