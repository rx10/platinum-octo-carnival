import strawberry
from datetime import datetime


@strawberry.type
class JobType:
    id: str
    indeed_id: str
    title: str
    company: str
    location: str | None = None
    salary: str | None = None
    job_type: str | None = None
    description: str | None = None
    url: str | None = None
    date_posted: str | None = None
    scraped_at: datetime | None = None
    search_query: str | None = None
    search_location: str | None = None


@strawberry.type
class ScrapeResult:
    success: bool
    message: str
    jobs_found: int
    jobs_saved: int
    jobs: list[JobType]


@strawberry.type
class PaginatedJobs:
    jobs: list[JobType]
    total: int
    page: int
    per_page: int
    total_pages: int


@strawberry.input
class JobFilter:
    search: str | None = None
    company: str | None = None
    location: str | None = None
    has_salary: bool | None = None
