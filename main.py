import requests
import json
import functions_framework

TINYFISH_API_KEY = "sk-tinyfish-ACXFam-Nc2MzW5lOHsTYnBKMD2R37XKv"

from google.cloud import bigquery

def retry_etl_job():

    client = bigquery.Client()

    uri = "gs://etl-agent-demo-data/orders.csv"

    table_id = "united-night-489916-t1.etl_demo.orders_table"

    job_config = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.CSV,
        skip_leading_rows=1,
        schema=[
            bigquery.SchemaField("order_id", "INTEGER"),
            bigquery.SchemaField("amount", "INTEGER"),
        ],
    )

    load_job = client.load_table_from_uri(
        uri,
        table_id,
        job_config=job_config
    )

    load_job.result()

    print("ETL Retry Job Completed Successfully")


def retry_with_bad_rows_skipped():

    client = bigquery.Client()

    # Source CSV in GCS
    uri = "gs://etl-agent-demo-data/orders_bad.csv"

    # Target table
    table_id = "united-night-489916-t1.etl_demo.orders_table"

    job_config = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.CSV,
        skip_leading_rows=1,      # skip header
        max_bad_records=10,       # allow up to 10 bad rows
        schema=[
            bigquery.SchemaField("order_id", "INTEGER"),
            bigquery.SchemaField("amount", "INTEGER"),
        ],
        write_disposition="WRITE_APPEND"
    )

    load_job = client.load_table_from_uri(
        uri,
        table_id,
        job_config=job_config
    )

    print("Retrying ETL job with bad row tolerance...")

    load_job.result()  # wait for job completion

    print("ETL retry completed successfully with bad rows skipped.")



def parse_agent_output(text):

    action = ""
    reason = ""

    for line in text.split("\n"):
        if "action" in line:
            action = line.split(":")[1].strip()
        if "reason" in line:
            reason = line.split(":",1)[1].strip()

    return {
        "action": action,
        "reason": reason
    }    



def parse_agent_output_a(agent_first):

    try:
        # If response contains nested JSON as string
        if isinstance(agent_first.get("reason"), str):
            inner = json.loads(agent_first["reason"])
        else:
            inner = agent_first

        result = inner.get("resultJson", {})

        return {
            "action": result.get("action"),
            "reason": result.get("reason")
        }

    except Exception as e:
        print("Error parsing agent output:", e)
        return {}

def detect_failure():
    error_message = {
    "job": "etl_demo_load",
    "status": "FAILED",
    "error": "Field amount has changed type from INTEGER to STRING"
}

    return error_message


def run_browser_agent(error):

    
    url = "https://agent.tinyfish.ai/v1/automation/run-sse"

    payload = {
    "url": "https://console.cloud.google.com/bigquery",
    "goal": f"""Investigate the ETL pipeline failure.
    Error message:{error}

    Determine the best automated recovery strategy.

    Possible actions:
    - retry_job
    - skip_bad_rows_and_retry
    - manual_fix_required

    Respond ONLY in JSON format:

    {{
    "action": "",
    "reason": ""
    }}
    """
    }

    headers = {
        "Authorization": f"Bearer {TINYFISH_API_KEY}", "X-API-Key": TINYFISH_API_KEY,
        "Content-Type": "application/json"
    }

    response = requests.post(url, headers=headers, json=payload)

    print("Agent Response:")
    #print(response.json())
    #print(response.text)
    
    result = response.text

    agent_first = parse_agent_output(result)
    print("Raw Response", agent_first)

    agent_output = parse_agent_output_a(agent_first)
    print(agent_output)

    print("AI Agent Reccomended action", agent_output["action"] )

    if agent_output["action"] == "retry_job":
        retry_etl_job()
   
    if agent_output["action"] == "skip_bad_rows_and_retry":
        print("Agent decided to skip bad rows and retry")
        retry_with_bad_rows_skipped()

    else:
        print("Manual intervention required")


@functions_framework.cloud_event
def start_agent(cloud_event):

    print("BigQuery event received")

    data = cloud_event.data
    print(data)

    # Extract failure information
    error = data.get("protoPayload", {}).get("status", {}).get("message", "")

    if error:
        print("BigQuery job failed")
        run_browser_agent(error)
    else:
        print("Job completed successfully, no action needed")


if __name__ == "__main__":
    start_agent()
