# Import mapped classes so Base.metadata and Alembic see every table.
from app.models.repository import Repository
from app.models.pull_request import PullRequest
from app.models.scan import Scan, ScanFile
from app.models.finding import Finding

__all__ = ["Repository", "PullRequest", "Scan", "ScanFile", "Finding"]
