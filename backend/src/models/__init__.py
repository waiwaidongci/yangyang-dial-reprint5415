"""Register all SQLAlchemy tables in every entry point using this package."""

from .account import Account
from .booklet import Booklet, BookletClaim, BookletReview
from .dataset import Dataset
from .review import Review
from .run import Run

__all__ = ['Account', 'Booklet', 'BookletClaim', 'BookletReview', 'Dataset', 'Review', 'Run']
