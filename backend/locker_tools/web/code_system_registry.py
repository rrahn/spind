from .booking.code_system import CodeSystem


class CodeSystemRegistry:
    def __init__(self) -> None:
        self._systems: dict[str, CodeSystem] = {}

    def register(self, system: CodeSystem) -> None:
        key = type(system).__name__
        if key in self._systems:
            raise ValueError(f"Code system already registered: {key}")
        self._systems[key] = system

    def get(self, key: str) -> CodeSystem:
        return self._systems[key]

    def __contains__(self, key: str) -> bool:
        return key in self._systems
