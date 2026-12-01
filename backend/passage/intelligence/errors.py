"""Explicit capability boundary for unfinished Phase 0 engines."""


class EngineNotImplemented(NotImplementedError):
    def __init__(self, operation: str) -> None:
        self.operation = operation
        super().__init__(f"{operation} is scheduled after Phase 0")
