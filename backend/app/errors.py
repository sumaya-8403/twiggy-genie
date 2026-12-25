class TwiggyError(Exception):
    """A rule said no. `code` is for programs, `message` is for people."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.status = code, message, status
