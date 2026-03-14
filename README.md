# Indeed Job Scraper — Backend

FastAPI + Playwright + Strawberry GraphQL backend that scrapes Indeed job listings and serves them via a GraphQL API.

## Setup

```bash
# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Install Playwright browsers
playwright install chromium

# Copy env file and configure
cp .env.example .env

# Run the server
uvicorn app.main:app --reload
```

## GraphQL Playground

Visit `http://localhost:8000/graphql` for the interactive GraphQL IDE.

### Example Queries

**Scrape jobs (mutation):**
```graphql
mutation {
  scrapeJobs(query: "python developer", location: "New York", maxPages: 2) {
    success
    message
    jobsFound
    jobs {
      title
      company
      salary
      location
      url
    }
  }
}
```

**Get all jobs:**
```graphql
query {
  jobs(page: 1, perPage: 10) {
    total
    totalPages
    jobs {
      id
      title
      company
      location
      salary
      url
      datePosted
    }
  }
}
```

**Filter jobs:**
```graphql
query {
  jobs(filter: { search: "react", hasSalary: true }) {
    jobs {
      title
      company
      salary
    }
  }
}
```

**Get stats:**
```graphql
query {
  stats {
    totalJobs
    jobsWithSalary
    topCompanies { name count }
    topLocations { name count }
  }
}
```

## Docker

```bash
docker build -t indeed-scraper-backend .
docker run -p 8000:8000 indeed-scraper-backend
```

## Note on Scraping

Indeed may block automated scraping. This project is for **educational purposes**. Use responsibly and respect Indeed's Terms of Service. Consider adding delays, rotating user agents, or using their official API if available.
