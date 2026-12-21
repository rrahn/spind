from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class Grade:
    number: int

    def __post_init__(self) -> None:
        if type(self.number) is not int:
            raise TypeError("A grade number must be an integer.")
        if self.number < 1:
            raise ValueError("A grade must be a positive integer.")
