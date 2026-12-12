# Consolidated prompt for Airtribe-GTM-SchoolMgmt

Build Airtribe-GTM-SchoolMgmt, an AI-assisted go-to-market application for a business that sells cloud School ERP software to Indian schools.

## Business objective

Help the sales team spend less time researching schools and more time speaking with suitable prospects. The application should discover schools, collect relevant public information, rank prospects by fit and buying intent, and explain each recommendation. It should also provide a public website where schools can submit enquiries.

The School ERP is the product being sold. It is an annual SaaS subscription covering fee management, attendance, parent communication, admissions, exams, payroll, transport, and a mobile app.

## Users

- Sales representatives start discovery runs, review qualified leads, and research prospects.
- Sales reviewers approve or reject proposed outreach.
- School representatives use the public website to submit enquiries.

## 1. Discover schools

Let a sales representative specify a city, state, education board, school type, and target number of schools. Use a campaign targeting up to 50 private CBSE schools in Bengaluru, Karnataka, as the walkthrough example.

Use the CBSE affiliation directory for CBSE schools and Google Places when configured. If those sources provide too few results, use AI to suggest additional candidates and identify them as unverified until supported by a source. Record the discovery source and its URL when available. Deduplicate schools within and across runs using normalized school name and city.

## 2. Enrich school profiles

Use official school websites and other public sources to collect available details such as website, address, student count, and professional contacts. Capture contact name, role, email, and phone where published. Prioritize contacts such as principals, owners, correspondents, and directors. Preserve source and collection details so a sales representative can verify the information. Leave unavailable fields blank.

## 3. Score and prioritize prospects

Prefer private schools, with 700–2,000 students as the ideal size band. Calculate an explainable score out of 100 using these weights:

- Student count: 25%
- School type: 20%
- Technology fit: 20%
- Buying intent: 20%
- Contact availability: 15%

Use AI to assess likely ERP needs and buying signals such as growth, operational pain, or active evaluation. Treat inferred buying intent as an assessment and record the evidence where available. Store each component score, the total score, and a short explanation in plain English.

Assign High priority at 80 or above, Medium at 60 to below 80, and Low below 60. Route High-priority leads toward outreach review. Keep Medium- and Low-priority leads available for later review.

## 4. Give sales users access to results

Provide an internal API to start discovery runs, list leads, view an individual lead, record outreach approval decisions, and retrieve pipeline counts. Allow lead filtering by city, priority, and status. Show the school profile, available contacts, score, priority, and explanation on the lead detail view.

Track the status and outcome of each run, including counts of schools discovered, schools enriched, leads qualified, and High-priority leads. When a draft exists, let a reviewer approve or reject it and record their decision and notes. The first release ends at the outreach review handoff, with external message delivery planned for a later release.

## 5. Provide a public enquiry website

Serve a responsive homepage at the application’s base URL. Include an Enquire button that opens an accessible popup form with five required fields:

- First name
- Last name
- Email
- Phone number
- Requirements in plain text, limited to 50 characters

Show a character counter. Validate the fields in both the browser and backend, including the 50-character limit. Save successful submissions to PostgreSQL with a timestamp and show a confirmation only after the save succeeds. If submission fails, preserve the visitor’s entries so they can retry. Keep enquiry details private. An internal enquiry list page can be delivered with the sales dashboard.

## 6. Package and verify the application

Use a Python FastAPI backend, PostgreSQL for persistence, Alembic for versioned migrations, and LangGraph to orchestrate discovery, enrichment, and qualification. Serve the public front end from the same application. Configure OpenAI, PostgreSQL, and optional integrations through environment variables. Keep credentials out of source control and the Docker image.

Provide Docker Desktop and Railway deployment instructions. Accept Railway’s PostgreSQL connection URL, run migrations at startup, listen on the configured PORT, and expose /health. Document the required DATABASE_URL and OPENAI_API_KEY variables.

Verify the release in Docker Desktop against a fresh PostgreSQL database. Confirm the homepage and Enquire dialog work in Chrome, a valid 50-character submission is saved with all five fields, and a 51-character submission is rejected by both the browser and backend. Check that a discovery run can produce ranked leads and that a repeat run does not duplicate school records. Use controlled test data for checks that depend on external APIs.

## 7. Plan the next releases

- Build an internal sales dashboard with discovery runs, qualified leads, approvals, and a private enquiry inbox.
- Add a product knowledge assistant that uses approved ERP documentation.
- Generate outreach drafts, apply suppression checks, and integrate Gmail and WhatsApp after human approval.
- Track replies, calls, notes, follow-ups, and demo meetings.
- Track sales opportunities by stage, expected value in INR, and expected close date.

Deliver the runnable application, database migrations, deployment instructions, and a short verification report. Identify which capabilities are complete, which were verified with test data, and which belong to the roadmap.
