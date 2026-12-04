class OrderError(Exception):
    """An order action failed; ``status_code`` and ``type`` shape the API response."""

    def __init__(self, status_code: int, type_: str, msg: str) -> None:
        super().__init__(msg)
        self.status_code = status_code
        self.type = type_
        self.msg = msg
