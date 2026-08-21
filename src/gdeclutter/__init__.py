"""GDeclutter - a local CLI tool to index and declutter Gmail inboxes."""

__version__ = "0.1.0"


class GDeclutterError(Exception):
    """User-facing error with a short remedy."""

    def __init__(self, message: str, remedy: str = "") -> None:
        self.message = message
        self.remedy = remedy
        super().__init__(message)

    def format_user(self) -> str:
        if self.remedy:
            return f"{self.message}\n{self.remedy}"
        return self.message
