"""Rúnrit carving-engine errors. Every error names its remedy where one exists
(DESIGN §10.1: an error that names its remedy is Law 2 in the agent's idiom)."""


class RunritError(Exception):
    """Base error carrying a machine-readable code and a remedy."""

    code = "runrit_error"

    def __init__(self, message, remedy=None):
        super().__init__(message)
        self.message = message
        self.remedy = remedy

    def as_dict(self):
        return {"code": self.code, "message": self.message, "remedy": self.remedy}


class StoreUnreachable(RunritError):
    code = "store_unreachable"


class StoreRecoveryRequired(RunritError, RuntimeError):
    """A restore left both names or uncertain registry state. No more writes."""

    code = "store_recovery_required"


class FileNotInStore(RunritError):
    code = "file_not_in_store"


class PathOutsideStore(RunritError):
    code = "path_outside_store"


class ShelfTooDeep(RunritError):
    code = "shelf_too_deep"


class StoneNotFound(RunritError):
    code = "stone_not_found"


class TwoCarvers(RunritError):
    """A preconditioned carve was refused: the living file has moved.

    Carries the current stone's id and name so the caller can re-read,
    re-base, and retry (DESIGN §8.3, §10.4). Never a silent overwrite."""

    code = "two_carvers"

    def __init__(self, message, current_stone_id=None, current_stone_name=None,
                 remedy=None):
        super().__init__(message, remedy=remedy or
                         "Re-read the file, re-base on the current stone, and carve again.")
        self.current_stone_id = current_stone_id
        self.current_stone_name = current_stone_name

    def as_dict(self):
        d = super().as_dict()
        d["current_stone_id"] = self.current_stone_id
        d["current_stone_name"] = self.current_stone_name
        return d
