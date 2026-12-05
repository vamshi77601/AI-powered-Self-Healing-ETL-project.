# AI-Powered Self-Healing ETL Pipeline

An agentic ETL operations demo built with **TinyFish Browser Agent API**
and **Google Cloud Platform (GCP)**.

The project demonstrates how an ETL failure can be detected,
investigated through browser automation, converted into a structured
remediation decision, and automatically retried when the issue is safe
to recover from.

> **Demo scenario:** A BigQuery CSV load fails because one or more
> records contain malformed values. The TinyFish agent investigates the
> failure and recommends a recovery action. The GCP function parses that
> decision and retries the load while allowing a configured number of
> bad records.

## Why this exists

ETL failures often require an engineer to open monitoring or cloud
consoles, inspect job errors, identify the root cause, decide whether a
retry is safe, and execute the recovery manually.

This prototype explores a more autonomous workflow:

-   Detect failed ETL jobs automatically.
-   Use a browser agent to inspect the relevant cloud console and gather
    failure context.
-   Return a structured remediation recommendation.
-   Execute an approved recovery path, such as retrying a CSV load while
    skipping malformed rows.
-   Leave non-recoverable issues, such as schema changes, for manual
    intervention.

## Architecture

``` mermaid
flowchart TD
    A[CSV file uploaded to Cloud Storage] --> B[BigQuery load job]
    B -->|Job failure audit log| C[Eventarc trigger]
    C --> D[Cloud Run function / Cloud Functions Gen2]
    D --> E[TinyFish browser agent]
    E --> F[Investigate BigQuery job in browser]
    F --> G[Structured JSON decision]
    G --> H{Recovery action}
    H -->|Malformed rows; safe to skip| I[Retry BigQuery load]
    H -->|Schema or other non-recoverable issue| J[Manual intervention]
    I --> K[Verify retry result]
```

### Main components

  -----------------------------------------------------------------------
  Component                           Responsibility
  ----------------------------------- -----------------------------------
  Google Cloud Storage                Stores the incoming CSV file

  BigQuery                            Runs the ETL/load job and records
                                      job status

  Cloud Audit Logs                    Records BigQuery job activity

  Eventarc                            Routes matching audit-log events to
                                      the function

  Cloud Run function (2nd gen)        Receives the event, invokes the
                                      agent, parses the decision and
                                      coordinates remediation

  TinyFish API                        Runs browser automation to inspect
                                      the cloud console and investigate
                                      the failure

  BigQuery Python client              Submits the retry load job with the
                                      recovery configuration

  Cloud Logging                       Captures execution logs and
                                      troubleshooting details
  -----------------------------------------------------------------------

## Workflow

1.  A CSV file is uploaded to the configured Cloud Storage bucket.
2.  A BigQuery load job attempts to load the file using a predefined
    table schema.
3.  If the job fails, the matching BigQuery audit-log event is routed
    through Eventarc.
4.  The Gen2 function receives the CloudEvent and starts the TinyFish
    browser agent.
5.  TinyFish navigates the relevant console view, investigates the
    failure and returns a structured decision.
6.  The function parses the decision:
    -   `skip_bad_rows_and_retry`: retry the load with an explicitly
        configured `max_bad_records` value.
    -   `manual_fix_required`: stop automated remediation and report
        that human intervention is required.
7.  The function records the retry outcome in Cloud Logging.

## Example agent decision

``` json
{
  "action": "skip_bad_rows_and_retry",
  "reason": "The load failed because malformed CSV records exceeded the configured bad-record limit. The remaining records appear compatible with the target schema."
}
```

The function should treat the agent response as a recommendation, not as
executable code. Only explicitly supported actions should be accepted.

## Example recovery configuration

For a CSV containing a header row and a small number of malformed
records, the retry job can use a configuration similar to:

``` python
from google.cloud import bigquery

job_config = bigquery.LoadJobConfig(
    source_format=bigquery.SourceFormat.CSV,
    skip_leading_rows=1,
    max_bad_records=2,
    autodetect=False,
)
```

Set `max_bad_records` to the number of malformed records that the demo
is intentionally prepared to tolerate. Do not increase it blindly:
skipped records are not loaded, so the resulting dataset may be
incomplete.

## Demo scenarios

### Scenario 1 --- Diagnosis and escalation

Use a failure that cannot safely be repaired by skipping rows, such as a
source-to-target schema mismatch.

Expected outcome:

-   TinyFish investigates the failure.
-   The agent returns `manual_fix_required`.
-   The function does not launch a retry.
-   The issue is surfaced for manual correction.

### Scenario 2 --- Automatic recovery

Use a CSV whose header is handled correctly and which contains a small
number of malformed data rows, for example:

``` csv
order_id,amount
1,100
2,200
3,ABC
4,400
5,500
```

Target schema:

  Field        Type
  ------------ ---------
  `order_id`   `INT64`
  `amount`     `INT64`

Initial load settings should be strict (`skip_leading_rows=1`,
`max_bad_records=0`) so the malformed record causes the load to fail.
The agent can then recommend `skip_bad_rows_and_retry`. The retry should
use a suitable non-zero `max_bad_records` value.

Make sure every CSV row has the expected number of columns. The header
must be skipped; otherwise the header itself can be reported as a
malformed record.

## Repository structure

A suggested layout (adjust to match the files in your repository):

``` text
.
├── main.py
├── requirements.txt
├── README.md
└── .gitignore
```

-   `main.py` --- Gen2 event handler, TinyFish API invocation, response
    parsing, decision handling and BigQuery retry logic.
-   `requirements.txt` --- Python dependencies required by the function.

## Configuration

Configure these values for your own GCP project:

-   GCP project ID
-   GCP region
-   Cloud Storage bucket and CSV object path
-   BigQuery dataset and destination table
-   TinyFish API key
-   Eventarc audit-log filters

Use environment variables or Secret Manager for credentials and
environment-specific settings. **Never commit API keys, service-account
keys, access tokens, or other secrets to GitHub.**

Example environment variable name:

``` text
TINYFISH_API_KEY
```

Do not put the actual key in source code or in this README.

## Deployment overview

This project uses a **2nd-generation Cloud Function**, which runs on
Cloud Run infrastructure and can be triggered by Eventarc.

A typical deployment requires:

1.  Enable the required GCP APIs (Cloud Functions, Cloud Run, Eventarc,
    Cloud Build, Artifact Registry, BigQuery, Cloud Storage and Cloud
    Logging as applicable).
2.  Configure the function's runtime service account with only the
    permissions it needs.
3.  Grant the Eventarc service agent the required service-agent
    permissions.
4.  Grant the function service account permission to receive Eventarc
    events and invoke the Cloud Run service as required by the trigger
    configuration.
5.  Grant the function service account BigQuery job-creation permission
    and the necessary access to the source bucket and destination
    dataset/table.
6.  Deploy the Gen2 function with the correct entry point, region, event
    filters and timeout.
7.  Upload a test CSV and inspect Cloud Logging for the event, agent
    decision and retry result.

The exact deployment command and Eventarc filters depend on the event
type and project configuration. Verify the audit-log method filter
against the actual event emitted by your BigQuery job before relying on
it in production.

## IAM and security notes

Use a dedicated runtime service account where possible and grant
least-privilege access.

Typical permissions to evaluate include:

-   `roles/eventarc.eventReceiver` for the event receiver identity,
    where required.
-   `roles/run.invoker` for the identity invoking the Cloud Run service.
-   `roles/bigquery.jobUser` to create BigQuery jobs.
-   Appropriate BigQuery dataset/table permissions for the required load
    operation.
-   Appropriate Cloud Storage object-read permissions for the input
    file.
-   Required Eventarc service-agent permissions for the Google-managed
    service agent.

Avoid granting broad project-level roles such as Owner or Editor just to
make the demo work. Confirm which identity is making each API call
before changing IAM.

## Reliability and safety considerations

This is a prototype and should be hardened before production use.

-   **Idempotency:** Event-driven delivery can be repeated. Record
    processed event/job IDs and prevent duplicate retries.
-   **Retry limits:** Set a maximum retry count and avoid retry loops.
-   **Decision validation:** Accept only known action values; treat
    missing or malformed JSON as a no-op/manual escalation.
-   **Bad-record limits:** Skipping rows causes data loss by design.
    Apply a strict threshold and record how many rows were rejected.
-   **Schema mismatch:** Do not attempt to solve schema changes by
    increasing `max_bad_records`.
-   **Verification:** Confirm the retry job's final state and report
    success only after BigQuery confirms completion.
-   **Observability:** Log the source job ID, agent run ID, chosen
    action, retry job ID and final status. Avoid logging secrets or
    sensitive row data.
-   **Human approval:** For consequential data changes, require approval
    before executing remediation.

## Current scope

The demo focuses on one recoverable ETL failure class: malformed CSV
rows during a BigQuery load. It also demonstrates escalation for
failures that require manual correction.

It is not intended to automatically repair every ETL failure, alter
production schemas, or guarantee that all malformed data can be safely
discarded.

## Future enhancements

-   Add idempotency and duplicate-event protection.
-   Add retry verification and a clear recovery status.
-   Add a human-in-the-loop approval step for higher-risk actions.
-   Support additional failure types with separate, validated
    remediation handlers.
-   Build a dashboard showing failures, root causes, agent decisions and
    recovery outcomes.
-   Add alerting and audit history for every automated action.

## Acknowledgements

Built as a hands-on exploration of browser-based agentic automation
using the **TinyFish API** and cloud-native event-driven services on
**Google Cloud Platform**.

------------------------------------------------------------------------

**Note:** Replace example project-specific values and the suggested
repository structure with the actual values and files in your repository
before publishing.
