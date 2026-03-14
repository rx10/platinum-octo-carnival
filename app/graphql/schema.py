import strawberry
import logging
from sqlalchemy import select, func, or_
from app.database import async_session
from app.models import Job
from app.scrapers.indeed import IndeedScraper
from app.graphql.types import JobType, ScrapeResult, PaginatedJobs, JobFilter

logger = logging.getLogger(__name__)


def job_to_type(job: Job) -> JobType:
    return JobType(
        id=job.id,
        indeed_id=job.indeed_id,
        title=job.title,
        company=job.company,
        location=job.location,
        salary=job.salary,
        job_type=job.job_type,
        description=job.description,
        url=job.url,
        date_posted=job.date_posted,
        scraped_at=job.scraped_at,
        search_query=job.search_query,
        search_location=job.search_location,
    )


@strawberry.type
class Query:
    @strawberry.field
    async def jobs(
        self,
        page: int = 1,
        per_page: int = 20,
        filter: JobFilter | None = None,
        sort_by: str = "scraped_at",
        sort_order: str = "desc",
    ) -> PaginatedJobs:
        """Fetch paginated jobs with optional filters."""
        async with async_session() as session:
            query = select(Job)

            if filter:
                conditions = []
                if filter.search:
                    term = f"%{filter.search}%"
                    conditions.append(
                        or_(
                            Job.title.ilike(term),
                            Job.company.ilike(term),
                            Job.description.ilike(term),
                        )
                    )
                if filter.company:
                    conditions.append(Job.company.ilike(f"%{filter.company}%"))
                if filter.location:
                    conditions.append(Job.location.ilike(f"%{filter.location}%"))
                if filter.has_salary:
                    conditions.append(Job.salary.isnot(None))

                if conditions:
                    query = query.where(*conditions)

            # Count total
            count_query = select(func.count()).select_from(query.subquery())
            total = (await session.execute(count_query)).scalar() or 0

            # Sort
            sort_col = getattr(Job, sort_by, Job.scraped_at)
            if sort_order == "desc":
                query = query.order_by(sort_col.desc())
            else:
                query = query.order_by(sort_col.asc())

            # Paginate
            offset = (page - 1) * per_page
            query = query.offset(offset).limit(per_page)

            result = await session.execute(query)
            jobs = result.scalars().all()

            return PaginatedJobs(
                jobs=[job_to_type(j) for j in jobs],
                total=total,
                page=page,
                per_page=per_page,
                total_pages=(total + per_page - 1) // per_page,
            )

    @strawberry.field
    async def job(self, id: str) -> JobType | None:
        """Fetch a single job by ID."""
        async with async_session() as session:
            result = await session.execute(select(Job).where(Job.id == id))
            job = result.scalar_one_or_none()
            return job_to_type(job) if job else None

    @strawberry.field
    async def stats(self) -> "StatsType":
        """Get aggregate stats about scraped jobs."""
        async with async_session() as session:
            total = (await session.execute(select(func.count(Job.id)))).scalar() or 0
            with_salary = (
                await session.execute(
                    select(func.count(Job.id)).where(Job.salary.isnot(None))
                )
            ).scalar() or 0

            companies_result = await session.execute(
                select(Job.company, func.count(Job.id).label("count"))
                .group_by(Job.company)
                .order_by(func.count(Job.id).desc())
                .limit(10)
            )
            top_companies = [
                CompanyStat(name=row[0], count=row[1])
                for row in companies_result.all()
            ]

            locations_result = await session.execute(
                select(Job.location, func.count(Job.id).label("count"))
                .where(Job.location.isnot(None))
                .group_by(Job.location)
                .order_by(func.count(Job.id).desc())
                .limit(10)
            )
            top_locations = [
                LocationStat(name=row[0], count=row[1])
                for row in locations_result.all()
            ]

            return StatsType(
                total_jobs=total,
                jobs_with_salary=with_salary,
                top_companies=top_companies,
                top_locations=top_locations,
            )


@strawberry.type
class CompanyStat:
    name: str
    count: int


@strawberry.type
class LocationStat:
    name: str
    count: int


@strawberry.type
class StatsType:
    total_jobs: int
    jobs_with_salary: int
    top_companies: list[CompanyStat]
    top_locations: list[LocationStat]


@strawberry.type
class Mutation:
    @strawberry.mutation
    async def scrape_jobs(
        self,
        query: str,
        location: str = "",
        max_pages: int = 3,
    ) -> ScrapeResult:
        """Trigger a scrape of Indeed for the given query and location."""
        try:
            scraper = IndeedScraper()
            jobs = await scraper.scrape(query=query, location=location, max_pages=max_pages)

            # Re-read from DB to get saved records
            async with async_session() as session:
                result = await session.execute(
                    select(Job)
                    .where(Job.search_query == query)
                    .order_by(Job.scraped_at.desc())
                    .limit(len(jobs))
                )
                db_jobs = result.scalars().all()

            return ScrapeResult(
                success=True,
                message=f"Scraped {len(jobs)} jobs for '{query}' in '{location}'",
                jobs_found=len(jobs),
                jobs_saved=len(db_jobs),
                jobs=[job_to_type(j) for j in db_jobs],
            )
        except Exception as e:
            logger.error(f"Scrape failed: {e}")
            return ScrapeResult(
                success=False,
                message=f"Scrape failed: {str(e)}",
                jobs_found=0,
                jobs_saved=0,
                jobs=[],
            )

    @strawberry.mutation
    async def delete_all_jobs(self) -> bool:
        """Delete all jobs from the database."""
        async with async_session() as session:
            await session.execute(select(Job))  # load
            from sqlalchemy import delete
            await session.execute(delete(Job))
            await session.commit()
        return True


schema = strawberry.Schema(query=Query, mutation=Mutation)
